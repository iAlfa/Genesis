"""Performance metrics, Deflated Sharpe Ratio (DSR), JKM, and CER diagnostics for Genesis v8."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v8.validation import ZERO_STD_EPS

EULER_GAMMA: float = 0.5772156649015329


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    # Acklam rational approximation for standard normal inverse CDF
    if not (0.0 < p < 1.0):
        raise ValueError(f"p must be in (0, 1), got {p}")
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    plow, phigh = 0.02425, 1.0 - 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)


def compute_core_metrics(
    equity: pd.Series,
    cash_close: pd.Series,
    total_turnover: float = 0.0,
    total_ongoing_legs: int = 0,
    initial_equity: float | None = 1.0,
) -> dict[str, float]:
    eq = equity.to_numpy(dtype=float)
    n = len(eq)
    if n < 2 or not np.isfinite(eq).all() or (eq <= 0.0).any():
        raise ValueError("Invalid equity series")
    if initial_equity is not None:
        if not math.isfinite(initial_equity) or initial_equity <= 0.0:
            raise ValueError(f"initial_equity must be positive finite, got {initial_equity}")
        cagr = float((eq[-1] / initial_equity) ** (252.0 / float(n)) - 1.0)
        peaks = np.maximum(initial_equity, np.maximum.accumulate(eq))
    else:
        cagr = float((eq[-1] / eq[0]) ** (252.0 / float(n - 1)) - 1.0)
        peaks = np.maximum.accumulate(eq)
    max_dd = float(np.max(1.0 - eq / peaks))

    r = (eq[1:] / eq[:-1]) - 1.0
    ann_vol = float(np.std(r, ddof=1) * math.sqrt(252.0)) if len(r) > 1 else 0.0

    cc = cash_close.loc[equity.index].to_numpy(dtype=float)
    r_cash = (cc[1:] / cc[:-1]) - 1.0
    ex = r - r_cash
    ex_std = float(np.std(ex, ddof=1)) if len(ex) > 1 else 0.0
    excess_sr = float((np.mean(ex) / ex_std) * math.sqrt(252.0)) if ex_std > ZERO_STD_EPS else 0.0
    calmar = float(cagr / max_dd) if max_dd > ZERO_STD_EPS else float("inf")
    ann_to = float(total_turnover * (252.0 / float(n)))
    legs_yr = float(total_ongoing_legs * (252.0 / float(n)))

    return {
        "cagr": cagr,
        "max_dd": max_dd,
        "ann_vol": ann_vol,
        "excess_sr": excess_sr,
        "calmar": calmar,
        "annualized_turnover": ann_to,
        "traded_legs_per_yr": legs_yr,
    }


def compute_dsr_tiers(
    daily_returns: np.ndarray,
    grid_ann_srs: list[float],
    m_trials: tuple[int, ...] = (10, 152),
    rho_hat: float | None = None,
) -> dict[str, Any]:
    r = np.asarray(daily_returns, dtype=float)
    n = len(r)
    if n < 10:
        raise ValueError("Insufficient observations for DSR")
    mu = float(np.mean(r))
    sd = float(np.std(r, ddof=1))
    sr_daily = mu / sd if sd > ZERO_STD_EPS else 0.0
    ann_sr = sr_daily * math.sqrt(252.0)

    z = (r - mu) / sd if sd > ZERO_STD_EPS else np.zeros_like(r)
    skew = float(np.mean(z**3))
    kurt = float(np.mean(z**4))

    denom = math.sqrt(max(ZERO_STD_EPS, (1.0 - skew * sr_daily + ((kurt - 1.0) / 4.0) * (sr_daily**2)) / float(n - 1)))
    psr_0 = _norm_cdf(sr_daily / denom)

    v_emp_ann = float(np.var(grid_ann_srs, ddof=1)) if len(grid_ann_srs) > 1 else 0.0
    floor_v_ann = 252.0 / float(n - 1)

    def _sr0_ann(v_ann: float, m: int) -> float:
        if m <= 1 or v_ann <= 0.0:
            return 0.0
        z1 = _norm_ppf(1.0 - 1.0 / float(m))
        z2 = _norm_ppf(1.0 - 1.0 / (float(m) * math.e))
        return math.sqrt(v_ann) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)

    tiers_spec = {
        "empirical_grid": v_emp_ann,
        "sampling_floor_1_over_Tm1": floor_v_ann,
        "prior_v_ann_0.10": 0.10,
        "prior_v_ann_0.25": 0.25,
        "prior_v_ann_0.50": 0.50,
    }
    tiers_out: dict[str, dict[str, float]] = {}
    for label, v_ann in tiers_spec.items():
        row: dict[str, float] = {"v_ann": round(v_ann, 6), "psr_0": round(psr_0, 6)}
        for m in m_trials:
            sr0_daily = _sr0_ann(v_ann, m) / math.sqrt(252.0)
            row[f"M={m}"] = round(_norm_cdf((sr_daily - sr0_daily) / denom), 6)
        tiers_out[label] = row

    return {
        "ann_sr": round(ann_sr, 6),
        "rho_hat": round(float(rho_hat), 6) if rho_hat is not None else None,
        "v_emp_ann": round(v_emp_ann, 6),
        "floor_v_ann": round(floor_v_ann, 6),
        "tiers": tiers_out,
    }


def compute_jkm_cer(
    strat_eq: pd.Series,
    bench_eq: pd.Series,
    cash_close: pd.Series,
) -> dict[str, Any]:
    idx = strat_eq.index.intersection(bench_eq.index).intersection(cash_close.index)
    rs = strat_eq.loc[idx].pct_change().dropna().to_numpy(dtype=float)
    rb = bench_eq.loc[idx].pct_change().dropna().to_numpy(dtype=float)
    rc = cash_close.loc[idx].pct_change().dropna().to_numpy(dtype=float)
    n = len(rs)
    if n < 5:
        raise ValueError("Insufficient overlap for JKM/CER")

    exs, exb = rs - rc, rb - rc
    ms, mb = float(np.mean(exs)), float(np.mean(exb))
    ss, sb = float(np.std(exs, ddof=1)), float(np.std(exb, ddof=1))
    rho = float(np.corrcoef(exs, exb)[0, 1]) if (ss > ZERO_STD_EPS and sb > ZERO_STD_EPS) else 0.0
    sr_s = (ms / ss) * math.sqrt(252.0) if ss > ZERO_STD_EPS else 0.0
    sr_b = (mb / sb) * math.sqrt(252.0) if sb > ZERO_STD_EPS else 0.0
    delta_sr = sr_s - sr_b

    # Jobson-Korkie-Memmel asymptotic variance of daily Sharpe difference
    sr_sd = ms / ss if ss > ZERO_STD_EPS else 0.0
    sr_bd = mb / sb if sb > ZERO_STD_EPS else 0.0
    theta = (1.0 / float(n)) * (2.0 * (1.0 - rho) + 0.5 * (sr_sd**2 + sr_bd**2 - 2.0 * sr_sd * sr_bd * (rho**2)))
    z_stat = (sr_sd - sr_bd) / math.sqrt(max(ZERO_STD_EPS, theta))
    p_val = 2.0 * (1.0 - _norm_cdf(abs(z_stat)))

    cer: dict[str, float] = {}
    for gamma in (2, 5, 10):
        cer_s = (float(np.mean(rs)) - 0.5 * gamma * float(np.var(rs, ddof=1))) * 252.0
        cer_b = (float(np.mean(rb)) - 0.5 * gamma * float(np.var(rb, ddof=1))) * 252.0
        cer[f"gamma_{gamma}"] = (cer_s - cer_b) * 100.0

    return {
        "jkm": {"delta_sr": delta_sr, "z_stat": z_stat, "p_value": p_val},
        "cer_pp": cer,
    }
