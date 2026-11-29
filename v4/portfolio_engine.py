"""Genesis v4 N-asset two-step daily accounting engine with monthly rebalancing.

Implements SPEC_v4.0.md Section 2.3 (V4-DEC-7, V4-DEC-10):
- Day 1 initial entry from cash V_0 = 1.0 using signal_date = dates[first_trade_idx - fill_delay],
  charging cost_rate * 1.0 * V_0 once and recording last_rebalance_month = YYYY-MM(Day 1).
- Subsequent trading days: overnight close-to-open drift -> monthly open rebalance (zero buffer,
  strictly 1 rebalance per new calendar month) -> intraday open-to-close return.
- Exposes a pre-extracted array kernel `_run_engine_arrays` so benchmark bisection avoids
  redundant DataFrame copies and date parsing (Finding #12).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v4.validation import (
    SIMPLEX_TOL,
    require_finite_float,
    require_int,
    validate_aligned_price_frames,
)


def compute_day_of_month_indices(dates: list[str]) -> list[int]:
    """Return 0-based trading-day index within each YYYY-MM calendar month."""
    dom_indices: list[int] = []
    prev_ym: str | None = None
    counter = 0
    for d in dates:
        ym = d[:7]
        if ym != prev_ym:
            counter = 0
            prev_ym = ym
        else:
            counter += 1
        dom_indices.append(counter)
    return dom_indices


def run_engine_arrays(
    dates: list[str],
    opens: np.ndarray,
    closes: np.ndarray,
    tw_arr: np.ndarray,
    all_tickers: tuple[str, ...],
    dom_indices: list[int],
    first_trade_idx: int,
    cost_rate: float,
    initial_equity: float,
    fill_delay: int,
    rebalance_offset: int,
    return_ledger: bool = True,
) -> pd.DataFrame | np.ndarray:
    """Array-backed accounting kernel; returns full ledger DataFrame or close_equity array."""
    n_assets = len(all_tickers)
    n_steps = len(dates) - first_trade_idx
    target_dom = rebalance_offset + (fill_delay - 1)

    close_eq = np.empty(n_steps, dtype=float)
    if return_ledger:
        signal_dates: list[str] = []
        traded_flags = np.zeros(n_steps, dtype=bool)
        open_pre_eq = np.empty(n_steps, dtype=float)
        traded_notional = np.zeros(n_steps, dtype=float)
        trade_cost = np.zeros(n_steps, dtype=float)
        open_post_eq = np.empty(n_steps, dtype=float)
        target_w_hist = np.empty((n_steps, n_assets), dtype=float)
        drifted_w_hist = np.full((n_steps, n_assets), np.nan, dtype=float)
        open_post_w_hist = np.empty((n_steps, n_assets), dtype=float)
        close_val_hist = np.empty((n_steps, n_assets), dtype=float)
        close_w_hist = np.empty((n_steps, n_assets), dtype=float)

    prev_close_vals = np.zeros(n_assets, dtype=float)
    last_rebalance_month = ""

    for step_idx in range(n_steps):
        d_idx = first_trade_idx + step_idx
        curr_date = dates[d_idx]
        curr_ym = curr_date[:7]
        sig_idx = d_idx - fill_delay
        sig_date = dates[sig_idx]

        w_target = tw_arr[sig_idx]
        if not np.isfinite(w_target).all():
            raise ValueError(f"target_weights contains NaN/non-finite value at signal_date='{sig_date}'")
        if (w_target < -SIMPLEX_TOL).any() or (w_target > 1.0 + SIMPLEX_TOL).any():
            raise ValueError(f"target_weights out of [0, 1] bounds at signal_date='{sig_date}': {w_target}")
        if abs(float(w_target.sum()) - 1.0) > SIMPLEX_TOL:
            raise ValueError(
                f"target_weights sum to {float(w_target.sum()):.12f} != 1.0 at signal_date='{sig_date}'"
            )

        if step_idx == 0:
            pre_eq = initial_equity
            t_flag = True
            t_notional = 1.0 * initial_equity
            t_cost = cost_rate * t_notional
            post_eq = pre_eq - t_cost
            post_w = w_target
            last_rebalance_month = curr_ym
        else:
            open_pre_vals = prev_close_vals * (opens[d_idx] / closes[d_idx - 1])
            pre_eq = float(open_pre_vals.sum())
            if not np.isfinite(pre_eq) or pre_eq <= 0.0:
                raise ValueError(f"Non-positive open_pre_equity={pre_eq} on {curr_date}")
            drift_w = open_pre_vals / pre_eq
            if return_ledger:
                drifted_w_hist[step_idx] = drift_w

            if curr_ym != last_rebalance_month and dom_indices[d_idx] == target_dom:
                t_flag = True
                t_notional = float(pre_eq * np.abs(w_target - drift_w).sum())
                t_cost = cost_rate * t_notional
                post_eq = pre_eq - t_cost
                post_w = w_target
                last_rebalance_month = curr_ym
            else:
                t_flag = False
                t_notional = 0.0
                t_cost = 0.0
                post_eq = pre_eq
                post_w = drift_w

        if not np.isfinite(post_eq) or post_eq <= 0.0:
            raise ValueError(f"Non-positive open_post_equity={post_eq} on {curr_date}")

        close_vals = (post_eq * post_w) * (closes[d_idx] / opens[d_idx])
        c_eq = float(close_vals.sum())
        if not np.isfinite(c_eq) or c_eq <= 0.0:
            raise ValueError(f"Non-positive close_equity={c_eq} on {curr_date}")

        close_eq[step_idx] = c_eq
        prev_close_vals = close_vals

        if return_ledger:
            signal_dates.append(sig_date)
            target_w_hist[step_idx] = w_target
            traded_flags[step_idx] = t_flag
            open_pre_eq[step_idx] = pre_eq
            traded_notional[step_idx] = t_notional
            trade_cost[step_idx] = t_cost
            open_post_eq[step_idx] = post_eq
            open_post_w_hist[step_idx] = post_w
            close_val_hist[step_idx] = close_vals
            close_w_hist[step_idx] = close_vals / c_eq

    if not return_ledger:
        return close_eq

    data: dict[str, Any] = {
        "signal_date": signal_dates,
        "open_pre_equity": open_pre_eq,
        "traded": traded_flags,
        "traded_notional": traded_notional,
        "trade_cost": trade_cost,
        "open_post_equity": open_post_eq,
        "close_equity": close_eq,
    }
    for j, t in enumerate(all_tickers):
        data[f"target_w_{t}"] = target_w_hist[:, j]
        data[f"drifted_w_{t}"] = drifted_w_hist[:, j]
        data[f"open_post_w_{t}"] = open_post_w_hist[:, j]
        data[f"close_val_{t}"] = close_val_hist[:, j]
        data[f"close_w_{t}"] = close_w_hist[:, j]

    return pd.DataFrame(data, index=pd.Index(dates[first_trade_idx:], name="date"))


def run_multi_asset_engine(
    price_frames: dict[str, pd.DataFrame],
    target_weights: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    start_date: str = "2008-06-02",
    cost_rate: float = 0.0005,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    rebalance_offset: int = 0,
) -> pd.DataFrame:
    """Run exact two-step daily accounting with monthly open rebalancing across K risky + cash."""
    if not risky_tickers:
        raise ValueError("risky_tickers must be non-empty")
    if cash_ticker in risky_tickers:
        raise ValueError(f"cash_ticker '{cash_ticker}' must not overlap risky_tickers")

    c_rate = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    f_delay = require_int(fill_delay, "fill_delay", min_val=1, max_val=2)
    r_offset = require_int(rebalance_offset, "rebalance_offset", min_val=0, max_val=15)

    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    norm_frames, dates = validate_aligned_price_frames(
        price_frames, all_tickers, required_cols=("open", "close")
    )

    if not isinstance(target_weights, pd.DataFrame) or target_weights.empty:
        raise ValueError("target_weights must be a non-empty DataFrame")
    missing_w = [t for t in all_tickers if t not in target_weights.columns]
    if missing_w:
        raise ValueError(f"target_weights missing columns: {missing_w}")

    tw = target_weights[list(all_tickers)].copy()
    for t in all_tickers:
        if pd.api.types.is_bool_dtype(tw[t]):
            raise ValueError(f"target_weights column '{t}' must be numeric, not bool")
    tw.index = pd.Index(tw.index.astype(str), name="date")
    if list(tw.index) != dates:
        raise ValueError("target_weights date index must match aligned price_frames exactly")

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No trading dates on or after start_date='{start_date}'")
    first_trade_idx = start_matches[0]
    if first_trade_idx < f_delay:
        raise ValueError(
            f"Need at least fill_delay={f_delay} rows strictly before '{dates[first_trade_idx]}'"
        )

    opens = np.column_stack([norm_frames[t]["open"].to_numpy(dtype=float) for t in all_tickers])
    closes = np.column_stack([norm_frames[t]["close"].to_numpy(dtype=float) for t in all_tickers])
    tw_arr = tw.to_numpy(dtype=float)
    dom_indices = compute_day_of_month_indices(dates)

    result = run_engine_arrays(
        dates=dates,
        opens=opens,
        closes=closes,
        tw_arr=tw_arr,
        all_tickers=all_tickers,
        dom_indices=dom_indices,
        first_trade_idx=first_trade_idx,
        cost_rate=c_rate,
        initial_equity=v0,
        fill_delay=f_delay,
        rebalance_offset=r_offset,
        return_ledger=True,
    )
    assert isinstance(result, pd.DataFrame)
    return result
