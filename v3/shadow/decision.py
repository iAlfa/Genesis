"""Independent live Stage 0 decision path for Genesis v3 (SPEC_v3.0.md Section 6).

Intentionally computes zero-mean RMS volatility and single-day portfolio accounting
without importing `v3/vol_signal.py` or `v3/portfolio_engine.py`, so parity checks
against the backtest engine provide genuine independent verification (V3-DEC-15).
Zero broker orders are ever placed in Stage 0.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np
import pandas as pd

from v3.validation import require_finite_float, require_int

LOCKED_TARGET_VOL: float = 0.08
LOCKED_VOL_WINDOW: int = 40
LOCKED_REBALANCE_BUFFER: float = 0.05
LOCKED_COST_RATE: float = 0.0003
REBALANCE_EPS: float = 1e-12
PARITY_TOL: float = 1e-6
STAGE0_REQUIRED_DAYS: int = 20


@dataclass(frozen=True)
class ShadowState:
    """End-of-day shadow portfolio state carried into the next trading session.

    Intentionally omits adjusted closing prices: Yahoo Finance `auto_adjust=True`
    retroactively rescales historical bars on ex-dividend dates (e.g. SHY monthly
    distributions), so overnight drift must always use the prior close from today's
    consistent adjusted series (Finding 1).
    """

    last_date: str
    close_eq_val: float
    close_shy_val: float
    close_equity: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ShadowState:
        return cls(
            last_date=str(raw["last_date"]),
            close_eq_val=require_finite_float(raw["close_eq_val"], "close_eq_val", min_val=0.0),
            close_shy_val=require_finite_float(raw["close_shy_val"], "close_shy_val", min_val=0.0),
            close_equity=require_finite_float(
                raw["close_equity"], "close_equity", min_val=0.0, min_exclusive=True
            ),
        )


def compute_live_target_weight(
    eq_closes: pd.Series,
    signal_date: str,
    target_vol: float = LOCKED_TARGET_VOL,
    window: int = LOCKED_VOL_WINDOW,
    annualization_factor: float = 252.0,
) -> dict[str, float | str]:
    """Independently compute trailing N-day zero-mean RMS vol and unlevered target weight."""
    tv = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True)
    n_win = require_int(window, "window", min_val=2)
    ann = require_finite_float(
        annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True
    )
    if not isinstance(eq_closes, pd.Series) or eq_closes.empty:
        raise ValueError("eq_closes must be a non-empty pandas Series")

    s = eq_closes.copy()
    s.index = s.index.astype(str)
    if s.index.duplicated().any() or not s.index.is_monotonic_increasing:
        raise ValueError("eq_closes dates must be strictly increasing with no duplicates")

    sig_str = str(signal_date)
    if sig_str not in s.index:
        raise ValueError(f"signal_date '{sig_str}' not found in eq_closes index")

    sig_pos = int(s.index.get_loc(sig_str))
    if sig_pos < n_win:
        raise ValueError(
            f"Need at least {n_win + 1} closes ending on '{sig_str}' for N={n_win} returns, "
            f"found {sig_pos + 1}"
        )

    window_prices = s.iloc[sig_pos - n_win : sig_pos + 1].astype(float).to_numpy(dtype=float)
    if not np.isfinite(window_prices).all() or not (window_prices > 0.0).all():
        raise ValueError("eq_closes window contains non-finite or non-positive prices")

    daily_rets = (window_prices[1:] / window_prices[:-1]) - 1.0
    rms_daily = math.sqrt(float(np.mean(daily_rets * daily_rets)))
    realized_vol = rms_daily * math.sqrt(ann)

    if realized_vol <= 0.0:
        w_eq = 1.0
    else:
        w_eq = min(1.0, max(0.0, tv / realized_vol))

    return {
        "signal_date": sig_str,
        "realized_vol": float(realized_vol),
        "target_eq_weight": float(w_eq),
        "target_shy_weight": float(1.0 - w_eq),
    }


def evaluate_live_day(
    state: ShadowState | None,
    curr_date: str,
    signal_date: str,
    target_eq_weight: float,
    eq_open: float,
    eq_close: float,
    shy_open: float,
    shy_close: float,
    prev_eq_close: float | None = None,
    prev_shy_close: float | None = None,
    rebalance_buffer: float = LOCKED_REBALANCE_BUFFER,
    cost_rate: float = LOCKED_COST_RATE,
    initial_equity: float = 1.0,
) -> tuple[dict[str, Any], ShadowState]:
    """Execute one independent shadow trading day (zero broker orders, fill_delay=1).

    When `state` is not None, enforces contiguous trading-day progression
    (`signal_date == state.last_date`) and requires fresh adjusted `prev_eq_close`
    and `prev_shy_close` from today's consistent price series.
    """
    w_tgt = require_finite_float(target_eq_weight, "target_eq_weight", min_val=0.0, max_val=1.0)
    buf = require_finite_float(rebalance_buffer, "rebalance_buffer", min_val=0.0, max_val=1.0)
    c_rate = require_finite_float(
        cost_rate, "cost_rate", min_val=0.0, max_val=1.0, max_exclusive=True
    )
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)

    eo = require_finite_float(eq_open, "eq_open", min_val=0.0, min_exclusive=True)
    ec = require_finite_float(eq_close, "eq_close", min_val=0.0, min_exclusive=True)
    so = require_finite_float(shy_open, "shy_open", min_val=0.0, min_exclusive=True)
    sc = require_finite_float(shy_close, "shy_close", min_val=0.0, min_exclusive=True)

    curr_str = str(curr_date)
    sig_str = str(signal_date)
    if sig_str >= curr_str:
        raise ValueError(f"Look-ahead violation: signal_date '{sig_str}' >= curr_date '{curr_str}'")

    if state is None:
        open_pre_equity = v0
        drifted_open_w_eq: float | None = None
        traded = True
        traded_notional = open_pre_equity
        trade_cost = c_rate * traded_notional
        open_post_equity = open_pre_equity - trade_cost
        if open_post_equity <= 0.0:
            raise ValueError(f"Day 1 cost {trade_cost} exhausted equity {open_pre_equity}")
        open_post_w_eq = w_tgt
        open_post_w_shy = 1.0 - w_tgt
    else:
        if curr_str <= state.last_date:
            raise ValueError(
                f"curr_date '{curr_str}' must be strictly after state.last_date '{state.last_date}'"
            )
        if sig_str != state.last_date:
            raise ValueError(
                f"Non-contiguous trading day: signal_date '{sig_str}' != state.last_date "
                f"'{state.last_date}' (cannot skip trading days before '{curr_str}')"
            )
        pec = require_finite_float(prev_eq_close, "prev_eq_close", min_val=0.0, min_exclusive=True)
        psc = require_finite_float(prev_shy_close, "prev_shy_close", min_val=0.0, min_exclusive=True)

        eq_open_pre = state.close_eq_val * (eo / pec)
        shy_open_pre = state.close_shy_val * (so / psc)
        open_pre_equity = eq_open_pre + shy_open_pre
        drifted_open_w_eq = eq_open_pre / open_pre_equity

        weight_diff = abs(w_tgt - drifted_open_w_eq)
        if weight_diff > buf + REBALANCE_EPS:
            traded = True
            traded_notional = 2.0 * weight_diff * open_pre_equity
            trade_cost = c_rate * traded_notional
            open_post_equity = open_pre_equity - trade_cost
            if open_post_equity <= 0.0:
                raise ValueError(
                    f"Rebalance cost {trade_cost} exhausted open equity {open_pre_equity} on {curr_str}"
                )
            open_post_w_eq = w_tgt
            open_post_w_shy = 1.0 - w_tgt
        else:
            traded = False
            traded_notional = 0.0
            trade_cost = 0.0
            open_post_equity = open_pre_equity
            open_post_w_eq = drifted_open_w_eq
            open_post_w_shy = 1.0 - drifted_open_w_eq

    close_eq_val = (open_post_equity * open_post_w_eq) * (ec / eo)
    close_shy_val = (open_post_equity * open_post_w_shy) * (sc / so)
    close_equity = close_eq_val + close_shy_val
    close_w_eq = close_eq_val / close_equity
    close_w_shy = close_shy_val / close_equity

    record: dict[str, Any] = {
        "date": curr_str,
        "signal_date": sig_str,
        "target_eq_weight": float(w_tgt),
        "open_pre_equity": float(open_pre_equity),
        "drifted_open_eq_weight": drifted_open_w_eq,
        "traded": bool(traded),
        "traded_notional": float(traded_notional),
        "trade_cost": float(trade_cost),
        "open_post_equity": float(open_post_equity),
        "open_post_eq_weight": float(open_post_w_eq),
        "open_post_shy_weight": float(open_post_w_shy),
        "close_eq_val": float(close_eq_val),
        "close_shy_val": float(close_shy_val),
        "close_equity": float(close_equity),
        "close_eq_weight": float(close_w_eq),
        "close_shy_weight": float(close_w_shy),
    }
    next_state = ShadowState(
        last_date=curr_str,
        close_eq_val=float(close_eq_val),
        close_shy_val=float(close_shy_val),
        close_equity=float(close_equity),
    )
    return record, next_state
