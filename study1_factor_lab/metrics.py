"""Empirical factor metrics, portfolio ensembles, cost sensitivity, and crash diagnostics."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR: float = 252.0


def _validate_aligned_series(a: pd.Series, b: pd.Series, name_a: str, name_b: str) -> None:
    if len(a) == 0:
        raise ValueError(f"{name_a} must be non-empty")
    if list(a.index) != list(b.index):
        raise ValueError(f"{name_a} and {name_b} must have identical date indices")
    if not np.isfinite(a.to_numpy(dtype=float)).all():
        raise ValueError(f"{name_a} contains non-finite values")
    if not np.isfinite(b.to_numpy(dtype=float)).all():
        raise ValueError(f"{name_b} contains non-finite values")


def compute_series_metrics(returns: pd.Series, rf: pd.Series) -> dict[str, float | int]:
    """Compute CAGR, annualized volatility, Max DD, duration, Excess Sharpe, Sortino, Calmar."""
    _validate_aligned_series(returns, rf, "returns", "rf")
    arr = returns.to_numpy(dtype=float)
    rf_arr = rf.to_numpy(dtype=float)
    n = len(arr)

    nav = np.cumprod(1.0 + arr)
    cagr = float(nav[-1] ** (TRADING_DAYS_PER_YEAR / float(n)) - 1.0)
    ann_vol = float(np.std(arr, ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR)) if n >= 2 else 0.0

    peaks = np.maximum(1.0, np.maximum.accumulate(nav))
    dd_series = (peaks - nav) / peaks
    max_dd = float(np.max(dd_series))

    max_dur = 0
    cur_dur = 0
    for eq_val, pk_val in zip(nav, peaks):
        if eq_val < pk_val:
            cur_dur += 1
            if cur_dur > max_dur:
                max_dur = cur_dur
        else:
            cur_dur = 0

    excess = arr - rf_arr
    ex_mean = float(np.mean(excess))
    ex_std = float(np.std(excess, ddof=1)) if n >= 2 else 0.0
    excess_sharpe = (
        float((ex_mean / ex_std) * math.sqrt(TRADING_DAYS_PER_YEAR)) if ex_std > 1e-12 else 0.0
    )

    downside = float(np.sqrt(np.mean(np.minimum(excess, 0.0) ** 2)))
    sortino = (
        float((ex_mean / downside) * math.sqrt(TRADING_DAYS_PER_YEAR))
        if downside > 1e-12
        else 0.0
    )
    calmar = float(cagr / max_dd) if max_dd > 1e-12 else 0.0

    return {
        "days": int(n),
        "cagr": cagr,
        "ann_vol": ann_vol,
        "max_dd": max_dd,
        "max_dd_duration": int(max_dur),
        "ann_excess_mean": float(ex_mean * TRADING_DAYS_PER_YEAR),
        "excess_sharpe": excess_sharpe,
        "sortino": sortino,
        "calmar": calmar,
    }


def build_monthly_rebalanced_portfolio(
    returns_df: pd.DataFrame,
    weights: dict[str, float],
) -> pd.Series:
    """Simulate a portfolio with intra-month weight drift and month-start rebalancing."""
    if returns_df.empty:
        raise ValueError("returns_df must be non-empty")
    cols = list(weights.keys())
    for c in cols:
        if c not in returns_df.columns:
            raise KeyError(f"Column {c!r} not in returns_df")
    w_init = np.array([weights[c] for c in cols], dtype=float)
    if not math.isclose(float(w_init.sum()), 1.0, abs_tol=1e-6):
        raise ValueError(f"Portfolio weights must sum to 1.0, got {w_init.sum()}")

    dates = [str(d) for d in returns_df.index]
    mat = returns_df[cols].to_numpy(dtype=float)
    port = np.empty(len(dates), dtype=float)

    w = w_init.copy()
    for i, d in enumerate(dates):
        if i > 0 and d[:7] != dates[i - 1][:7]:
            w = w_init.copy()
        r_i = mat[i]
        r_p = float(np.dot(w, r_i))
        port[i] = r_p
        w = (w * (1.0 + r_i)) / (1.0 + r_p)

    return pd.Series(port, index=returns_df.index, name="portfolio")


def apply_annual_cost_haircut(returns: pd.Series, annual_cost_rate: float) -> pd.Series:
    """Apply an annualized multiplicative cost/borrow drag across 252 trading days/yr."""
    if annual_cost_rate < 0.0 or annual_cost_rate >= 1.0:
        raise ValueError(f"annual_cost_rate must be in [0, 1), got {annual_cost_rate}")
    if annual_cost_rate == 0.0:
        return returns.copy()
    daily_factor = (1.0 - annual_cost_rate) ** (1.0 / TRADING_DAYS_PER_YEAR)
    net = (1.0 + returns.astype(float)) * daily_factor - 1.0
    net.name = returns.name
    return net


def compute_crash_metrics(
    returns: pd.Series,
    mkt_rf: pd.Series,
    stress_threshold: float = -0.01,
) -> dict[str, float | int | None]:
    """Measure full-sample market correlation, beta, and conditional crash correlation."""
    _validate_aligned_series(returns, mkt_rf, "returns", "mkt_rf")
    r = returns.to_numpy(dtype=float)
    m = mkt_rf.to_numpy(dtype=float)

    corr_full = float(np.corrcoef(r, m)[0, 1]) if np.std(r) > 1e-12 and np.std(m) > 1e-12 else 0.0
    m_var = float(np.var(m, ddof=1))
    beta_full = float(np.cov(r, m, ddof=1)[0, 1] / m_var) if m_var > 1e-16 else 0.0

    stress_mask = m < stress_threshold
    stress_days = int(np.sum(stress_mask))
    if stress_days >= 3 and np.std(r[stress_mask]) > 1e-12 and np.std(m[stress_mask]) > 1e-12:
        crash_corr: float | None = float(np.corrcoef(r[stress_mask], m[stress_mask])[0, 1])
    else:
        crash_corr = None

    stress_cum = float(np.prod(1.0 + r[stress_mask]) - 1.0) if stress_days > 0 else 0.0
    stress_mean = float(np.mean(r[stress_mask])) if stress_days > 0 else 0.0

    q05 = float(np.quantile(m, 0.05))
    worst5_mask = m <= q05
    worst5_mean = float(np.mean(r[worst5_mask])) if np.any(worst5_mask) else 0.0

    return {
        "corr_to_mkt": corr_full,
        "beta_to_mkt": beta_full,
        "stress_days": stress_days,
        "crash_corr_mkt": crash_corr,
        "stress_mean_daily": stress_mean,
        "stress_cum_return": stress_cum,
        "worst_5pct_mkt_mean_daily": worst5_mean,
    }


def find_top_drawdowns(returns: pd.Series, top_n: int = 5) -> list[dict[str, Any]]:
    """Extract top-N non-overlapping peak-to-recovery drawdown episodes sorted by depth."""
    if returns.empty:
        return []
    dates = [str(d) for d in returns.index]
    arr = returns.to_numpy(dtype=float)
    nav = np.cumprod(1.0 + arr)

    episodes: list[dict[str, Any]] = []
    peak_val = 1.0
    peak_date = dates[0]
    in_dd = False
    trough_val = 1.0
    trough_date = dates[0]
    dd_start_idx = 0

    for i, (d, v) in enumerate(zip(dates, nav)):
        if v >= peak_val:
            if in_dd:
                depth = (peak_val - trough_val) / peak_val
                episodes.append(
                    {
                        "peak_date": peak_date,
                        "trough_date": trough_date,
                        "recovery_date": d,
                        "depth": float(depth),
                        "duration_days": int(i - dd_start_idx),
                    }
                )
                in_dd = False
            peak_val = float(v)
            peak_date = d
            trough_val = float(v)
            trough_date = d
        else:
            if not in_dd:
                in_dd = True
                dd_start_idx = i
                trough_val = float(v)
                trough_date = d
            elif v < trough_val:
                trough_val = float(v)
                trough_date = d

    if in_dd:
        depth = (peak_val - trough_val) / peak_val
        episodes.append(
            {
                "peak_date": peak_date,
                "trough_date": trough_date,
                "recovery_date": None,
                "depth": float(depth),
                "duration_days": int(len(dates) - dd_start_idx),
            }
        )

    episodes.sort(key=lambda ep: ep["depth"], reverse=True)
    return episodes[:top_n]


def build_vol_target_baseline(
    mkt_total: pd.Series,
    rf: pd.Series,
    target_vol: float = 0.08,
    window: int = 40,
) -> tuple[pd.Series, pd.Series]:
    """Causal v3-style zero-mean RMS volatility-targeted Market + RF baseline (no lookahead)."""
    _validate_aligned_series(mkt_total, rf, "mkt_total", "rf")
    arr = mkt_total.to_numpy(dtype=float)
    rf_arr = rf.to_numpy(dtype=float)
    n = len(arr)

    weights = np.zeros(n, dtype=float)
    port = np.empty(n, dtype=float)
    for t in range(n):
        if t < window:
            w_t = 0.0
        else:
            trail = arr[t - window : t]
            rms_vol = float(np.sqrt(np.mean(trail**2)) * math.sqrt(TRADING_DAYS_PER_YEAR))
            w_t = min(1.0, target_vol / rms_vol) if rms_vol > 1e-12 else 1.0
        weights[t] = w_t
        port[t] = w_t * arr[t] + (1.0 - w_t) * rf_arr[t]

    return (
        pd.Series(port, index=mkt_total.index, name=f"vt_{int(target_vol*100)}pct"),
        pd.Series(weights, index=mkt_total.index, name="vt_weight"),
    )


def build_sma_timing_baseline(
    mkt_total: pd.Series,
    rf: pd.Series,
    sma_window: int = 200,
) -> tuple[pd.Series, pd.Series]:
    """Causal 200-day SMA trend-following Market + RF baseline (strictly using t-1 close)."""
    _validate_aligned_series(mkt_total, rf, "mkt_total", "rf")
    arr = mkt_total.to_numpy(dtype=float)
    rf_arr = rf.to_numpy(dtype=float)
    nav = np.cumprod(1.0 + arr)
    n = len(arr)

    weights = np.ones(n, dtype=float)
    port = np.empty(n, dtype=float)
    for t in range(n):
        if t < sma_window:
            w_t = 1.0
        else:
            sma_prev = float(np.mean(nav[t - sma_window : t]))
            w_t = 1.0 if nav[t - 1] >= sma_prev else 0.0
        weights[t] = w_t
        port[t] = w_t * arr[t] + (1.0 - w_t) * rf_arr[t]

    return (
        pd.Series(port, index=mkt_total.index, name=f"sma_{sma_window}"),
        pd.Series(weights, index=mkt_total.index, name="sma_weight"),
    )
