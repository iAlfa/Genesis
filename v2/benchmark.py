"""Equal-risk monthly-rebalanced SPY/SHY benchmark engine and bisection solver.

Implements Section B of the Session 3 specification (DEC-3, DEC-4, DEC-5, DEC-7)
and Amendments 3 and 5:
- Fixed SPY weight w in [0, 1], SHY weight 1 - w.
- Two-step daily accounting matching run_portfolio_engine (overnight Close t-1 to Open t,
  open rebalance and cost deduction, intraday Open t to Close t).
- Day 1 enters from cash V0 = initial_equity and pays c * 1.0 * V0 (ASSUMPTION B1).
- Subsequent rebalances occur at the open of the first trading day of each calendar month
  (YYYY-MM change from prior trading day) with cost = 2 * c * |w - drifted_w| * open_pre_equity
  and no 5 pp buffer; no double charge if Day 1 is also a month start (ASSUMPTION B2).
- solve_benchmark bisects w in [0, 1] up to max_iter iterations to match target_max_dd
  within tol = 0.0001 (ASSUMPTION B3).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v2.metrics import compute_cagr, compute_max_drawdown
from v2.portfolio_engine import _normalize_price_df


def run_benchmark(
    spy_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    spy_weight: float,
    start_date: str,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
) -> pd.DataFrame:
    """Run the monthly-rebalanced fixed-weight SPY/SHY benchmark.

    Parameters
    ----------
    spy_df : pd.DataFrame
        SPY adjusted daily prices with 'open' and 'close' columns (and 'date' column or index).
    shy_df : pd.DataFrame
        SHY adjusted daily prices with 'open' and 'close' columns (and 'date' column or index).
    spy_weight : float
        Fixed target SPY weight w in [0.0, 1.0]; SHY target weight is 1.0 - w.
    start_date : str
        First trading day (YYYY-MM-DD) or start month prefix (YYYY-MM), matching
        run_portfolio_engine start_date semantics.
    cost_rate : float
        Per-side transaction cost rate (default 0.0003 for 3 bps).
    initial_equity : float
        Starting portfolio value V0 before Day 1 entry cost (default 1.0).
    """
    if np.isnan(spy_weight) or spy_weight < 0.0 or spy_weight > 1.0:
        raise ValueError(f"spy_weight must be in [0.0, 1.0], got {spy_weight}")
    if np.isnan(cost_rate) or cost_rate < 0.0:
        raise ValueError(f"cost_rate must be >= 0, got {cost_rate}")
    if np.isnan(initial_equity) or initial_equity <= 0.0:
        raise ValueError(f"initial_equity must be > 0, got {initial_equity}")

    spy_norm = _normalize_price_df(spy_df, "spy_df")
    shy_norm = _normalize_price_df(shy_df, "shy_df")

    if not spy_norm.index.astype(str).is_monotonic_increasing:
        raise ValueError("spy_df dates must be strictly increasing")
    if not shy_norm.index.astype(str).is_monotonic_increasing:
        raise ValueError("shy_df dates must be strictly increasing")

    spy_dates = list(spy_norm.index.astype(str))
    start_matches = [i for i, d in enumerate(spy_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No SPY trading dates found on or after '{start_date}'")

    first_trade_idx = start_matches[0]
    active_dates = spy_dates[first_trade_idx:]
    for d in active_dates:
        if d not in shy_norm.index:
            raise ValueError(f"Date '{d}' present in SPY but missing from SHY")

    shy_slice_dates = list(shy_norm.loc[active_dates[0] :].index.astype(str))
    if shy_slice_dates[: len(active_dates)] != active_dates:
        raise ValueError(
            "SPY and SHY dates are not aligned in identical order over the active period"
        )

    target_w_spy = float(spy_weight)
    target_w_shy = 1.0 - target_w_spy
    c_rate = float(cost_rate)

    records: list[dict[str, float | int | str | bool]] = []
    prev_close_spy_val = 0.0
    prev_close_shy_val = 0.0

    for step_idx, d_idx in enumerate(range(first_trade_idx, len(spy_dates))):
        curr_date = spy_dates[d_idx]
        spy_open_curr = float(spy_norm.loc[curr_date, "open"])
        spy_close_curr = float(spy_norm.loc[curr_date, "close"])
        shy_open_curr = float(shy_norm.loc[curr_date, "open"])
        shy_close_curr = float(shy_norm.loc[curr_date, "close"])

        if step_idx == 0:
            # ASSUMPTION (B1): Day one enters from cash V0 = initial_equity and pays
            # cost = cost_rate * 1.0 * V0 (same as strategy, DEC-3/DEC-7); no double
            # charge if Day 1 is also a month start.
            open_pre_equity = float(initial_equity)
            drifted_open_w_spy = float("nan")
            traded = True
            traded_notional = open_pre_equity * (target_w_spy + target_w_shy)
            trade_cost = c_rate * traded_notional
            open_post_equity = open_pre_equity - trade_cost
            open_post_w_spy = target_w_spy
            open_post_w_shy = target_w_shy
        else:
            prev_date = spy_dates[d_idx - 1]
            spy_close_prev = float(spy_norm.loc[prev_date, "close"])
            shy_close_prev = float(shy_norm.loc[prev_date, "close"])

            spy_open_pre_val = prev_close_spy_val * (spy_open_curr / spy_close_prev)
            shy_open_pre_val = prev_close_shy_val * (shy_open_curr / shy_close_prev)
            open_pre_equity = spy_open_pre_val + shy_open_pre_val
            drifted_open_w_spy = spy_open_pre_val / open_pre_equity

            # ASSUMPTION (B2): Rebalance at the open of the first trading day of each
            # calendar month (detected via YYYY-MM change curr_date[:7] != prev_date[:7]),
            # with zero rebalance buffer and cost = 2 * c * |target_w - drifted_w| * open_pre_equity.
            if curr_date[:7] != prev_date[:7]:
                weight_diff = abs(target_w_spy - drifted_open_w_spy)
                traded = True
                traded_notional = 2.0 * weight_diff * open_pre_equity
                trade_cost = c_rate * traded_notional
                open_post_equity = open_pre_equity - trade_cost
                open_post_w_spy = target_w_spy
                open_post_w_shy = target_w_shy
            else:
                traded = False
                traded_notional = 0.0
                trade_cost = 0.0
                open_post_equity = open_pre_equity
                open_post_w_spy = drifted_open_w_spy
                open_post_w_shy = 1.0 - drifted_open_w_spy

        spy_open_post_val = open_post_equity * open_post_w_spy
        shy_open_post_val = open_post_equity * open_post_w_shy

        close_spy_val = spy_open_post_val * (spy_close_curr / spy_open_curr)
        close_shy_val = shy_open_post_val * (shy_close_curr / shy_open_curr)
        close_equity = close_spy_val + close_shy_val
        close_w_spy = close_spy_val / close_equity
        close_w_shy = close_shy_val / close_equity

        prev_close_spy_val = close_spy_val
        prev_close_shy_val = close_shy_val

        records.append(
            {
                "date": curr_date,
                "target_spy_weight": target_w_spy,
                "open_pre_equity": open_pre_equity,
                "drifted_open_spy_weight": drifted_open_w_spy,
                "traded": traded,
                "traded_notional": traded_notional,
                "trade_cost": trade_cost,
                "open_post_equity": open_post_equity,
                "open_post_spy_weight": open_post_w_spy,
                "open_post_shy_weight": open_post_w_shy,
                "close_spy_val": close_spy_val,
                "close_shy_val": close_shy_val,
                "close_equity": close_equity,
                "close_spy_weight": close_w_spy,
                "close_shy_weight": close_w_shy,
            }
        )

    return pd.DataFrame(records).set_index("date", drop=True)


def solve_benchmark(
    spy_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    start_date: str,
    target_max_dd: float,
    cost_rate: float = 0.0003,
    tol: float = 0.0001,
    max_iter: int = 100,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Solve via bisection for fixed SPY weight w in [0, 1] matching target_max_dd.

    ASSUMPTION (B3): Bisection assumes benchmark never-reset max DD rises monotonically
    with SPY weight w on [0, 1] (DD(w=0) <= target_max_dd <= DD(w=1)). Raises ValueError
    if target_max_dd is outside [DD(w=0), DD(w=1)], if non-monotonicity is detected, or
    if bisection does not converge within max_iter iterations.
    """
    if np.isnan(target_max_dd) or target_max_dd < 0.0 or target_max_dd >= 1.0:
        raise ValueError(f"target_max_dd must be in [0.0, 1.0), got {target_max_dd}")
    if np.isnan(tol) or tol <= 0.0:
        raise ValueError(f"tol must be > 0, got {tol}")
    if max_iter < 1:
        raise ValueError(f"max_iter must be >= 1, got {max_iter}")

    led_0 = run_benchmark(
        spy_df,
        shy_df,
        0.0,
        start_date,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
    )
    dd_0 = compute_max_drawdown(led_0, initial_peak=initial_equity)

    led_1 = run_benchmark(
        spy_df,
        shy_df,
        1.0,
        start_date,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
    )
    dd_1 = compute_max_drawdown(led_1, initial_peak=initial_equity)

    if dd_0 > dd_1 + 1e-12:
        raise ValueError(
            f"Benchmark max DD is non-monotone at endpoints: DD(w=0)={dd_0} > DD(w=1)={dd_1}"
        )

    if target_max_dd < dd_0 or target_max_dd > dd_1:
        raise ValueError(
            f"target_max_dd ({target_max_dd}) is outside [DD(w=0)={dd_0}, DD(w=1)={dd_1}]"
        )

    lo = 0.0
    hi = 1.0
    dd_lo = dd_0
    dd_hi = dd_1
    last_diff = float("inf")

    for iteration in range(1, max_iter + 1):
        mid = 0.5 * (lo + hi)
        led_mid = run_benchmark(
            spy_df,
            shy_df,
            mid,
            start_date,
            cost_rate=cost_rate,
            initial_equity=initial_equity,
        )
        dd_mid = compute_max_drawdown(led_mid, initial_peak=initial_equity)

        if dd_mid < dd_lo - 1e-12 or dd_mid > dd_hi + 1e-12:
            raise ValueError(
                f"Benchmark max DD is non-monotone at w={mid}: DD(w)={dd_mid} "
                f"outside bracket [{dd_lo}, {dd_hi}]"
            )

        last_diff = abs(dd_mid - target_max_dd)
        if last_diff <= tol:
            return {
                "spy_weight": mid,
                "max_dd": dd_mid,
                "cagr": compute_cagr(led_mid, initial_equity=initial_equity),
                "ledger": led_mid,
                "iterations": iteration,
            }

        if dd_mid < target_max_dd:
            lo = mid
            dd_lo = dd_mid
        else:
            hi = mid
            dd_hi = dd_mid

    raise ValueError(
        f"solve_benchmark did not converge within {max_iter} iterations "
        f"(last |DD - target| = {last_diff}, tol = {tol})"
    )
