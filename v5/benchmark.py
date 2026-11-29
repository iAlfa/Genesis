"""Genesis v5 matched-drawdown static 50/30/20 + BIL benchmark and bisection solver."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v5.portfolio_engine import run_engine, run_engine_arrays
from v5.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_base_weights,
)


def build_static_target_weights(
    dates: list[str],
    base_weights: dict[str, float],
    alpha: float,
    cash_ticker: str = "BIL",
) -> pd.DataFrame:
    w_base = validate_base_weights(base_weights)
    a = require_finite_float(alpha, "alpha", min_val=0.0, max_val=1.0)
    cols = list(w_base.keys()) + [cash_ticker]
    data = {t: np.full(len(dates), a * w_base[t], dtype=float) for t in w_base}
    data[cash_ticker] = np.full(len(dates), 1.0 - a, dtype=float)
    return pd.DataFrame(data, index=pd.Index(dates, name="date"), columns=cols, dtype=float)


def _eval_alpha_arrays(
    dates: list[str],
    first_trade_idx: int,
    open_mat: np.ndarray,
    close_mat: np.ndarray,
    base_vec: np.ndarray,
    alpha: float,
    cost_rate: float,
    rebalance_buffer: float,
    initial_equity: float,
    fill_delay: int,
    rebalance_mode: str = "daily_ntz_edge",
) -> dict[str, Any]:
    n_days, n_assets = open_mat.shape
    tw_row = np.empty(n_assets, dtype=float)
    tw_row[:-1] = alpha * base_vec
    tw_row[-1] = max(0.0, 1.0 - alpha)
    target_w_mat = np.broadcast_to(tw_row, (n_days, n_assets))
    return run_engine_arrays(
        dates=dates,
        first_trade_idx=first_trade_idx,
        open_mat=open_mat,
        close_mat=close_mat,
        target_w_mat=target_w_mat,
        rebalance_mode=rebalance_mode,
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=fill_delay,
        compute_metrics_only=True,
    )


def solve_benchmark(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    base_weights: dict[str, float],
    target_max_dd: float,
    start_date: str,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
    tol: float = 0.0001,
    max_iter: int = 100,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    cash_ticker: str = "BIL",
    rebalance_mode: str = "daily_ntz_edge",
) -> dict[str, Any]:
    """Find static alpha in [0, 1] matching target_max_dd within tol via monotone bisection."""
    w_base = validate_base_weights(base_weights)
    tgt_dd = require_finite_float(target_max_dd, "target_max_dd", min_val=0.0, max_val=1.0, max_exclusive=True)
    buf = require_finite_float(rebalance_buffer, "rebalance_buffer", min_val=0.0, max_val=0.5)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    t_tol = require_finite_float(tol, "tol", min_val=0.0, min_exclusive=True)
    m_iter = require_int(max_iter, "max_iter", min_val=1)
    init_eq = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    ordered_risky = tuple(w_base.keys())
    all_tickers = ordered_risky + (cash_ticker,)
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("open", "close")) for t in ordered_risky}
    normed[cash_ticker] = normalize_price_df(cash_df, name=cash_ticker, required_cols=("open", "close"))
    dates = assert_exact_date_alignment(normed)
    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No session found on or after start_date '{start_date}'")
    first_idx = start_matches[0]
    if first_idx < fd:
        raise ValueError(f"first_trade_idx={first_idx} < fill_delay={fd}")

    open_mat = np.column_stack([normed[t]["open"].to_numpy(dtype=float) for t in all_tickers])
    close_mat = np.column_stack([normed[t]["close"].to_numpy(dtype=float) for t in all_tickers])
    base_vec = np.array([w_base[t] for t in ordered_risky], dtype=float)

    res_0 = _eval_alpha_arrays(dates, first_idx, open_mat, close_mat, base_vec, 0.0, cr, buf, init_eq, fd, rebalance_mode)
    res_1 = _eval_alpha_arrays(dates, first_idx, open_mat, close_mat, base_vec, 1.0, cr, buf, init_eq, fd, rebalance_mode)
    dd_0 = float(res_0["max_dd"])
    dd_1 = float(res_1["max_dd"])
    if dd_0 > dd_1 + 1e-12:
        raise ValueError(f"Non-monotonic benchmark endpoints: dd(0)={dd_0} > dd(1)={dd_1}")

    def _build_full(alpha_val: float, status: str, bracket_ok: bool, iters: int) -> dict[str, Any]:
        tw = build_static_target_weights(dates, w_base, alpha_val, cash_ticker=cash_ticker)
        full = run_engine(
            risky_frames={t: normed[t] for t in ordered_risky},
            cash_df=normed[cash_ticker],
            target_weights=tw,
            start_date=start_date,
            rebalance_mode=rebalance_mode,
            rebalance_buffer=buf,
            cost_rate=cr,
            initial_equity=init_eq,
            fill_delay=fd,
            cash_ticker=cash_ticker,
        )
        return {
            "alpha_star": float(alpha_val),
            "bench_cagr": float(full["cagr"]),
            "bench_max_dd": float(full["max_dd"]),
            "bench_turnover": float(full["annualized_turnover"]),
            "dd_0": dd_0,
            "dd_1": dd_1,
            "bracket_ok": bracket_ok,
            "bracket_status": status,
            "iterations": iters,
            "ledger": full["ledger"],
        }

    if tgt_dd > dd_1 + t_tol:
        return _build_full(1.0, "EXCEEDS_UNMASKED_MAX_DD", False, 0)
    if tgt_dd < dd_0 - t_tol:
        return _build_full(0.0, "BELOW_CASH_MAX_DD", False, 0)
    if abs(dd_0 - tgt_dd) <= t_tol:
        return _build_full(0.0, "BRACKETED", True, 0)
    if abs(dd_1 - tgt_dd) <= t_tol:
        return _build_full(1.0, "BRACKETED", True, 0)

    lo, hi = 0.0, 1.0
    dd_lo, dd_hi = dd_0, dd_1
    best_alpha = 0.5
    for it in range(1, m_iter + 1):
        mid = 0.5 * (lo + hi)
        res_mid = _eval_alpha_arrays(dates, first_idx, open_mat, close_mat, base_vec, mid, cr, buf, init_eq, fd, rebalance_mode)
        dd_mid = float(res_mid["max_dd"])
        if dd_mid + 1e-12 < dd_lo or dd_mid - 1e-12 > dd_hi:
            raise ValueError(
                f"Benchmark Max DD non-monotone during bisection: alpha={mid}, dd={dd_mid} not in [{dd_lo}, {dd_hi}]"
            )
        best_alpha = mid
        if abs(dd_mid - tgt_dd) <= t_tol:
            return _build_full(mid, "BRACKETED", True, it)
        if dd_mid < tgt_dd:
            lo = mid
            dd_lo = dd_mid
        else:
            hi = mid
            dd_hi = dd_mid

    return _build_full(best_alpha, "MAX_ITER_REACHED", True, m_iter)


def evaluate_fixed_benchmark(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    base_weights: dict[str, float],
    alpha: float,
    start_date: str,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    cash_ticker: str = "BIL",
    rebalance_mode: str = "daily_ntz_edge",
) -> dict[str, Any]:
    """Run benchmark at a pre-locked alpha (DEC-4 stress benchmark rule)."""
    w_base = validate_base_weights(base_weights)
    ordered_risky = tuple(w_base.keys())
    normed_risky = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("open", "close")) for t in ordered_risky}
    normed_cash = normalize_price_df(cash_df, name=cash_ticker, required_cols=("open", "close"))
    dates = assert_exact_date_alignment({**normed_risky, cash_ticker: normed_cash})
    tw = build_static_target_weights(dates, w_base, alpha, cash_ticker=cash_ticker)
    return run_engine(
        risky_frames=normed_risky,
        cash_df=normed_cash,
        target_weights=tw,
        start_date=start_date,
        rebalance_mode=rebalance_mode,
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=fill_delay,
        cash_ticker=cash_ticker,
    )
