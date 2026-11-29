"""Genesis v6 N-asset two-step daily accounting engine (SPEC_v6.0.md Section 2.2).

Binding default: `daily_center_buffer` (±5 pp deadband resetting to exact w* on breach).
Also supports `daily_ntz_edge` (ablation with exact simplex projection), `periodic_21d`,
and `monthly_eom_check` for timing-luck diagnostics.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v6.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_iso_date_index,
)

REBALANCE_EPS: float = 1e-12
VALID_REBALANCE_MODES: tuple[str, ...] = (
    "daily_center_buffer",
    "daily_ntz_edge",
    "periodic_21d",
    "monthly_eom_check",
)


def _apply_ntz_edge_target(
    w_pre_risky: np.ndarray,
    w_target_risky: np.ndarray,
    band: float,
) -> np.ndarray:
    """Clip risky weights to [max(0, w*-B), min(1, w*+B)] with exact simplex surplus projection."""
    lower = np.maximum(0.0, w_target_risky - band)
    upper = np.minimum(1.0, w_target_risky + band)
    tilde = np.clip(w_pre_risky, lower, upper)
    s_total = float(np.sum(tilde))
    if s_total <= 1.0 + REBALANCE_EPS:
        if s_total > 1.0:
            tilde = tilde * (1.0 / s_total)
        return tilde

    excess = s_total - 1.0
    surplus = np.maximum(0.0, tilde - w_target_risky)
    sum_surplus = float(np.sum(surplus))
    if sum_surplus <= excess - 1e-12:
        raise AssertionError(
            f"Simplex projection invariant violated: sum_surplus={sum_surplus} < excess={excess}"
        )
    theta = min(1.0, excess / sum_surplus)
    projected = np.clip(tilde - theta * surplus, 0.0, 1.0)
    proj_sum = float(np.sum(projected))
    if proj_sum > 1.0:
        projected = projected * (1.0 / proj_sum)
    return projected


def run_engine_arrays(
    dates: list[str],
    first_trade_idx: int,
    open_mat: np.ndarray,
    close_mat: np.ndarray,
    target_w_mat: np.ndarray,
    rebalance_mode: str = "daily_center_buffer",
    rebalance_buffer: float = 0.05,
    rebalance_offset: int = 0,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    compute_metrics_only: bool = False,
    tickers: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Fast array-backed two-step multi-asset daily accounting engine."""
    n_days, n_assets = open_mat.shape
    if n_assets < 2:
        raise ValueError("Must provide at least 1 risky asset plus 1 cash asset")
    if rebalance_mode not in VALID_REBALANCE_MODES:
        raise ValueError(f"Unknown rebalance_mode '{rebalance_mode}'")

    n_active = n_days - first_trade_idx
    if n_active < 1:
        raise ValueError("No active trading days after first_trade_idx")

    close_eq_arr = np.empty(n_active, dtype=float)
    open_pre_arr = np.empty(n_active, dtype=float)
    traded_notional_arr = np.empty(n_active, dtype=float)
    n_trades_total = 0

    if not compute_metrics_only:
        traded_arr = np.empty(n_active, dtype=bool)
        cost_arr = np.empty(n_active, dtype=float)
        open_post_arr = np.empty(n_active, dtype=float)
        w_post_mat = np.empty((n_active, n_assets), dtype=float)
        w_close_mat = np.empty((n_active, n_assets), dtype=float)
        sig_date_list: list[str] = []

    prev_close_vals = np.zeros(n_assets, dtype=float)

    for step_idx, d_idx in enumerate(range(first_trade_idx, n_days)):
        curr_date = dates[d_idx]
        sig_idx = d_idx - fill_delay
        if sig_idx < 0:
            raise ValueError(f"fill_delay={fill_delay} precedes available history at d_idx={d_idx}")

        w_target = target_w_mat[sig_idx]
        if not np.isfinite(w_target).all():
            raise ValueError(f"Non-finite target weights on signal date '{dates[sig_idx]}'")
        if abs(float(np.sum(w_target)) - 1.0) > 1e-9 or np.any(w_target < -1e-12) or np.any(w_target > 1.0 + 1e-12):
            raise ValueError(f"Invalid target weight vector on '{dates[sig_idx]}': {w_target}")

        o_curr = open_mat[d_idx]
        c_curr = close_mat[d_idx]

        if step_idx == 0:
            open_pre_eq = float(initial_equity)
            w_post = w_target.copy()
            traded = True
            traded_notional = open_pre_eq * float(np.sum(np.abs(w_post)))
            trade_cost = cost_rate * traded_notional
            open_post_eq = open_pre_eq - trade_cost
            if open_post_eq <= 0.0:
                raise ValueError(f"Transaction cost {trade_cost} exhausted open equity {open_pre_eq} on '{curr_date}'")
        else:
            c_prev = close_mat[d_idx - 1]
            open_pre_vals = prev_close_vals * (o_curr / c_prev)
            open_pre_eq = float(np.sum(open_pre_vals))
            if open_pre_eq <= 0.0 or not math.isfinite(open_pre_eq):
                raise ValueError(f"Non-positive open_pre_equity {open_pre_eq} on '{curr_date}'")
            w_pre = open_pre_vals / open_pre_eq

            if rebalance_mode == "daily_center_buffer":
                breach = bool(np.any(np.abs(w_pre[:-1] - w_target[:-1]) > rebalance_buffer + REBALANCE_EPS))
                if breach:
                    w_post = w_target.copy()
                    traded = True
                else:
                    w_post = w_pre
                    traded = False
            elif rebalance_mode == "daily_ntz_edge":
                breach = bool(np.any(np.abs(w_pre[:-1] - w_target[:-1]) > rebalance_buffer + REBALANCE_EPS))
                if breach:
                    w_post_risky = _apply_ntz_edge_target(w_pre[:-1], w_target[:-1], rebalance_buffer)
                    w_post = np.empty(n_assets, dtype=float)
                    w_post[:-1] = w_post_risky
                    w_post[-1] = max(0.0, 1.0 - float(np.sum(w_post_risky)))
                    traded = True
                else:
                    w_post = w_pre
                    traded = False
            elif rebalance_mode == "periodic_21d":
                if (step_idx - 1) % 21 == rebalance_offset:
                    w_post = w_target.copy()
                    traded = True
                else:
                    w_post = w_pre
                    traded = False
            elif rebalance_mode == "monthly_eom_check":
                if curr_date[:7] != dates[d_idx - 1][:7]:
                    w_post = w_target.copy()
                    traded = True
                else:
                    w_post = w_pre
                    traded = False
            else:  # pragma: no cover
                raise ValueError(f"Unsupported mode {rebalance_mode}")

            if traded:
                traded_notional = open_pre_eq * float(np.sum(np.abs(w_post - w_pre)))
                trade_cost = cost_rate * traded_notional
                open_post_eq = open_pre_eq - trade_cost
                if open_post_eq <= 0.0:
                    raise ValueError(f"Transaction cost {trade_cost} exhausted equity on '{curr_date}'")
            else:
                traded_notional = 0.0
                trade_cost = 0.0
                open_post_eq = open_pre_eq

        if traded:
            n_trades_total += 1

        close_vals = (open_post_eq * w_post) * (c_curr / o_curr)
        close_eq = float(np.sum(close_vals))
        if close_eq <= 0.0 or not math.isfinite(close_eq):
            raise ValueError(f"Non-positive close_equity {close_eq} on '{curr_date}'")

        prev_close_vals = close_vals
        close_eq_arr[step_idx] = close_eq
        open_pre_arr[step_idx] = open_pre_eq
        traded_notional_arr[step_idx] = traded_notional

        if not compute_metrics_only:
            traded_arr[step_idx] = traded
            cost_arr[step_idx] = trade_cost
            open_post_arr[step_idx] = open_post_eq
            w_post_mat[step_idx] = w_post
            w_close_mat[step_idx] = close_vals / close_eq
            sig_date_list.append(dates[sig_idx])

    cagr = float((close_eq_arr[-1] / initial_equity) ** (252.0 / float(n_active)) - 1.0)
    peaks = np.maximum(initial_equity, np.maximum.accumulate(close_eq_arr))
    max_dd = float(np.max((peaks - close_eq_arr) / peaks))
    ann_turnover = float(np.mean(traded_notional_arr / open_pre_arr) * 252.0)
    years = float(n_active) / 252.0
    non0_events = max(0, n_trades_total - 1)

    result: dict[str, Any] = {
        "cagr": cagr,
        "max_dd": max_dd,
        "annualized_turnover": ann_turnover,
        "rebalance_count": n_trades_total,
        "non0_rebalance_count": non0_events,
        "rebalances_per_yr": float(non0_events / years) if years > 0.0 else 0.0,
        "trading_days": n_active,
        "first_trading_date": dates[first_trade_idx],
        "last_trading_date": dates[-1],
    }
    if not compute_metrics_only:
        active_dates = pd.Index(dates[first_trade_idx:], name="date")
        ledger_data: dict[str, Any] = {
            "signal_date": sig_date_list,
            "open_pre_equity": open_pre_arr,
            "traded": traded_arr,
            "traded_notional": traded_notional_arr,
            "trade_cost": cost_arr,
            "open_post_equity": open_post_arr,
            "close_equity": close_eq_arr,
        }
        for k_idx, ticker in enumerate(tickers):
            ledger_data[f"open_post_w_{ticker}"] = w_post_mat[:, k_idx]
            ledger_data[f"close_w_{ticker}"] = w_close_mat[:, k_idx]
        result["ledger"] = pd.DataFrame(ledger_data, index=active_dates)

    return result


def run_engine(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    target_weights: pd.DataFrame,
    start_date: str,
    rebalance_mode: str = "daily_center_buffer",
    rebalance_buffer: float = 0.05,
    rebalance_offset: int = 0,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    cash_ticker: str = "BIL",
) -> dict[str, Any]:
    """Validate inputs and run the two-step multi-asset daily engine."""
    if not risky_frames:
        raise ValueError("risky_frames must be non-empty")
    if cash_ticker in risky_frames:
        raise ValueError(f"cash_ticker '{cash_ticker}' must not appear in risky_frames")
    if rebalance_mode not in VALID_REBALANCE_MODES:
        raise ValueError(f"Unknown rebalance_mode '{rebalance_mode}'")
    buf = require_finite_float(rebalance_buffer, "rebalance_buffer", min_val=0.0, max_val=0.5)
    off = require_int(rebalance_offset, "rebalance_offset", min_val=0, max_val=20)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    init_eq = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    ordered_risky = tuple(risky_frames.keys())
    all_tickers = ordered_risky + (cash_ticker,)
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("open", "close")) for t in ordered_risky}
    normed[cash_ticker] = normalize_price_df(cash_df, name=cash_ticker, required_cols=("open", "close"))
    dates = assert_exact_date_alignment(normed)

    tw = target_weights.copy()
    tw.index = pd.Index([str(d) for d in tw.index], name="date")
    tw_dates = validate_iso_date_index(tw.index, name="target_weights")
    if tw_dates != dates:
        raise ValueError("target_weights dates must match market price frames 1-to-1")
    missing_cols = [c for c in all_tickers if c not in tw.columns]
    if missing_cols:
        raise ValueError(f"target_weights missing columns: {missing_cols}")

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No trading date on or after start_date '{start_date}'")
    first_idx = start_matches[0]
    if first_idx < fd:
        raise ValueError(f"start_date '{start_date}' (idx={first_idx}) < fill_delay={fd}")

    open_mat = np.column_stack([normed[t]["open"].to_numpy(dtype=float) for t in all_tickers])
    close_mat = np.column_stack([normed[t]["close"].to_numpy(dtype=float) for t in all_tickers])
    target_w_mat = np.column_stack([tw[t].astype(float).to_numpy(dtype=float) for t in all_tickers])

    return run_engine_arrays(
        dates=dates,
        first_trade_idx=first_idx,
        open_mat=open_mat,
        close_mat=close_mat,
        target_w_mat=target_w_mat,
        rebalance_mode=rebalance_mode,
        rebalance_buffer=buf,
        rebalance_offset=off,
        cost_rate=cr,
        initial_equity=init_eq,
        fill_delay=fd,
        compute_metrics_only=False,
        tickers=all_tickers,
    )
