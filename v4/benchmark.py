"""Genesis v4 matched-DD unmasked inverse-vol and static 1/K benchmarks (SPEC Section 2.4).

Implements V4-DEC-9:
- Binding benchmark: scaled unmasked monthly inverse-vol risk parity + cash sleeve:
  w_i(alpha) = alpha * w_tilde_i(N), w_cash(alpha) = 1 - alpha.
- Informational benchmarks: scaled static 1/K equal-weight + cash sleeve, 100% unmasked
  inverse-vol (alpha=1.0), and 100% static 1/K equal-weight.
- Bisection solver pre-extracts arrays once (Finding #12), clips cash weights to [0, 1]
  (Finding #13), short-circuits endpoints, verifies monotonicity, and explicitly flags
  non-bracketed targets (EXCEEDS_UNMASKED_MAX_DD / BELOW_CASH_MAX_DD).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v4.metrics import compute_cagr, compute_max_drawdown
from v4.portfolio_engine import (
    compute_day_of_month_indices,
    run_engine_arrays,
    run_multi_asset_engine,
)
from v4.validation import require_finite_float, require_int, validate_aligned_price_frames

BENCHMARK_DD_TOL: float = 0.0001
MONOTONICITY_EPS: float = 1e-12


def build_static_equal_weight_frame(
    dates: list[str],
    risky_tickers: tuple[str, ...],
) -> pd.DataFrame:
    """Return constant 1/K unmasked weights across `risky_tickers` indexed by `dates`."""
    if not risky_tickers:
        raise ValueError("risky_tickers must be non-empty")
    w = 1.0 / float(len(risky_tickers))
    return pd.DataFrame(
        {t: np.full(len(dates), w, dtype=float) for t in risky_tickers},
        index=pd.Index(dates, name="date"),
    )


def build_scaled_target_weights(
    unmasked_risky_weights: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    alpha: float,
) -> pd.DataFrame:
    """Scale baseline risky weights by alpha in [0, 1] and route (1 - alpha) to cash_ticker."""
    a = require_finite_float(alpha, "alpha", min_val=0.0, max_val=1.0)
    out = pd.DataFrame(index=unmasked_risky_weights.index, dtype=float)
    for t in risky_tickers:
        out[t] = unmasked_risky_weights[t].astype(float) * a
    out[cash_ticker] = np.clip(1.0 - out[list(risky_tickers)].sum(axis=1), 0.0, 1.0)
    nan_rows = unmasked_risky_weights[list(risky_tickers)].isna().any(axis=1)
    if nan_rows.any():
        out.loc[nan_rows, :] = np.nan
    return out


def run_scaled_benchmark(
    price_frames: dict[str, pd.DataFrame],
    unmasked_risky_weights: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    start_date: str = "2008-06-02",
    alpha: float = 1.0,
    cost_rate: float = 0.0005,
    initial_equity: float = 1.0,
) -> pd.DataFrame:
    """Run the monthly scaled passive benchmark through the exact multi-asset accounting engine."""
    tw = build_scaled_target_weights(unmasked_risky_weights, risky_tickers, cash_ticker, alpha)
    return run_multi_asset_engine(
        price_frames=price_frames,
        target_weights=tw,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=1,
        rebalance_offset=0,
    )


def _max_dd_from_array(close_eq: np.ndarray, initial_peak: float) -> float:
    running_peak = np.maximum(initial_peak, np.maximum.accumulate(close_eq))
    return float(np.max((running_peak - close_eq) / running_peak))


def solve_benchmark(
    price_frames: dict[str, pd.DataFrame],
    unmasked_risky_weights: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    start_date: str = "2008-06-02",
    target_max_dd: float = 0.15,
    cost_rate: float = 0.0005,
    initial_equity: float = 1.0,
    tol: float = BENCHMARK_DD_TOL,
    max_iter: int = 100,
) -> dict[str, Any]:
    """Solve alpha in [0, 1] matching `target_max_dd` within `tol` via monotone bisection."""
    t_dd = require_finite_float(target_max_dd, "target_max_dd", min_val=0.0, max_val=1.0, max_exclusive=True)
    c_rate = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    eps = require_finite_float(tol, "tol", min_val=0.0, min_exclusive=True)
    n_iter_max = require_int(max_iter, "max_iter", min_val=1)

    if not risky_tickers or cash_ticker in risky_tickers:
        raise ValueError("risky_tickers must be non-empty and must not contain cash_ticker")
    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    norm_frames, dates = validate_aligned_price_frames(
        price_frames, all_tickers, required_cols=("open", "close")
    )
    if list(unmasked_risky_weights.index.astype(str)) != dates:
        raise ValueError("unmasked_risky_weights date index must match aligned price_frames")
    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches or start_matches[0] < 1:
        raise ValueError(f"Insufficient history before start_date='{start_date}'")
    first_trade_idx = start_matches[0]

    opens = np.column_stack([norm_frames[t]["open"].to_numpy(dtype=float) for t in all_tickers])
    closes = np.column_stack([norm_frames[t]["close"].to_numpy(dtype=float) for t in all_tickers])
    unmasked_arr = unmasked_risky_weights[list(risky_tickers)].to_numpy(dtype=float)
    dom_indices = compute_day_of_month_indices(dates)
    nan_rows = np.isnan(unmasked_arr).any(axis=1)

    def _scaled_tw(alpha: float) -> np.ndarray:
        risky_w = unmasked_arr * alpha
        cash_w = np.clip(1.0 - risky_w.sum(axis=1), 0.0, 1.0)
        tw = np.column_stack([risky_w, cash_w])
        if nan_rows.any():
            tw[nan_rows, :] = np.nan
        return tw

    def _eval_dd(alpha: float) -> float:
        eq_arr = run_engine_arrays(
            dates=dates,
            opens=opens,
            closes=closes,
            tw_arr=_scaled_tw(alpha),
            all_tickers=all_tickers,
            dom_indices=dom_indices,
            first_trade_idx=first_trade_idx,
            cost_rate=c_rate,
            initial_equity=v0,
            fill_delay=1,
            rebalance_offset=0,
            return_ledger=False,
        )
        assert isinstance(eq_arr, np.ndarray)
        return _max_dd_from_array(eq_arr, v0)

    def _build_ledger(alpha: float) -> pd.DataFrame:
        led = run_engine_arrays(
            dates=dates,
            opens=opens,
            closes=closes,
            tw_arr=_scaled_tw(alpha),
            all_tickers=all_tickers,
            dom_indices=dom_indices,
            first_trade_idx=first_trade_idx,
            cost_rate=c_rate,
            initial_equity=v0,
            fill_delay=1,
            rebalance_offset=0,
            return_ledger=True,
        )
        assert isinstance(led, pd.DataFrame)
        return led

    dd_0 = _eval_dd(0.0)
    dd_1 = _eval_dd(1.0)
    if dd_0 > dd_1 + MONOTONICITY_EPS:
        raise ValueError(
            f"Benchmark DD endpoints violate monotonicity: dd(0)={dd_0:.6f} > dd(1)={dd_1:.6f}"
        )

    def _pack(status: str, alpha: float | None, eval_alpha: float, iterations: int) -> dict[str, Any]:
        led = _build_ledger(eval_alpha)
        return {
            "bracket_status": status,
            "alpha": alpha,
            "matched_max_dd": compute_max_drawdown(led, initial_peak=v0),
            "benchmark_cagr": compute_cagr(led, initial_equity=v0),
            "dd_0": dd_0,
            "dd_1": dd_1,
            "iterations": iterations,
            "ledger": led,
        }

    if t_dd > dd_1 + eps:
        return _pack("EXCEEDS_UNMASKED_MAX_DD", None, 1.0, 0)
    if t_dd < dd_0 - eps:
        return _pack("BELOW_CASH_MAX_DD", None, 0.0, 0)
    if abs(dd_0 - t_dd) <= eps:
        return _pack("OK", 0.0, 0.0, 0)
    if abs(dd_1 - t_dd) <= eps:
        return _pack("OK", 1.0, 1.0, 0)

    lo, hi = 0.0, 1.0
    dd_lo, dd_hi = dd_0, dd_1
    best_alpha = 0.5

    for it in range(1, n_iter_max + 1):
        mid = 0.5 * (lo + hi)
        dd_mid = _eval_dd(mid)
        if dd_mid < dd_lo - MONOTONICITY_EPS or dd_mid > dd_hi + MONOTONICITY_EPS:
            raise ValueError(
                f"Benchmark DD monotonicity violated at alpha={mid:.6f}: "
                f"dd_lo={dd_lo:.6f}, dd_mid={dd_mid:.6f}, dd_hi={dd_hi:.6f}"
            )
        best_alpha = mid
        if abs(dd_mid - t_dd) <= eps:
            return _pack("OK", float(mid), float(mid), it)
        if dd_mid < t_dd:
            lo, dd_lo = mid, dd_mid
        else:
            hi, dd_hi = mid, dd_mid

    return _pack("MAX_ITER_UNCONVERGED", float(best_alpha), float(best_alpha), n_iter_max)
