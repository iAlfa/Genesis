"""Genesis v7 static Equal-Risk Parity matched-drawdown benchmark solver (SPEC_v7.0.md §2.4)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v7.portfolio_engine import run_engine, run_engine_arrays
from v7.validation import (
    ZERO_STD_EPS,
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_pillar_weights,
)


def build_static_rp_weights(
    risky_frames: dict[str, pd.DataFrame],
    pillar_weights: dict[str, float],
    vol_window: int = 40,
) -> pd.DataFrame:
    """Compute causal 100%-invested static inverse-vol pillar risk-parity weights (f_i === 1)."""
    p_w = validate_pillar_weights(pillar_weights)
    v_win = require_int(vol_window, "vol_window", min_val=2)
    ordered = tuple(p_w.keys())
    if set(risky_frames.keys()) != set(ordered):
        raise ValueError(f"risky_frames keys {sorted(risky_frames.keys())} != pillar_weights {sorted(ordered)}")
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("close",)) for t in ordered}
    dates = assert_exact_date_alignment(normed)
    n_obs, n_assets = len(dates), len(ordered)
    if n_obs <= v_win:
        raise ValueError(f"Need > {v_win} observations for static RP weights, got {n_obs}")

    close_mat = np.column_stack([normed[t]["close"].to_numpy(dtype=float) for t in ordered])
    ret_mat = np.zeros((n_obs, n_assets), dtype=float)
    ret_mat[1:] = (close_mat[1:] / close_mat[:-1]) - 1.0
    cs_sq = np.vstack([np.zeros((1, n_assets), dtype=float), np.cumsum(ret_mat**2, axis=0)])
    sqrt_252 = math.sqrt(252.0)
    p_vec = np.array([p_w[t] for t in ordered], dtype=float)

    rp_mat = np.full((n_obs, n_assets), np.nan, dtype=float)
    for i in range(v_win, n_obs):
        av = np.sqrt(np.maximum(0.0, (cs_sq[i + 1] - cs_sq[i - v_win + 1]) / float(v_win))) * sqrt_252
        if np.any(av <= ZERO_STD_EPS) or not np.isfinite(av).all():
            raise ValueError(f"Non-positive asset vol on '{dates[i]}' during static RP weight calculation")
        raw = p_vec / av
        rp_mat[i] = raw / float(np.sum(raw))
    return pd.DataFrame(rp_mat, index=pd.Index(dates, name="date"), columns=list(ordered), dtype=float)


def _scale_rp_matrix(rp_mat: np.ndarray, alpha: float) -> np.ndarray:
    n_obs, n_risky = rp_mat.shape
    out = np.empty((n_obs, n_risky + 1), dtype=float)
    out[:, :-1] = alpha * rp_mat
    out[:, -1] = max(0.0, 1.0 - alpha)
    return out


def solve_benchmark(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    pillar_weights: dict[str, float],
    target_max_dd: float,
    start_date: str,
    vol_window: int = 40,
    cost_rate: float = 0.0003,
    tol: float = 0.0001,
    max_iter: int = 100,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    cash_ticker: str = "SHV",
) -> dict[str, Any]:
    """Find static alpha in [0, 1] matching target_max_dd via monotone bisection on smooth monthly RP."""
    p_w = validate_pillar_weights(pillar_weights)
    tgt_dd = require_finite_float(target_max_dd, "target_max_dd", min_val=0.0, max_val=1.0, max_exclusive=True)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    t_tol = require_finite_float(tol, "tol", min_val=0.0, min_exclusive=True)
    m_iter = require_int(max_iter, "max_iter", min_val=1)
    init_eq = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    ordered = tuple(p_w.keys())
    if set(risky_frames.keys()) != set(ordered):
        raise ValueError(f"risky_frames keys {sorted(risky_frames.keys())} != pillar_weights {sorted(ordered)}")
    all_tickers = ordered + (cash_ticker,)
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("open", "close")) for t in ordered}
    normed[cash_ticker] = normalize_price_df(cash_df, name=cash_ticker, required_cols=("open", "close"))
    dates = assert_exact_date_alignment(normed)

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No session found on or after start_date '{start_date}'")
    first_idx = start_matches[0]

    rp_df = build_static_rp_weights({t: normed[t] for t in ordered}, p_w, vol_window=vol_window)
    rp_mat = rp_df.to_numpy(dtype=float)
    open_mat = np.column_stack([normed[t]["open"].to_numpy(dtype=float) for t in all_tickers])
    close_mat = np.column_stack([normed[t]["close"].to_numpy(dtype=float) for t in all_tickers])

    def _eval(a: float) -> dict[str, Any]:
        return run_engine_arrays(
            dates=dates,
            first_trade_idx=first_idx,
            open_mat=open_mat,
            close_mat=close_mat,
            target_w_mat=_scale_rp_matrix(rp_mat, a),
            rebalance_mode="periodic_21d_exact",
            inertia_band=0.0,
            rebalance_offset=0,
            cost_rate=cr,
            initial_equity=init_eq,
            fill_delay=fd,
            compute_metrics_only=True,
        )

    dd_0 = float(_eval(0.0)["max_dd"])
    dd_1 = float(_eval(1.0)["max_dd"])
    if dd_0 > dd_1 + 1e-12:
        raise ValueError(f"Benchmark monotonicity violated: dd(0)={dd_0:.6f} > dd(1)={dd_1:.6f}")

    def _build_full(alpha_val: float, status: str, ok: bool, n_iter: int) -> dict[str, Any]:
        full = run_engine_arrays(
            dates=dates,
            first_trade_idx=first_idx,
            open_mat=open_mat,
            close_mat=close_mat,
            target_w_mat=_scale_rp_matrix(rp_mat, alpha_val),
            rebalance_mode="periodic_21d_exact",
            inertia_band=0.0,
            rebalance_offset=0,
            cost_rate=cr,
            initial_equity=init_eq,
            fill_delay=fd,
            compute_metrics_only=False,
            tickers=all_tickers,
        )
        return {
            "alpha_star": float(alpha_val),
            "bench_cagr": float(full["cagr"]),
            "bench_max_dd": float(full["max_dd"]),
            "dd_match_err": abs(float(full["max_dd"]) - tgt_dd),
            "bench_turnover": float(full["annualized_turnover"]),
            "bracket_ok": ok,
            "bracket_status": status,
            "iterations": n_iter,
            "dd_at_0": dd_0,
            "dd_at_1": dd_1,
            "ledger": full["ledger"],
        }

    if tgt_dd > dd_1 + t_tol:
        return _build_full(1.0, "EXCEEDS_UNMASKED_MAX_DD", False, 0)
    if tgt_dd < dd_0 - t_tol:
        return _build_full(0.0, "BELOW_CASH_MAX_DD", False, 0)
    if abs(dd_0 - tgt_dd) <= t_tol:
        return _build_full(0.0, "MATCHED_AT_ZERO", True, 0)
    if abs(dd_1 - tgt_dd) <= t_tol:
        return _build_full(1.0, "MATCHED_AT_ONE", True, 0)

    lo, hi = 0.0, 1.0
    best_alpha, best_err = 0.5, float("inf")
    for it in range(1, m_iter + 1):
        mid = 0.5 * (lo + hi)
        dd_mid = float(_eval(mid)["max_dd"])
        err = abs(dd_mid - tgt_dd)
        if err < best_err:
            best_err = err
            best_alpha = mid
        if err <= t_tol:
            return _build_full(mid, "CONVERGED", True, it)
        if dd_mid < tgt_dd:
            lo = mid
        else:
            hi = mid

    return _build_full(best_alpha, "MAX_ITER_REACHED", False, m_iter)


def evaluate_fixed_rp_benchmark(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    pillar_weights: dict[str, float],
    alpha: float,
    start_date: str,
    vol_window: int = 40,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    cash_ticker: str = "SHV",
) -> dict[str, Any]:
    p_w = validate_pillar_weights(pillar_weights)
    a_val = require_finite_float(alpha, "alpha", min_val=0.0, max_val=1.0)
    ordered = tuple(p_w.keys())
    if set(risky_frames.keys()) != set(ordered):
        raise ValueError(f"risky_frames keys {sorted(risky_frames.keys())} != pillar_weights {sorted(ordered)}")
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("open", "close")) for t in ordered}
    normed_cash = normalize_price_df(cash_df, name=cash_ticker, required_cols=("open", "close"))
    dates = assert_exact_date_alignment({**normed, cash_ticker: normed_cash})
    rp_df = build_static_rp_weights(normed, p_w, vol_window=vol_window)
    tw_mat = _scale_rp_matrix(rp_df.to_numpy(dtype=float), a_val)
    tw_df = pd.DataFrame(tw_mat, index=pd.Index(dates, name="date"), columns=list(ordered) + [cash_ticker], dtype=float)
    return run_engine(
        risky_frames=normed,
        cash_df=normed_cash,
        target_weights=tw_df,
        start_date=start_date,
        rebalance_mode="periodic_21d_exact",
        inertia_band=0.0,
        rebalance_offset=0,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=fill_delay,
        cash_ticker=cash_ticker,
    )
