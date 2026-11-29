"""Informational Diagnostics V6-D1 through V6-D7 (SPEC_v6.0.md Section 4)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v6.metrics import (
    compute_annualized_turnover,
    compute_daily_returns,
    compute_sharpe,
)
from v6.validation import ZERO_STD_EPS, require_finite_float, require_int

EULER_MASCHERONI: float = 0.5772156649015329


def norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(float(z) / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    p_val = float(p)
    if p_val <= 0.0 or p_val >= 1.0:
        raise ValueError(f"Probability p must be strictly in (0, 1), got {p}")
    lo, hi = -38.0, 38.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if norm_cdf(mid) < p_val:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def compute_dsr(
    daily_returns: pd.Series | np.ndarray,
    m_trials: int,
    prior_v_ann: float,
) -> float:
    """Bailey & Lopez de Prado (2014) DSR in non-annualized daily units with raw Pearson gamma_4."""
    arr = np.asarray(daily_returns, dtype=float)
    t_len = len(arr)
    if t_len < 3:
        return 0.0
    m = require_int(m_trials, "m_trials", min_val=1)
    v_ann = require_finite_float(prior_v_ann, "prior_v_ann", min_val=0.0)

    mean_d = float(np.mean(arr))
    std_d = float(np.std(arr, ddof=1))
    if std_d <= ZERO_STD_EPS:
        return 0.0
    sr_daily = mean_d / std_d

    z_cent = (arr - mean_d) / std_d
    gamma_3 = float(np.mean(z_cent ** 3))
    gamma_4 = float(np.mean(z_cent ** 4))

    v_daily = v_ann / 252.0
    if m <= 1 or v_daily <= 0.0:
        sr0_daily = 0.0
    else:
        z1 = norm_ppf(1.0 - 1.0 / float(m))
        z2 = norm_ppf(1.0 - 1.0 / (float(m) * math.e))
        sr0_daily = math.sqrt(v_daily) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)

    denom_inner = 1.0 - gamma_3 * sr_daily + ((gamma_4 - 1.0) / 4.0) * (sr_daily ** 2)
    denom = math.sqrt(max(denom_inner, 1e-12))
    z_stat = ((sr_daily - sr0_daily) * math.sqrt(float(t_len - 1))) / denom
    return float(norm_cdf(z_stat))


def compute_dsr_table(
    daily_returns: pd.Series | np.ndarray,
    grid_return_matrix: np.ndarray,
    m_values: tuple[int, ...] = (10, 132),
) -> dict[str, Any]:
    arr = np.asarray(daily_returns, dtype=float)
    t_len = len(arr)
    floor_v_ann = 252.0 / float(max(t_len - 1, 2))

    srs_daily = []
    for col in range(grid_return_matrix.shape[1]):
        r_col = grid_return_matrix[:, col]
        sd_c = float(np.std(r_col, ddof=1))
        srs_daily.append(0.0 if sd_c <= ZERO_STD_EPS else float(np.mean(r_col)) / sd_c)
    srs_ann = np.array(srs_daily, dtype=float) * math.sqrt(252.0)
    v_emp_ann = float(np.var(srs_ann, ddof=1)) if len(srs_ann) > 1 else 0.0

    corr_mat = np.corrcoef(grid_return_matrix, rowvar=False)
    m_grid = grid_return_matrix.shape[1]
    if m_grid > 1:
        off_sum = float(np.sum(corr_mat) - m_grid)
        rho_hat = off_sum / float(m_grid * (m_grid - 1))
        n_hat = rho_hat + (1.0 - rho_hat) * float(m_grid)
    else:
        rho_hat = 1.0
        n_hat = 1.0

    tiers = {
        "empirical_grid": v_emp_ann,
        "sampling_floor_1_over_Tm1": max(v_emp_ann, floor_v_ann),
        "prior_v_ann_0.10": 0.10,
        "prior_v_ann_0.25": 0.25,
        "prior_v_ann_0.50": 0.50,
    }
    rows: dict[str, dict[str, float]] = {}
    psr0 = compute_dsr(arr, m_trials=1, prior_v_ann=0.0)
    for tier_name, v_ann in tiers.items():
        tier_row = {"v_ann": round(v_ann, 6), "psr_0": round(psr0, 6)}
        for m in m_values:
            tier_row[f"M={m}"] = round(compute_dsr(arr, m_trials=m, prior_v_ann=v_ann), 6)
        rows[tier_name] = tier_row

    return {
        "ann_sr": round(compute_sharpe(arr), 6),
        "rho_hat": round(rho_hat, 6),
        "n_hat": round(n_hat, 4),
        "n_hat_le_2_fallback_psr0": bool(n_hat <= 2.0),
        "v_emp_ann": round(v_emp_ann, 6),
        "floor_v_ann": round(floor_v_ann, 6),
        "tiers": rows,
    }


def compute_jkm_delta_sr(
    returns_a: pd.Series | np.ndarray,
    returns_b: pd.Series | np.ndarray,
) -> dict[str, float]:
    a = np.asarray(returns_a, dtype=float)
    b = np.asarray(returns_b, dtype=float)
    if len(a) != len(b) or len(a) < 3:
        raise ValueError("Return arrays must match in length >= 3")
    t_len = float(len(a))
    sd_a = float(np.std(a, ddof=1))
    sd_b = float(np.std(b, ddof=1))
    if sd_a <= ZERO_STD_EPS or sd_b <= ZERO_STD_EPS:
        return {"delta_sr": 0.0, "z_stat": 0.0, "p_value": 1.0}
    sr_a = float(np.mean(a)) / sd_a
    sr_b = float(np.mean(b)) / sd_b
    rho = max(-0.999999, min(0.999999, float(np.corrcoef(a, b)[0, 1])))
    theta = (1.0 / t_len) * (
        2.0 * (1.0 - rho) + 0.5 * (sr_a ** 2 + sr_b ** 2 - 2.0 * sr_a * sr_b * (rho ** 2))
    )
    if theta <= ZERO_STD_EPS:
        return {"delta_sr": float((sr_a - sr_b) * math.sqrt(252.0)), "z_stat": 0.0, "p_value": 1.0}
    z = (sr_a - sr_b) / math.sqrt(theta)
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    return {"delta_sr": float((sr_a - sr_b) * math.sqrt(252.0)), "z_stat": float(z), "p_value": float(p)}


def compute_demiguel_delta_cer_pp(
    returns_a: pd.Series | np.ndarray,
    returns_b: pd.Series | np.ndarray,
    gammas: tuple[float, ...] = (2.0, 5.0, 10.0),
) -> dict[str, float]:
    a = np.asarray(returns_a, dtype=float)
    b = np.asarray(returns_b, dtype=float)
    mu_a, var_a = float(np.mean(a)) * 252.0, float(np.var(a, ddof=1)) * 252.0
    mu_b, var_b = float(np.mean(b)) * 252.0, float(np.var(b, ddof=1)) * 252.0
    return {
        f"gamma_{int(g)}": float(((mu_a - 0.5 * g * var_a) - (mu_b - 0.5 * g * var_b)) * 100.0)
        for g in gammas
    }


def compute_subperiod_and_loco_stats(
    strat_ledger: pd.DataFrame,
    bench_ledger: pd.DataFrame,
    strat_ex: pd.Series,
    bench_ex: pd.Series,
) -> dict[str, Any]:
    dates = list(strat_ledger.index.astype(str))
    r_s = compute_daily_returns(strat_ledger)
    r_b = compute_daily_returns(bench_ledger)

    def _slice_stats(mask: np.ndarray) -> dict[str, Any]:
        n = int(np.sum(mask))
        if n < 5:
            return {"days": n}
        rs_sub = r_s.iloc[mask].to_numpy(dtype=float)
        rb_sub = r_b.iloc[mask].to_numpy(dtype=float)
        exs_sub = strat_ex.iloc[mask].to_numpy(dtype=float)
        exb_sub = bench_ex.iloc[mask].to_numpy(dtype=float)
        nav_s = np.cumprod(1.0 + rs_sub)
        nav_b = np.cumprod(1.0 + rb_sub)
        pk_s = np.maximum(1.0, np.maximum.accumulate(nav_s))
        pk_b = np.maximum(1.0, np.maximum.accumulate(nav_b))
        cagr_s = float(nav_s[-1] ** (252.0 / n) - 1.0)
        cagr_b = float(nav_b[-1] ** (252.0 / n) - 1.0)
        return {
            "days": n,
            "strat_cagr": cagr_s,
            "bench_cagr": cagr_b,
            "gap_pp": (cagr_b - cagr_s) * 100.0,
            "strat_max_dd": float(np.max((pk_s - nav_s) / pk_s)),
            "bench_max_dd": float(np.max((pk_b - nav_b) / pk_b)),
            "strat_excess_sr": compute_sharpe(exs_sub),
            "bench_excess_sr": compute_sharpe(exb_sub),
        }

    regimes = {
        "gfc_2007_2009": ("2007-09-04", "2009-12-31"),
        "zirp_2011_2017": ("2011-09-01", "2017-10-31"),
        "decade_2010_2019": ("2010-01-04", "2019-12-31"),
        "covid_2020": ("2020-01-02", "2020-12-31"),
        "rate_shock_2022_2026": ("2022-01-03", "2026-11-27"),
    }
    subperiods = {name: _slice_stats(np.array([(sd <= d <= ed) for d in dates], dtype=bool)) for name, (sd, ed) in regimes.items()}

    loco_windows = {
        "ex_gfc_2007_2009": ("2007-09-04", "2009-06-30"),
        "ex_covid_2020": ("2020-02-19", "2020-06-30"),
        "ex_rate_shock_2022": ("2022-01-03", "2022-12-30"),
    }
    loco: dict[str, Any] = {}
    for name, (sd, ed) in loco_windows.items():
        mask = np.array([not (sd <= d <= ed) for d in dates], dtype=bool)
        stats = _slice_stats(mask)
        if stats["days"] >= 10:
            jkm = compute_jkm_delta_sr(strat_ex.iloc[mask], bench_ex.iloc[mask])
            stats["jkm_delta_sr"] = jkm["delta_sr"]
            stats["jkm_p_value"] = jkm["p_value"]
        loco[name] = stats

    return {"subperiods": subperiods, "loco": loco}


def compute_track_f_cost_table(
    ledger: pd.DataFrame,
    risky_tickers: tuple[str, ...] = ("SPY", "IEF", "GLD"),
    cash_ticker: str = "BIL",
    account_sizes: tuple[int, ...] = (200, 10000, 25000, 60000),
    y_eq: float = 0.013,
    y_bond: float = 0.040,
    y_cash: float = 0.040,
) -> list[dict[str, float | int]]:
    """Empirical Track F drag simulation directly from v6's historical trade ledger (V6-D7)."""
    n_days = len(ledger)
    years = float(n_days) / 252.0
    two_way_to = compute_annualized_turnover(ledger)

    w_means = {}
    for t in tuple(risky_tickers) + (cash_ticker,):
        col = f"open_post_w_{t}"
        w_means[t] = float(ledger[col if col in ledger.columns else f"close_w_{t}"].astype(float).mean())

    w_eq = w_means.get(risky_tickers[0], 0.0)
    w_bd = w_means.get(risky_tickers[1], 0.0) if len(risky_tickers) > 1 else 0.0
    w_ca = w_means.get(cash_ticker, 0.0)

    tax_us_qii0 = w_eq * y_eq * 0.25
    tax_us_no_qii = (w_eq * y_eq + w_bd * y_bond + w_ca * y_cash) * 0.25
    tax_ucits = w_eq * y_eq * 0.15

    spread_us = 0.0002 * two_way_to
    spread_ucits = 0.0004 * two_way_to

    tn_arr = ledger["traded_notional"].astype(float).to_numpy(dtype=float)
    ope_arr = ledger["open_pre_equity"].astype(float).to_numpy(dtype=float)
    tr_arr = ledger["traded"].astype(bool).to_numpy(dtype=bool)
    non0_events = [
        float(tn_arr[i] / ope_arr[i])
        for i in range(1, n_days)
        if tr_arr[i] and tn_arr[i] > 1e-12 and ope_arr[i] > 0.0
    ]

    rows: list[dict[str, float | int]] = []
    for nav in account_sizes:
        ucits_comm_total = 0.0
        ibkr_us_comm_total = 0.0
        for two_way_frac in non0_events:
            one_way_tv = nav * 0.5 * two_way_frac
            # On center-rebalance events, all 4 sleeves (3 risky + cash) typically trade (~4 legs)
            # Conservative 4-leg model for center-rebalance vs 2-leg lower bound when small
            legs = 4.0 if two_way_frac >= 0.10 else 2.0
            per_leg_tv = one_way_tv / max(1.0, legs / 2.0)
            ucits_comm_total += legs * (max(1.70, 0.0005 * per_leg_tv) + 0.20)
            ibkr_us_comm_total += legs * min(0.01 * per_leg_tv, max(0.35, 0.0035 * (per_leg_tv / 100.0)))

        ucits_comm_pct = ((ucits_comm_total / years) / nav) * 100.0
        ibkr_us_comm_pct = ((ibkr_us_comm_total / years) / nav) * 100.0
        alpaca_q0_pct = (spread_us + tax_us_qii0) * 100.0
        alpaca_noq_pct = (spread_us + tax_us_no_qii) * 100.0
        ibkr_ucits_tot_pct = ucits_comm_pct + (spread_ucits + tax_ucits) * 100.0

        rows.append(
            {
                "nav_usd": int(nav),
                "non0_rebalance_events_per_yr": round(len(non0_events) / years, 2),
                "alpaca_us_total_drag_qii0_pct": round(alpaca_q0_pct, 3),
                "alpaca_us_total_drag_no_qii_pct": round(alpaca_noq_pct, 3),
                "ibkr_us_total_drag_qii0_pct": round(ibkr_us_comm_pct + alpaca_q0_pct, 3),
                "ibkr_lse_ucits_comm_pct": round(ucits_comm_pct, 3),
                "ibkr_lse_ucits_total_drag_pct": round(ibkr_ucits_tot_pct, 3),
            }
        )
    return rows
