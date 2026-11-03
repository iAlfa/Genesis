"""Validated configuration loader and immutable dataclasses for SPY Mean Reversion Bot.

Enforces security guardrails, cash-only constraints, and strict Alpaca paper trading.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient


@dataclass(frozen=True)
class TradingConfig:
    """Immutable trading configuration parameters."""

    symbol: str = "SPY"
    warmup_bars: int = 250
    slippage_collar_bps: float = 0.0005  # 5 bps (+0.05%) limit collar
    limit_order_timeout_seconds: int = 120
    max_fractional_spread_pct: float = 0.0005  # 5 bps max spread for fractional market orders
    poll_interval_seconds: int = 60


@dataclass(frozen=True)
class RiskConfig:
    """Immutable risk engine parameters."""

    max_risk_per_trade_pct: float = 0.01  # 1.0% maximum equity risked per trade
    max_cash_allocation_pct: float = 0.95  # 95% cash utilization cap (5% cash buffer)
    daily_loss_limit_pct: float = 0.03  # 3.0% daily circuit breaker
    max_drawdown_limit_pct: float = 0.10  # 10.0% high-water mark kill switch
    time_stop_bars: int = 35  # 35 1-hour bars (5 trading days * 7 regular hours)
    hard_catastrophe_floor_pct: float = 0.02  # 2.0% maximum stop drop from entry
    atr_stop_multiplier: float = 4.0  # 4.0x entry ATR


@dataclass(frozen=True)
class IndicatorConfig:
    """Immutable technical indicator parameters."""

    rsi_period: int = 14
    atr_period: int = 14
    zscore_period: int = 20
    sma_regime_period: int = 200

    # Entry thresholds
    rsi_oversold_threshold: float = 38.0
    zscore_oversold_threshold: float = -1.15
    ibs_oversold_threshold: float = 0.30
    regime_sma_factor: float = 0.98  # Require close >= 0.98 * sma_200
    regime_max_atr_ratio: float = 0.015

    # Exit thresholds
    profit_atr_target_multiplier: float = 1.5  # Require current_price >= entry_price + 1.5 * entry_atr_14
    rsi_profit_exit_threshold: float = 55.0
    zscore_profit_exit_threshold: float = 0.5


@dataclass(frozen=True)
class AppSettings:
    """Consolidated application settings and client factory."""

    api_key_id: str
    api_secret_key: str
    paper_mode: bool
    alert_webhook_url: Optional[str]
    trading: TradingConfig = field(default_factory=TradingConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    indicators: IndicatorConfig = field(default_factory=IndicatorConfig)
    project_root: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)

    @property
    def state_dir(self) -> Path:
        """Directory for persistent bot state and audit logs."""
        return self.project_root / "state"

    @property
    def log_dir(self) -> Path:
        """Directory for rotating logs."""
        return self.project_root / "logs"

    def create_trading_client(self) -> TradingClient:
        """Initialize TradingClient strictly with paper=True."""
        return TradingClient(
            api_key=self.api_key_id,
            secret_key=self.api_secret_key,
            paper=True,
        )

    def create_historical_data_client(self) -> StockHistoricalDataClient:
        """Initialize StockHistoricalDataClient."""
        return StockHistoricalDataClient(
            api_key=self.api_key_id,
            secret_key=self.api_secret_key,
        )


def load_settings(env_file_path: Optional[str | Path] = None) -> AppSettings:
    """Load, validate, and return application settings.

    Raises:
        ValueError: If mandatory API credentials are missing.
        RuntimeError: If APCA_PAPER_MODE is not true (strict paper-trading guardrail).
    """
    if env_file_path is not None:
        load_dotenv(dotenv_path=env_file_path, override=True)
    else:
        # Load .env from project root if present
        default_env = Path(__file__).resolve().parent.parent / ".env"
        if default_env.is_file():
            load_dotenv(dotenv_path=default_env, override=True)
        else:
            load_dotenv(override=True)

    api_key = os.environ.get("APCA_API_KEY_ID", "").strip()
    api_secret = os.environ.get("APCA_API_SECRET_KEY", "").strip()
    paper_mode_raw = os.environ.get("APCA_PAPER_MODE", "true").strip()
    webhook_url = os.environ.get("ALERT_WEBHOOK_URL", "").strip() or None

    if not api_key:
        raise ValueError("APCA_API_KEY_ID environment variable is missing or empty.")
    if not api_secret:
        raise ValueError("APCA_API_SECRET_KEY environment variable is missing or empty.")

    # Hard Paper-Trading Guardrail
    if paper_mode_raw.lower() != "true":
        raise RuntimeError("Live trading is locked during Stage 1 Paper Validation.")

    settings = AppSettings(
        api_key_id=api_key,
        api_secret_key=api_secret,
        paper_mode=True,
        alert_webhook_url=webhook_url,
    )

    settings.state_dir.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)

    return settings
