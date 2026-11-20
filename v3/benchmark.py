"""Genesis v3 equal-risk monthly-rebalanced benchmark and bisection solver (Section 2.4).

Shares two-step daily accounting with `v3/portfolio_engine.py` and fixes all v2
adversarial-review limitations (V3-DEC-11):
- Endpoint short-circuit at w=0.0 and w=1.0 before bisection (iterations=0).
- Finite-input and cost_rate < 1.0 guards, plus non-positive post-cost equity guard.
- Exact 1-to-1 date equality between equity ETF and SHY (no ignored trailing dates).
- Pre-normalizes frames once before bisection (Finding 14).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v3.metrics import compute_cagr, compute_max_drawdown
from v3.portfolio_engine import simulate_two_step_accounting
from v3.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
)

BRACKET_EPS: float = 1e-12


def _prepare_benchmark_arrays(
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    start_date: str,
) -> tuple[list[str], int, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    eq_norm = normalize_price_df(eq_df, "eq_df")
    shy_norm = normalize_price_df(shy_df, "shy_df")

    eq_dates = list(eq_norm.index.astype(str))
    start_matches = [i for i, d in enumerate(eq_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No equity trading dates found on or after '{start_date}'")

    first_trade_idx = start_matches[0]
    active_dates = eq_dates[first_trade_idx:]
    assert_exact_date_alignment(active_dates, shy_norm, active_dates[0])

    shy_active = shy_norm.loc[active_dates]
    return (
        eq_dates,
        first_trade_idx,
        eq_norm["open"].to_numpy(dtype=float),
        eq_norm["close"].to_numpy(dtype=float),
        shy_active["open"].to_numpy(dtype=float),
        shy_active["close"].to_numpy(dtype=float),
    )


def _run_benchmark_from_arrays(
    eq_dates: list[str],
    first_trade_idx: int,
    eq_open_arr: np.ndarray,
    eq_close_arr: np.ndarray,
    shy_open_arr: np.ndarray,
    shy_close_arr: np.ndarray,
    eq_weight: float,
    cost_rate: float,
    initial_equity: float,
) -> pd.DataFrame:
    ledger = simulate_two_step_accounting(
        eq_dates=eq_dates,
        first_trade_idx=first_trade_idx,
        eq_open_arr=eq_open_arr,
        eq_close_arr=eq_close_arr,
        shy_open_arr=shy_open_arr,
        shy_close_arr=shy_close_arr,
        shy_offset=first_trade_idx,
        target_weights_by_date=None,
        fixed_eq_weight=eq_weight,
        rebalance_mode="monthly",
        rebalance_buffer=0.0,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=1,
    )
    return ledger.drop(columns=["signal_date"])


def run_benchmark(
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    eq_weight: float,
    start_date: str,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
) -> pd.DataFrame:
    """Run the monthly-rebalanced fixed-weight Equity/SHY benchmark."""
    w_eq = require_finite_float(eq_weight, "eq_weight", min_val=0.0, max_val=1.0)
    c_rate = require_finite_float(
        cost_rate, "cost_rate", min_val=0.0, max_val=1.0, max_exclusive=True
    )
    v0 = require_finite_float(
        initial_equity, "initial_equity", min_val=0.0, min_exclusive=True
    )
    arrays = _prepare_benchmark_arrays(eq_df, shy_df, start_date)
    return _run_benchmark_from_arrays(*arrays, eq_weight=w_eq, cost_rate=c_rate, initial_equity=v0)


def solve_benchmark(
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    start_date: str,
    target_max_dd: float,
    cost_rate: float = 0.0003,
    tol: float = 0.0001,
    max_iter: int = 100,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Solve via bisection for fixed equity weight w in [0, 1] matching target_max_dd."""
    t_dd = require_finite_float(
        target_max_dd, "target_max_dd", min_val=0.0, max_val=1.0, max_exclusive=True
    )
    tol_f = require_finite_float(tol, "tol", min_val=0.0, min_exclusive=True)
    iters = require_int(max_iter, "max_iter", min_val=1)
    c_rate = require_finite_float(
        cost_rate, "cost_rate", min_val=0.0, max_val=1.0, max_exclusive=True
    )
    v0 = require_finite_float(
        initial_equity, "initial_equity", min_val=0.0, min_exclusive=True
    )

    arrays = _prepare_benchmark_arrays(eq_df, shy_df, start_date)

    led_0 = _run_benchmark_from_arrays(*arrays, eq_weight=0.0, cost_rate=c_rate, initial_equity=v0)
    dd_0 = compute_max_drawdown(led_0, initial_peak=v0)

    led_1 = _run_benchmark_from_arrays(*arrays, eq_weight=1.0, cost_rate=c_rate, initial_equity=v0)
    dd_1 = compute_max_drawdown(led_1, initial_peak=v0)

    if dd_0 > dd_1 + BRACKET_EPS:
        raise ValueError(
            f"Benchmark max DD is non-monotone at endpoints: DD(w=0)={dd_0} > DD(w=1)={dd_1}"
        )

    if t_dd < dd_0 - BRACKET_EPS or t_dd > dd_1 + BRACKET_EPS:
        raise ValueError(
            f"target_max_dd ({t_dd}) is outside [DD(w=0)={dd_0}, DD(w=1)={dd_1}]"
        )

    if abs(dd_0 - t_dd) <= tol_f:
        return {
            "eq_weight": 0.0,
            "max_dd": dd_0,
            "cagr": compute_cagr(led_0, initial_equity=v0),
            "ledger": led_0,
            "iterations": 0,
        }
    if abs(dd_1 - t_dd) <= tol_f:
        return {
            "eq_weight": 1.0,
            "max_dd": dd_1,
            "cagr": compute_cagr(led_1, initial_equity=v0),
            "ledger": led_1,
            "iterations": 0,
        }

    lo = 0.0
    hi = 1.0
    dd_lo = dd_0
    dd_hi = dd_1
    last_diff = float("inf")

    for iteration in range(1, iters + 1):
        mid = 0.5 * (lo + hi)
        led_mid = _run_benchmark_from_arrays(
            *arrays, eq_weight=mid, cost_rate=c_rate, initial_equity=v0
        )
        dd_mid = compute_max_drawdown(led_mid, initial_peak=v0)

        if dd_mid < dd_lo - BRACKET_EPS or dd_mid > dd_hi + BRACKET_EPS:
            raise ValueError(
                f"Benchmark max DD is non-monotone at w={mid}: DD(w)={dd_mid} "
                f"outside bracket [{dd_lo}, {dd_hi}]"
            )

        last_diff = abs(dd_mid - t_dd)
        if last_diff <= tol_f:
            return {
                "eq_weight": mid,
                "max_dd": dd_mid,
                "cagr": compute_cagr(led_mid, initial_equity=v0),
                "ledger": led_mid,
                "iterations": iteration,
            }

        if dd_mid < t_dd:
            lo = mid
            dd_lo = dd_mid
        else:
            hi = mid
            dd_hi = dd_mid

    raise ValueError(
        f"solve_benchmark did not converge within {iters} iterations "
        f"(last |DD - target| = {last_diff}, tol = {tol_f})"
    )
