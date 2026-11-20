"""Genesis v3 daily portfolio accounting engine (SPEC_v3.0.md Section 2.3).

Two-step daily accounting (no kill switch):
  (1) Overnight drift Close_{t-1} -> Open_t using prev_date = dates[d_idx - 1],
  (2) Open rebalance check against signal_date = dates[d_idx - fill_delay] and
      per-side transaction cost deduction on traded notional across both ETFs,
  (3) Intraday return Open_t -> Close_t.

Supports `rebalance_mode='daily_buffer'` (default) and `rebalance_mode='monthly'`
(SPEC_v3.0.md Section 5.5 #1 monthly-rebalance ablation). Shares core two-step
accounting via `simulate_two_step_accounting` with `v3/benchmark.py`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from v3.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
)

# 1e-12 numerical guard on strict > rebalance_buffer boundary so exact decimal
# differences (e.g. 0.65 - 0.60 = 0.050000000000000044) are not misclassified.
REBALANCE_EPS: float = 1e-12

LEDGER_COLUMNS: tuple[str, ...] = (
    "signal_date",
    "target_eq_weight",
    "open_pre_equity",
    "drifted_open_eq_weight",
    "traded",
    "traded_notional",
    "trade_cost",
    "open_post_equity",
    "open_post_eq_weight",
    "open_post_shy_weight",
    "close_eq_val",
    "close_shy_val",
    "close_equity",
    "close_eq_weight",
    "close_shy_weight",
)


def simulate_two_step_accounting(
    eq_dates: list[str],
    first_trade_idx: int,
    eq_open_arr: np.ndarray,
    eq_close_arr: np.ndarray,
    shy_open_arr: np.ndarray,
    shy_close_arr: np.ndarray,
    shy_offset: int,
    target_weights_by_date: pd.Series | None,
    fixed_eq_weight: float | None,
    rebalance_mode: str,
    rebalance_buffer: float,
    cost_rate: float,
    initial_equity: float,
    fill_delay: int,
) -> pd.DataFrame:
    """Shared two-step daily accounting loop used by portfolio_engine and benchmark.

    Parameters
    ----------
    shy_offset : int
        Index offset such that `shy_open_arr[d_idx - shy_offset]` corresponds to `eq_dates[d_idx]`.
    target_weights_by_date : pd.Series or None
        Time-varying target weights indexed by signal date (None when `fixed_eq_weight` is set).
    fixed_eq_weight : float or None
        Constant equity weight for benchmark mode (None when `target_weights_by_date` is set).
    """
    records: list[dict[str, float | int | str | bool]] = []
    prev_close_eq_val = 0.0
    prev_close_shy_val = 0.0
    active_signal_date = ""
    active_target_w_eq = 0.0

    for step_idx, d_idx in enumerate(range(first_trade_idx, len(eq_dates))):
        curr_date = eq_dates[d_idx]
        eq_open_curr = float(eq_open_arr[d_idx])
        eq_close_curr = float(eq_close_arr[d_idx])
        shy_idx = d_idx - shy_offset
        shy_open_curr = float(shy_open_arr[shy_idx])
        shy_close_curr = float(shy_close_arr[shy_idx])

        if step_idx == 0:
            if fixed_eq_weight is not None:
                active_signal_date = curr_date
                active_target_w_eq = fixed_eq_weight
            else:
                assert target_weights_by_date is not None
                active_signal_date = eq_dates[d_idx - fill_delay]
                active_target_w_eq = float(target_weights_by_date.loc[active_signal_date])

            target_w_shy = 1.0 - active_target_w_eq
            open_pre_equity = initial_equity
            drifted_open_w_eq = float("nan")
            traded = True
            traded_notional = open_pre_equity * (active_target_w_eq + target_w_shy)
            trade_cost = cost_rate * traded_notional
            open_post_equity = open_pre_equity - trade_cost
            if open_post_equity <= 0.0:
                raise ValueError(
                    f"Transaction cost {trade_cost} exhausted open equity {open_pre_equity} on {curr_date}"
                )
            open_post_w_eq = active_target_w_eq
            open_post_w_shy = target_w_shy
        else:
            prev_date = eq_dates[d_idx - 1]
            eq_close_prev = float(eq_close_arr[d_idx - 1])
            shy_close_prev = float(shy_close_arr[shy_idx - 1])

            eq_open_pre_val = prev_close_eq_val * (eq_open_curr / eq_close_prev)
            shy_open_pre_val = prev_close_shy_val * (shy_open_curr / shy_close_prev)
            open_pre_equity = eq_open_pre_val + shy_open_pre_val
            drifted_open_w_eq = eq_open_pre_val / open_pre_equity

            if rebalance_mode == "monthly":
                is_rebalance_day = curr_date[:7] != prev_date[:7]
                if is_rebalance_day:
                    if fixed_eq_weight is not None:
                        active_signal_date = curr_date
                        active_target_w_eq = fixed_eq_weight
                    else:
                        assert target_weights_by_date is not None
                        active_signal_date = eq_dates[d_idx - fill_delay]
                        active_target_w_eq = float(target_weights_by_date.loc[active_signal_date])
                # On non-rebalance mid-month days, keep active_signal_date and active_target_w_eq held.
                do_trade = is_rebalance_day
            else:
                assert target_weights_by_date is not None
                active_signal_date = eq_dates[d_idx - fill_delay]
                active_target_w_eq = float(target_weights_by_date.loc[active_signal_date])
                do_trade = abs(active_target_w_eq - drifted_open_w_eq) > rebalance_buffer + REBALANCE_EPS

            if do_trade:
                weight_diff = abs(active_target_w_eq - drifted_open_w_eq)
                traded = True
                traded_notional = 2.0 * weight_diff * open_pre_equity
                trade_cost = cost_rate * traded_notional
                open_post_equity = open_pre_equity - trade_cost
                if open_post_equity <= 0.0:
                    raise ValueError(
                        f"Transaction cost {trade_cost} exhausted open equity {open_pre_equity} on {curr_date}"
                    )
                open_post_w_eq = active_target_w_eq
                open_post_w_shy = 1.0 - active_target_w_eq
            else:
                traded = False
                traded_notional = 0.0
                trade_cost = 0.0
                open_post_equity = open_pre_equity
                open_post_w_eq = drifted_open_w_eq
                open_post_w_shy = 1.0 - drifted_open_w_eq

        eq_open_post_val = open_post_equity * open_post_w_eq
        shy_open_post_val = open_post_equity * open_post_w_shy

        close_eq_val = eq_open_post_val * (eq_close_curr / eq_open_curr)
        close_shy_val = shy_open_post_val * (shy_close_curr / shy_open_curr)
        close_equity = close_eq_val + close_shy_val
        close_w_eq = close_eq_val / close_equity
        close_w_shy = close_shy_val / close_equity

        prev_close_eq_val = close_eq_val
        prev_close_shy_val = close_shy_val

        records.append(
            {
                "date": curr_date,
                "signal_date": active_signal_date,
                "target_eq_weight": active_target_w_eq,
                "open_pre_equity": open_pre_equity,
                "drifted_open_eq_weight": drifted_open_w_eq,
                "traded": traded,
                "traded_notional": traded_notional,
                "trade_cost": trade_cost,
                "open_post_equity": open_post_equity,
                "open_post_eq_weight": open_post_w_eq,
                "open_post_shy_weight": open_post_w_shy,
                "close_eq_val": close_eq_val,
                "close_shy_val": close_shy_val,
                "close_equity": close_equity,
                "close_eq_weight": close_w_eq,
                "close_shy_weight": close_w_shy,
            }
        )

    ledger = pd.DataFrame(records).set_index("date", drop=True)
    return ledger[list(LEDGER_COLUMNS)]


def _validate_engine_inputs(
    eq_prices: pd.DataFrame,
    shy_prices: pd.DataFrame,
    target_eq_weights: pd.Series,
    start_date: str,
    rebalance_buffer: float,
    cost_rate: float,
    initial_equity: float,
    fill_delay: int,
    rebalance_mode: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, list[str], int, float, float, float, int]:
    """Validate all engine inputs and return normalized frames and validated scalars."""
    if rebalance_mode not in ("daily_buffer", "monthly"):
        raise ValueError(
            f"rebalance_mode must be 'daily_buffer' or 'monthly', got {rebalance_mode!r}"
        )
    buf = require_finite_float(rebalance_buffer, "rebalance_buffer", min_val=0.0, max_val=1.0)
    c_rate = require_finite_float(
        cost_rate, "cost_rate", min_val=0.0, max_val=1.0, max_exclusive=True
    )
    v0 = require_finite_float(
        initial_equity, "initial_equity", min_val=0.0, min_exclusive=True
    )
    fd = require_int(fill_delay, "fill_delay", min_val=1)
    if fd not in (1, 2):
        raise ValueError(f"fill_delay must be 1 or 2, got {fd}")
    if rebalance_mode == "monthly" and fd != 1:
        raise ValueError(f"monthly rebalance_mode requires fill_delay=1, got {fd}")

    if not isinstance(target_eq_weights, pd.Series) or target_eq_weights.empty:
        raise ValueError("target_eq_weights must be a non-empty pandas Series")
    if pd.api.types.is_bool_dtype(target_eq_weights.dtype):
        raise ValueError("target_eq_weights must not have boolean dtype")

    eq_df = normalize_price_df(eq_prices, "eq_prices")
    shy_df = normalize_price_df(shy_prices, "shy_prices")

    weights = target_eq_weights.copy()
    weights.index = weights.index.astype(str)
    if weights.index.duplicated().any():
        raise ValueError("target_eq_weights index contains duplicate dates")

    eq_dates = list(eq_df.index.astype(str))
    start_matches = [i for i, d in enumerate(eq_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No equity trading dates found on or after '{start_date}'")

    first_trade_idx = start_matches[0]
    if first_trade_idx < fd:
        raise ValueError(
            f"eq_prices must include at least {fd} trading day(s) before "
            f"'{eq_dates[first_trade_idx]}' to supply the prior close signal"
        )

    required_dates = eq_dates[first_trade_idx - fd :]
    assert_exact_date_alignment(required_dates, shy_df, required_dates[0])

    for d in required_dates:
        if d not in weights.index:
            raise ValueError(f"Date '{d}' missing from target_eq_weights index")
        w_val = float(weights.loc[d])
        if not np.isfinite(w_val):
            raise ValueError(f"target_eq_weights is NaN or non-finite on date '{d}'")
        if w_val < 0.0 or w_val > 1.0:
            raise ValueError(
                f"target_eq_weights on '{d}' is {w_val}, must be in [0.0, 1.0]"
            )

    return eq_df, shy_df, weights.astype(float), eq_dates, first_trade_idx, buf, c_rate, v0, fd


def run_portfolio_engine(
    eq_prices: pd.DataFrame,
    shy_prices: pd.DataFrame,
    target_eq_weights: pd.Series,
    start_date: str = "2002-08",
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    rebalance_mode: str = "daily_buffer",
) -> pd.DataFrame:
    """Run the two-step daily portfolio accounting engine."""
    eq_df, shy_df, weights, eq_dates, first_trade_idx, buf, c_rate, v0, fd = _validate_engine_inputs(
        eq_prices=eq_prices,
        shy_prices=shy_prices,
        target_eq_weights=target_eq_weights,
        start_date=start_date,
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=fill_delay,
        rebalance_mode=rebalance_mode,
    )

    eq_open_arr = eq_df["open"].to_numpy(dtype=float)
    eq_close_arr = eq_df["close"].to_numpy(dtype=float)
    shy_loc = shy_df.loc[eq_dates[first_trade_idx - 1 :]]
    shy_open_arr = shy_loc["open"].to_numpy(dtype=float)
    shy_close_arr = shy_loc["close"].to_numpy(dtype=float)

    return simulate_two_step_accounting(
        eq_dates=eq_dates,
        first_trade_idx=first_trade_idx,
        eq_open_arr=eq_open_arr,
        eq_close_arr=eq_close_arr,
        shy_open_arr=shy_open_arr,
        shy_close_arr=shy_close_arr,
        shy_offset=first_trade_idx - 1,
        target_weights_by_date=weights,
        fixed_eq_weight=None,
        rebalance_mode=rebalance_mode,
        rebalance_buffer=buf,
        cost_rate=c_rate,
        initial_equity=v0,
        fill_delay=fd,
    )
