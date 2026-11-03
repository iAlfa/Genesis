"""Atomic JSON state persistence and CSV trade audit ledger."""

from __future__ import annotations

import csv
import datetime
import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("spy_bot.state")

PHT_TIMEZONE = datetime.timezone(datetime.timedelta(hours=8), name="PHT")


@dataclass
class BotState:
    """Dataclass representing the persistent bot runtime state."""

    peak_equity: float = 0.0
    kill_switch_engaged: bool = False
    kill_reason: str = ""
    daily_lock_date: str = ""  # Date (YYYY-MM-DD in ET) for daily circuit breaker
    in_position: bool = False
    open_trade_entry_time: str = ""
    open_trade_entry_price: float = 0.0
    open_trade_entry_atr: float = 0.0
    bars_held: int = 0
    position_qty: float = 0.0
    active_stop_price: float = 0.0
    entry_rsi: float = 0.0
    entry_z_score: float = 0.0
    entry_ibs: float = 0.0
    last_reconciliation_time: str = ""
    custom_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert state to serializable dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> BotState:
        """Construct state from dictionary with safe defaults."""
        valid_fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid_fields)


class StateManager:
    """Manages atomic reads/writes to bot_state.json and trade_audit_ledger.csv."""

    CSV_HEADER = [
        "timestamp_utc",
        "timestamp_pht",
        "symbol",
        "side",
        "qty",
        "fill_price_usd",
        "notional_usd",
        "client_order_id",
        "rsi_at_signal",
        "z_score_at_signal",
        "ibs_at_signal",
        "stop_price_usd",
        "exit_reason",
        "realized_pnl_usd",
        "account_equity_usd",
    ]

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.state_dir / "bot_state.json"
        self.ledger_file = self.state_dir / "trade_audit_ledger.csv"
        self._ensure_ledger_header()

    def _ensure_ledger_header(self) -> None:
        """Ensure trade audit CSV ledger has the proper header."""
        if not self.ledger_file.exists() or self.ledger_file.stat().st_size == 0:
            with open(self.ledger_file, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.CSV_HEADER)
            logger.info("Initialized fresh trade audit ledger at %s", self.ledger_file)

    def load_state(self) -> BotState:
        """Load state from bot_state.json, or create an initial state if absent."""
        if not self.state_file.exists():
            logger.info("No state file found at %s. Creating new default state.", self.state_file)
            state = BotState()
            self.save_state(state)
            return state

        try:
            with open(self.state_file, mode="r", encoding="utf-8") as f:
                data = json.load(f)
            return BotState.from_dict(data)
        except Exception as exc:
            logger.error("Failed to read bot state file %s: %s", self.state_file, exc)
            raise RuntimeError(f"Corrupt or unreadable state file at {self.state_file}: {exc}") from exc

    def save_state(self, state: BotState) -> None:
        """Save state to bot_state.json atomically using temp file swap."""
        data = state.to_dict()
        dir_name = self.state_file.parent

        # Atomic write: write to temp file on same filesystem, then os.replace
        temp_fd, temp_path = tempfile.mkstemp(dir=str(dir_name), prefix="state_", suffix=".tmp")
        try:
            with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, self.state_file)
            logger.debug("Persisted state atomically to %s", self.state_file)
        except Exception as exc:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            logger.error("Failed to atomically save state to %s: %s", self.state_file, exc)
            raise

    def record_trade(
        self,
        symbol: str,
        side: str,
        qty: float,
        fill_price_usd: float,
        notional_usd: float,
        client_order_id: str,
        rsi_at_signal: float,
        z_score_at_signal: float,
        ibs_at_signal: float,
        stop_price_usd: float,
        exit_reason: str,
        realized_pnl_usd: float,
        account_equity_usd: float,
        timestamp_utc: Optional[datetime.datetime] = None,
    ) -> None:
        """Append a completed trade fill to state/trade_audit_ledger.csv."""
        if timestamp_utc is None:
            now_utc = datetime.datetime.now(datetime.timezone.utc)
        else:
            now_utc = timestamp_utc if timestamp_utc.tzinfo else timestamp_utc.replace(tzinfo=datetime.timezone.utc)

        now_pht = now_utc.astimezone(PHT_TIMEZONE)

        row = [
            now_utc.isoformat(),
            now_pht.isoformat(),
            symbol,
            side.upper(),
            f"{qty:.4f}",
            f"{fill_price_usd:.2f}",
            f"{notional_usd:.2f}",
            client_order_id,
            f"{rsi_at_signal:.2f}",
            f"{z_score_at_signal:.4f}",
            f"{ibs_at_signal:.4f}",
            f"{stop_price_usd:.2f}",
            exit_reason,
            f"{realized_pnl_usd:.2f}",
            f"{account_equity_usd:.2f}",
        ]

        self._ensure_ledger_header()
        with open(self.ledger_file, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(row)
            f.flush()

        logger.info(
            "Audit Ledger Updated: %s %s %.4f shares of %s at $%.2f (PnL: $%.2f, Equity: $%.2f)",
            side.upper(),
            exit_reason,
            qty,
            symbol,
            fill_price_usd,
            realized_pnl_usd,
            account_equity_usd,
        )
