"""Static Equal-Risk Parity benchmark (f===1, symmetric 50/50 blended vol) & monotone DD bisection for Genesis v10."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v10.ewmac_signal import (
    LONG_VOL_WINDOW,
    SIGNAL_VOL_WINDOW,
    compute_sizing_vol_matrix,
)
from v10.portfolio_engine import run_engine_arrays
from v10.validation import (
    ZERO_STD_EPS,
    require_finite_float,
    require_int,
    validate_pillar_weights,
)


def _max_dd_arr(eq: np.ndarray) -> float:
    peaks = np.maximum(1.0, np.maximum.accumulate(eq))
    return float(np.max(1.0 - (eq / peaks)))


def _cagr_arr(eq: np.ndarray) -> float:
    return float(eq[-1] ** (252.0 / float(len(eq))) - 1.0)


def compute_static_rp_weights(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    pillar_weights: dict[str, float],
    first_signal_date: str | None = None,
    use_blended_vol: bool = True,
) -> pd.DataFrame:
    """Compute normalized static Equal-Risk Parity weights (sum = 1.0) using identical 50/50 sizing vol as v10."""
    p_vec = validate_pillar_weights(risky_tickers, pillar_weights)
    ref_idx = frames[risky_tickers[0]].index
    for t in risky_tickers[1:]:
        if not frames[t].index.equals(ref_idx):
            raise ValueError(f"Date index mismatch on {t}")

    dates = ref_idx.astype(str).tolist()
    t_len = len(dates)
    min_req = LONG_VOL_WINDOW if use_blended_vol else SIGNAL_VOL_WINDOW
    if t_len <= min_req:
        raise ValueError(f"Insufficient history ({t_len} rows) for static RP warm-up ({min_req})")
    close_mat = np.column_stack([frames[t]["close"].to_numpy(dtype=float) for t in risky_tickers])
    if not np.isfinite(close_mat).all() or (close_mat <= 0.0).any():
        raise ValueError("Non-finite or non-positive close prices in risky_tickers")
    _, _, ann_size_vol = compute_sizing_vol_matrix(close_mat, use_blended_vol=use_blended_vol)

    if first_signal_date is not None:
        sig_indices = [i for i, d in enumerate(dates) if d >= first_signal_date]
        if not sig_indices:
            raise ValueError(f"first_signal_date '{first_signal_date}' out of range")
        first_sig_idx = sig_indices[0]
        if first_sig_idx < min_req:
            raise ValueError(f"first_signal_date idx {first_sig_idx} < warm-up {min_req}")
    else:
        first_sig_idx = min_req

    rp_mat = np.full((t_len, len(risky_tickers)), np.nan, dtype=float)
    for t in range(min_req, t_len):
        sv = ann_size_vol[t]
        if t >= first_sig_idx and (not np.isfinite(sv).all() or (sv <= ZERO_STD_EPS).any()):
            raise ValueError(f"Flatline sizing vol on {dates[t]}")
        if np.isfinite(sv).all() and (sv > ZERO_STD_EPS).all():
            raw = p_vec / sv
            rp_mat[t] = raw / float(np.sum(raw))

    return pd.DataFrame(rp_mat, index=pd.Index(dates, name="date"), columns=list(risky_tickers))


def _prepare_bench_arrays(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    rp_weights: pd.DataFrame,
    active_start: str,
    active_end: str,
    fill_delay: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int, pd.Index]:
    if not risky_tickers or cash_ticker in risky_tickers:
        raise ValueError("Invalid risky_tickers or cash_ticker collision")
    if list(rp_weights.columns) != list(risky_tickers):
        raise ValueError("rp_weights columns must match risky_tickers exactly")

    all_cols = [*list(risky_tickers), cash_ticker]
    ref_idx = frames[all_cols[0]].index
    for t in all_cols[1:]:
        if not frames[t].index.equals(ref_idx):
            raise ValueError(f"Date index mismatch on {t}")
    if not rp_weights.index.equals(ref_idx):
        raise ValueError("rp_weights index must match frames index")

    dates = ref_idx.astype(str).tolist()
    act_indices = [i for i, d in enumerate(dates) if active_start <= d <= active_end]
    if len(act_indices) < 2:
        raise ValueError(f"Insufficient active dates in [{active_start}..{active_end}]")
    start_idx, end_idx = act_indices[0], act_indices[-1]
    if start_idx < fill_delay:
        raise ValueError(f"active_start idx {start_idx} < fill_delay {fill_delay}")

    open_mat = np.column_stack([frames[t]["open"].to_numpy(dtype=float) for t in all_cols])
    close_mat = np.column_stack([frames[t]["close"].to_numpy(dtype=float) for t in all_cols])
    rp_mat = rp_weights[list(risky_tickers)].to_numpy(dtype=float)
    return open_mat, close_mat, rp_mat, start_idx, end_idx, pd.Index(dates[start_idx : end_idx + 1], name="date")


def _eval_alpha_arrays(
    open_mat: np.ndarray,
    close_mat: np.ndarray,
    rp_mat: np.ndarray,
    start_idx: int,
    end_idx: int,
    alpha: float,
    rebalance_cycle: int,
    cost_rate: float,
    fill_delay: int,
) -> tuple[np.ndarray, float, float, float, int]:
    t_len, n_risky = rp_mat.shape
    tw_mat = np.zeros((t_len, n_risky + 1), dtype=float)
    tw_mat[:, :n_risky] = alpha * rp_mat
    tw_mat[:, n_risky] = 1.0 - alpha
    eq, _, trn, pre_eq, _, legs = run_engine_arrays(
        open_mat,
        close_mat,
        tw_mat,
        start_idx,
        end_idx,
        mode="periodic_21d_exact",
        rebalance_cycle=rebalance_cycle,
        rebalance_offset=0,
        cost_rate=cost_rate,
        fill_delay=fill_delay,
    )
    return eq, _cagr_arr(eq), _max_dd_arr(eq), float(np.sum(trn / pre_eq)), int(np.sum(legs[1:]))


def run_static_rp_benchmark(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    rp_weights: pd.DataFrame,
    alpha: float,
    active_start: str,
    active_end: str,
    rebalance_cycle: int = 21,
    cost_rate: float = 0.0003,
    fill_delay: int = 1,
) -> dict[str, Any]:
    a = require_finite_float(alpha, "alpha", min_val=0.0, max_val=1.0)
    rc = require_int(rebalance_cycle, "rebalance_cycle", min_val=1)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.10)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    open_mat, close_mat, rp_mat, start_idx, end_idx, act_idx = _prepare_bench_arrays(
        frames, risky_tickers, cash_ticker, rp_weights, active_start, active_end, fd,
    )
    eq, cagr, max_dd, total_to, total_legs = _eval_alpha_arrays(
        open_mat, close_mat, rp_mat, start_idx, end_idx, a, rc, cr, fd,
    )
    return {
        "alpha": a,
        "equity": pd.Series(eq, index=act_idx, name="bench_equity"),
        "cagr": cagr,
        "max_dd": max_dd,
        "total_turnover": total_to,
        "total_ongoing_legs": total_legs,
    }


def solve_dd_matched_alpha(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    rp_weights: pd.DataFrame,
    target_dd: float,
    active_start: str,
    active_end: str,
    tol: float = 0.0001,
    max_iter: int = 45,
    rebalance_cycle: int = 21,
    cost_rate: float = 0.0003,
    fill_delay: int = 1,
) -> dict[str, Any]:
    tdd = require_finite_float(target_dd, "target_dd", min_val=0.0, max_val=1.0)
    tol_val = require_finite_float(tol, "tol", min_val=1e-9, max_val=0.05)
    m_it = require_int(max_iter, "max_iter", min_val=5, max_val=200)
    rc = require_int(rebalance_cycle, "rebalance_cycle", min_val=1)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.10)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    open_mat, close_mat, rp_mat, start_idx, end_idx, act_idx = _prepare_bench_arrays(
        frames, risky_tickers, cash_ticker, rp_weights, active_start, active_end, fd,
    )

    eq_lo, cagr_lo, dd_lo, _, _ = _eval_alpha_arrays(open_mat, close_mat, rp_mat, start_idx, end_idx, 0.0, rc, cr, fd)
    eq_hi, cagr_hi, dd_hi, _, _ = _eval_alpha_arrays(open_mat, close_mat, rp_mat, start_idx, end_idx, 1.0, rc, cr, fd)

    if abs(dd_lo - tdd) <= tol_val:
        return {
            "alpha_star": 0.0,
            "bracket_ok": True,
            "status": "BOUNDARY_LO",
            "bench_cagr": cagr_lo,
            "bench_max_dd": dd_lo,
            "bench_equity": pd.Series(eq_lo, index=act_idx, name="bench_equity"),
        }
    if abs(dd_hi - tdd) <= tol_val:
        return {
            "alpha_star": 1.0,
            "bracket_ok": True,
            "status": "BOUNDARY_HI",
            "bench_cagr": cagr_hi,
            "bench_max_dd": dd_hi,
            "bench_equity": pd.Series(eq_hi, index=act_idx, name="bench_equity"),
        }
    if not (min(dd_lo, dd_hi) <= tdd <= max(dd_lo, dd_hi)):
        return {
            "alpha_star": float("nan"),
            "bracket_ok": False,
            "status": "OUT_OF_BRACKET",
            "bench_cagr": float("nan"),
            "bench_max_dd": float("nan"),
            "bench_equity": None,
            "dd_lo": dd_lo,
            "dd_hi": dd_hi,
        }

    lo, hi = 0.0, 1.0
    increasing = dd_hi >= dd_lo
    best_mid, best_eq, best_cagr, best_dd = 0.5, eq_hi, cagr_hi, dd_hi
    for _ in range(m_it):
        mid = 0.5 * (lo + hi)
        eq_m, cagr_m, dd_m, _, _ = _eval_alpha_arrays(open_mat, close_mat, rp_mat, start_idx, end_idx, mid, rc, cr, fd)
        best_mid, best_eq, best_cagr, best_dd = mid, eq_m, cagr_m, dd_m
        if abs(dd_m - tdd) <= tol_val:
            return {
                "alpha_star": best_mid,
                "bracket_ok": True,
                "status": "CONVERGED",
                "bench_cagr": best_cagr,
                "bench_max_dd": best_dd,
                "bench_equity": pd.Series(best_eq, index=act_idx, name="bench_equity"),
            }
        if (dd_m < tdd) == increasing:
            lo = mid
        else:
            hi = mid

    return {
        "alpha_star": best_mid,
        "bracket_ok": False,
        "status": "MAX_ITER_REACHED",
        "bench_cagr": best_cagr,
        "bench_max_dd": best_dd,
        "bench_equity": pd.Series(best_eq, index=act_idx, name="bench_equity"),
    }
