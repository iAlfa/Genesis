"""Genesis v3 mandatory informational diagnostics V3-D1 through V3-D5 (SPEC Section 5).

All diagnostics are strictly informational and cannot rescue a FAIL from v3/scorer.py:
- V3-D1: Corrected Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio (DSR on excess
  returns over SHY) & Deflated Information Ratio (DIR on active returns over matched
  benchmark), Appendix C implied independent trials N_hat, 1/(T-1) variance floor,
  and external prior sensitivity V_ann in {0.10, 0.25, 0.50}.
- V3-D2: Jobson-Korkie (1981) / Memmel (2003) two-sided Delta-SR test and DeMiguel et al.
  (2009) Delta-CER at gamma in {2, 5, 10} (Cederburg et al. 2020).
- V3-D3: Method A rebased sub-periods + leave-one-crisis-out (ex-GFC, ex-COVID).
- V3-D5: Monthly-rebalance ablation, 10 bps crash-spread stress, raw-SHY bound,
  and SPY RMS-vs-std v2 bridge.
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from v3.metrics import (
    cagr_gap_pp,
    compute_annualized_vol_from_returns,
    compute_cagr,
    compute_daily_returns,
    compute_excess_returns_over_shy,
    compute_ledger_metrics,
    compute_max_drawdown,
    compute_sharpe_from_returns,
    compute_shy_daily_returns_for_dates,
)
from v3.portfolio_engine import run_portfolio_engine
from v3.validation import normalize_price_df, require_finite_float, require_int
from v3.vol_signal import compute_vol_target_weights

EULER_MASCHERONI_GAMMA: float = 0.5772156649015329
DEFAULT_TRIAL_COUNTS: tuple[int, ...] = (9, 27, 77, 95)
DEFAULT_PRIOR_V_ANN: tuple[float, ...] = (0.10, 0.25, 0.50)
DEFAULT_RISK_AVERSIONS: tuple[float, ...] = (2.0, 5.0, 10.0)
DEFAULT_SUBPERIOD_SLICES: tuple[tuple[str, str], ...] = (
    ("2002-08-01", "2009-12-31"),
    ("2010-01-01", "2019-12-31"),
    ("2020-01-01", "2026-11-05"),
)
DEFAULT_CRISIS_WINDOWS: dict[str, tuple[str, str]] = {
    "ex_gfc_2008_2009": ("2008-01-01", "2009-06-30"),
    "ex_covid_2020": ("2020-02-01", "2020-05-31"),
}


def _assert_matching_ledger_dates(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    bh_ledger: pd.DataFrame,
) -> None:
    d_strat = list(strategy_ledger.index.astype(str))
    d_bench = list(benchmark_ledger.index.astype(str))
    d_bh = list(bh_ledger.index.astype(str))
    if d_strat != d_bench:
        raise ValueError("strategy_ledger and benchmark_ledger must have identical date indices")
    if d_strat != d_bh:
        raise ValueError("strategy_ledger and bh_ledger must have identical date indices")


def compute_return_moments_and_daily_sr(
    returns: pd.Series | np.ndarray,
) -> dict[str, float | int]:
    """Compute non-annualized daily SR (ddof=1) and population central moments (ddof=0)."""
    r = np.asarray(returns, dtype=float)
    if r.ndim != 1 or len(r) < 2:
        raise ValueError("returns must be a 1D array with at least 2 observations")
    if not np.isfinite(r).all():
        raise ValueError("returns must contain only finite values")

    t_obs = int(len(r))
    mean_r = float(np.mean(r))
    std_r = float(np.std(r, ddof=1))
    if std_r <= 0.0:
        raise ValueError("returns sample standard deviation must be > 0")
    sr_daily = float(mean_r / std_r)

    d = r - mean_r
    m2 = float(np.mean(d ** 2))
    if m2 <= 0.0:
        raise ValueError("returns second central moment must be > 0")
    m3 = float(np.mean(d ** 3))
    m4 = float(np.mean(d ** 4))

    return {
        "T": t_obs,
        "sr_daily": sr_daily,
        "sr_ann": float(sr_daily * math.sqrt(252.0)),
        "gamma_3": float(m3 / (m2 ** 1.5)),
        "gamma_4": float(m4 / (m2 ** 2)),
    }


def compute_probabilistic_sharpe_ratio(
    sr_hat: float,
    sr_0: float,
    t_obs: int,
    gamma_3: float,
    gamma_4: float,
) -> dict[str, float]:
    """Compute Bailey & Lopez de Prado (2014) Eq. (2) PSR(sr_0) on non-annualized daily SR."""
    sr_h = require_finite_float(sr_hat, "sr_hat")
    sr_b = require_finite_float(sr_0, "sr_0")
    t_n = require_int(t_obs, "t_obs", min_val=2)
    g3 = require_finite_float(gamma_3, "gamma_3")
    g4 = require_finite_float(gamma_4, "gamma_4", min_val=1.0)

    denom_sq = 1.0 - g3 * sr_h + ((g4 - 1.0) / 4.0) * (sr_h ** 2)
    if denom_sq <= 0.0:
        raise ValueError(f"PSR denominator variance term must be > 0, got {denom_sq}")

    z_stat = ((sr_h - sr_b) * math.sqrt(float(t_n - 1))) / math.sqrt(denom_sq)
    psr = float(NormalDist().cdf(z_stat))
    return {"sr_0": sr_b, "z_stat": float(z_stat), "psr": psr}


def compute_deflated_sharpe_ratio(
    sr_hat: float,
    v_sr: float,
    t_obs: int,
    gamma_3: float,
    gamma_4: float,
    n_eff: float,
) -> dict[str, float | bool]:
    """Compute Bailey & Lopez de Prado (2014) DSR accepting continuous effective trials n_eff.

    Strictly requires `v_sr > 0.0`. When `n_eff <= 2.0`, falls back to single-trial
    PSR(0) with `small_n_fallback=True` because Eq. (A-3) requires N >> 1.
    """
    sr_h = require_finite_float(sr_hat, "sr_hat")
    v_s = require_finite_float(v_sr, "v_sr", min_val=0.0, min_exclusive=True)
    t_n = require_int(t_obs, "t_obs", min_val=2)
    g3 = require_finite_float(gamma_3, "gamma_3")
    g4 = require_finite_float(gamma_4, "gamma_4", min_val=1.0)
    n_f = require_finite_float(n_eff, "n_eff", min_val=1.0)

    nd = NormalDist()
    if n_f <= 2.0:
        psr_res = compute_probabilistic_sharpe_ratio(sr_h, 0.0, t_n, g3, g4)
        return {
            "n_eff": n_f,
            "sr_0_daily": 0.0,
            "sr_0_ann": 0.0,
            "z_stat": psr_res["z_stat"],
            "dsr": psr_res["psr"],
            "small_n_fallback": True,
            "small_n_bias_warning": True,
        }

    p1 = 1.0 - 1.0 / n_f
    p2 = 1.0 - 1.0 / (n_f * math.e)
    sr_0 = math.sqrt(v_s) * (
        (1.0 - EULER_MASCHERONI_GAMMA) * nd.inv_cdf(p1)
        + EULER_MASCHERONI_GAMMA * nd.inv_cdf(p2)
    )
    psr_res = compute_probabilistic_sharpe_ratio(sr_h, sr_0, t_n, g3, g4)
    return {
        "n_eff": n_f,
        "sr_0_daily": float(sr_0),
        "sr_0_ann": float(sr_0 * math.sqrt(252.0)),
        "z_stat": psr_res["z_stat"],
        "dsr": psr_res["psr"],
        "small_n_fallback": False,
        "small_n_bias_warning": bool(n_f < 50.0),
    }


def compute_implied_independent_trials(
    return_series_list: list[pd.Series | np.ndarray],
) -> dict[str, float | int | bool]:
    """Compute Bailey & Lopez de Prado (2014) Appendix C Eqs. (C-2)-(C-3) implied N_hat."""
    m = len(return_series_list)
    if m < 2:
        raise ValueError(f"Need at least 2 return series to compute correlation, got {m}")

    arrays = [np.asarray(s, dtype=float) for s in return_series_list]
    t_len = len(arrays[0])
    if t_len < 2:
        raise ValueError("Return series must have at least 2 observations")
    for idx, arr in enumerate(arrays):
        if arr.ndim != 1 or len(arr) != t_len:
            raise ValueError(f"Return series {idx} length {len(arr)} != {t_len}")
        if not np.isfinite(arr).all():
            raise ValueError(f"Return series {idx} contains non-finite values")
        if float(np.std(arr, ddof=1)) <= 0.0:
            raise ValueError(f"Return series {idx} has zero variance")

    mat = np.column_stack(arrays)
    corr = np.corrcoef(mat, rowvar=False)
    rho_hat = float((np.sum(corr) - float(m)) / float(m * (m - 1)))
    rho_hat = float(min(1.0, max(-1.0 / float(m - 1), rho_hat)))
    n_hat = float(rho_hat + (1.0 - rho_hat) * float(m))
    well_conditioned = bool(t_len >= 0.5 * m * (m - 1))

    return {
        "M": int(m),
        "T": int(t_len),
        "rho_hat": rho_hat,
        "n_hat": max(1.0, n_hat),
        "well_conditioned": well_conditioned,
    }


def compute_diagnostic_d1_series_suite(
    target_returns: pd.Series | np.ndarray,
    grid_return_series: list[pd.Series | np.ndarray],
    trial_counts: tuple[int, ...] = DEFAULT_TRIAL_COUNTS,
    prior_v_ann: tuple[float, ...] = DEFAULT_PRIOR_V_ANN,
) -> dict[str, Any]:
    """Evaluate three-tier DSR/DIR suite (empirical, 1/(T-1) floor, and external priors)."""
    moments = compute_return_moments_and_daily_sr(target_returns)
    t_obs = int(moments["T"])
    sr_daily = float(moments["sr_daily"])
    g3 = float(moments["gamma_3"])
    g4 = float(moments["gamma_4"])

    grid_srs = [float(compute_return_moments_and_daily_sr(s)["sr_daily"]) for s in grid_return_series]
    v_emp_daily = float(np.var(np.asarray(grid_srs, dtype=float), ddof=1))
    v_floor_daily = 1.0 / float(t_obs - 1)
    v_floored_daily = max(v_emp_daily, v_floor_daily)
    emp_below_floor = bool(v_emp_daily < v_floor_daily)

    indep = compute_implied_independent_trials(grid_return_series)
    n_hat = float(indep["n_hat"])

    n_grid: list[tuple[str, float]] = [("N_hat_implied", n_hat)] + [
        (f"M_{int(m)}", float(m)) for m in trial_counts
    ]

    tiers: dict[str, dict[str, Any]] = {}
    variance_specs: list[tuple[str, float]] = [
        ("empirical_grid", v_emp_daily),
        ("sampling_floor_1_over_Tm1", v_floored_daily),
    ] + [(f"prior_v_ann_{v_ann:.2f}", float(v_ann) / 252.0) for v_ann in prior_v_ann]

    for tier_name, v_daily in variance_specs:
        if v_daily <= 0.0:
            tiers[tier_name] = {
                "v_daily": v_daily,
                "v_ann": 0.0,
                "skipped_zero_variance": True,
                "by_trials": {},
            }
            continue
        by_trials = {
            label: compute_deflated_sharpe_ratio(
                sr_hat=sr_daily,
                v_sr=v_daily,
                t_obs=t_obs,
                gamma_3=g3,
                gamma_4=g4,
                n_eff=n_val,
            )
            for label, n_val in n_grid
        }
        tiers[tier_name] = {
            "v_daily": float(v_daily),
            "v_ann": float(v_daily * 252.0),
            "skipped_zero_variance": False,
            "by_trials": by_trials,
        }

    return {
        "moments": moments,
        "implied_trials": indep,
        "v_emp_daily": v_emp_daily,
        "v_emp_ann": float(v_emp_daily * 252.0),
        "v_floor_daily": v_floor_daily,
        "v_floor_ann": float(v_floor_daily * 252.0),
        "empirical_variance_collapsed_below_floor": emp_below_floor,
        "psr_vs_zero": compute_probabilistic_sharpe_ratio(sr_daily, 0.0, t_obs, g3, g4),
        "tiers": tiers,
    }


def compute_jobson_korkie_memmel_test(
    excess_returns_a: pd.Series | np.ndarray,
    excess_returns_b: pd.Series | np.ndarray,
) -> dict[str, float | int]:
    """Jobson-Korkie (1981) / Memmel (2003) two-sided Delta-SR test on daily excess returns."""
    ra = np.asarray(excess_returns_a, dtype=float)
    rb = np.asarray(excess_returns_b, dtype=float)
    if ra.ndim != 1 or rb.ndim != 1 or len(ra) != len(rb) or len(ra) < 2:
        raise ValueError("Input excess return arrays must be 1D with equal length >= 2")
    if not np.isfinite(ra).all() or not np.isfinite(rb).all():
        raise ValueError("Input excess return arrays must contain only finite values")

    t_obs = int(len(ra))
    std_a = float(np.std(ra, ddof=1))
    std_b = float(np.std(rb, ddof=1))
    if std_a <= 0.0 or std_b <= 0.0:
        raise ValueError("Both excess return series must have strictly positive std")

    sr_a = float(np.mean(ra) / std_a)
    sr_b = float(np.mean(rb) / std_b)
    rho = float(np.corrcoef(ra, rb)[0, 1])
    rho = float(min(1.0, max(-1.0, rho)))

    delta_sr_daily = sr_a - sr_b
    delta_sr_ann = delta_sr_daily * math.sqrt(252.0)

    theta = (1.0 / float(t_obs)) * (
        2.0 * (1.0 - rho) + 0.5 * (sr_a ** 2 + sr_b ** 2 - 2.0 * sr_a * sr_b * (rho ** 2))
    )

    if theta <= 1e-18:
        if abs(delta_sr_daily) <= 1e-15:
            return {
                "T": t_obs,
                "sr_a_ann": float(sr_a * math.sqrt(252.0)),
                "sr_b_ann": float(sr_b * math.sqrt(252.0)),
                "delta_sr_ann": 0.0,
                "rho": rho,
                "z_stat": 0.0,
                "p_value": 1.0,
            }
        raise ValueError(f"Non-positive Memmel asymptotic variance theta={theta}")

    z_stat = float(delta_sr_daily / math.sqrt(theta))
    p_value = float(2.0 * (1.0 - NormalDist().cdf(abs(z_stat))))

    return {
        "T": t_obs,
        "sr_a_ann": float(sr_a * math.sqrt(252.0)),
        "sr_b_ann": float(sr_b * math.sqrt(252.0)),
        "delta_sr_ann": float(delta_sr_ann),
        "rho": rho,
        "z_stat": z_stat,
        "p_value": p_value,
    }


def compute_cer_comparison(
    excess_returns_a: pd.Series | np.ndarray,
    excess_returns_b: pd.Series | np.ndarray,
    gammas: tuple[float, ...] = DEFAULT_RISK_AVERSIONS,
) -> dict[str, dict[str, float]]:
    """Compute DeMiguel et al. (2009) annualized CER = mu_ex_ann - (gamma/2)*var_ex_ann."""
    ra = np.asarray(excess_returns_a, dtype=float)
    rb = np.asarray(excess_returns_b, dtype=float)
    if ra.ndim != 1 or rb.ndim != 1 or len(ra) != len(rb) or len(ra) < 2:
        raise ValueError("Input excess return arrays must be 1D with equal length >= 2")
    if not np.isfinite(ra).all() or not np.isfinite(rb).all():
        raise ValueError("Input excess return arrays must contain only finite values")

    mu_a_ann = float(np.mean(ra) * 252.0)
    mu_b_ann = float(np.mean(rb) * 252.0)
    var_a_ann = float(np.var(ra, ddof=1) * 252.0)
    var_b_ann = float(np.var(rb, ddof=1) * 252.0)

    out: dict[str, dict[str, float]] = {}
    for g in gammas:
        gf = require_finite_float(g, "gamma", min_val=0.0, min_exclusive=True)
        cer_a = mu_a_ann - 0.5 * gf * var_a_ann
        cer_b = mu_b_ann - 0.5 * gf * var_b_ann
        out[f"gamma_{int(gf) if gf.is_integer() else gf}"] = {
            "gamma": gf,
            "cer_a_ann": float(cer_a),
            "cer_b_ann": float(cer_b),
            "delta_cer_ann": float(cer_a - cer_b),
            "delta_cer_pp": float((cer_a - cer_b) * 100.0),
        }
    return out


def compute_diagnostic_d2_direct_tests(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    bh_ledger: pd.DataFrame,
    shy_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic V3-D2: Direct JKM Delta-SR and Delta-CER vs. 100% B&H and matched benchmark."""
    _assert_matching_ledger_dates(strategy_ledger, benchmark_ledger, bh_ledger)
    ex_strat = compute_excess_returns_over_shy(strategy_ledger, shy_df, initial_equity=initial_equity)
    ex_bench = compute_excess_returns_over_shy(benchmark_ledger, shy_df, initial_equity=initial_equity)
    ex_bh = compute_excess_returns_over_shy(bh_ledger, shy_df, initial_equity=initial_equity)

    return {
        "vs_buy_and_hold": {
            "jkm_delta_sr": compute_jobson_korkie_memmel_test(ex_strat, ex_bh),
            "cer": compute_cer_comparison(ex_strat, ex_bh),
        },
        "vs_matched_benchmark": {
            "jkm_delta_sr": compute_jobson_korkie_memmel_test(ex_strat, ex_bench),
            "cer": compute_cer_comparison(ex_strat, ex_bench),
        },
    }


def _rebased_slice_metrics(
    full_ledger: pd.DataFrame,
    shy_df: pd.DataFrame,
    slice_start: str,
    slice_end: str,
    initial_equity: float = 1.0,
) -> dict[str, float | int | str]:
    dates = full_ledger.index.astype(str)
    mask = (dates >= slice_start) & (dates <= slice_end)
    if not mask.any():
        raise ValueError(f"No ledger rows found in slice [{slice_start}, {slice_end}]")
    sub = full_ledger.loc[mask]
    first_pos = int(np.flatnonzero(mask)[0])
    v0_slice = float(initial_equity) if first_pos == 0 else float(full_ledger["close_equity"].iloc[first_pos - 1])

    ex_rets = compute_excess_returns_over_shy(sub, shy_df, initial_equity=v0_slice)
    raw_rets = compute_daily_returns(sub, initial_equity=v0_slice)
    return {
        "first_date": str(sub.index[0]),
        "last_date": str(sub.index[-1]),
        "trading_days": int(len(sub)),
        "cagr": compute_cagr(sub, initial_equity=v0_slice),
        "annualized_vol": compute_annualized_vol_from_returns(raw_rets),
        "excess_sharpe": compute_sharpe_from_returns(ex_rets),
        "max_dd": compute_max_drawdown(sub, initial_peak=v0_slice),
    }


def compute_diagnostic_d3_subperiods_and_loco(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    bh_ledger: pd.DataFrame,
    shy_df: pd.DataFrame,
    initial_equity: float = 1.0,
    slices: tuple[tuple[str, str], ...] = DEFAULT_SUBPERIOD_SLICES,
    crisis_windows: dict[str, tuple[str, str]] = DEFAULT_CRISIS_WINDOWS,
) -> dict[str, Any]:
    """Diagnostic V3-D3: Method A rebased sub-periods + leave-one-crisis-out sensitivity."""
    _assert_matching_ledger_dates(strategy_ledger, benchmark_ledger, bh_ledger)
    subperiod_rows: list[dict[str, Any]] = []
    for s_start, s_end in slices:
        sm = _rebased_slice_metrics(strategy_ledger, shy_df, s_start, s_end, initial_equity=initial_equity)
        bm = _rebased_slice_metrics(benchmark_ledger, shy_df, s_start, s_end, initial_equity=initial_equity)
        subperiod_rows.append(
            {
                "slice_start": s_start,
                "slice_end": s_end,
                "first_date": sm["first_date"],
                "last_date": sm["last_date"],
                "trading_days": sm["trading_days"],
                "strategy_cagr": sm["cagr"],
                "strategy_vol": sm["annualized_vol"],
                "strategy_excess_sharpe": sm["excess_sharpe"],
                "strategy_max_dd": sm["max_dd"],
                "benchmark_cagr": bm["cagr"],
                "benchmark_vol": bm["annualized_vol"],
                "benchmark_excess_sharpe": bm["excess_sharpe"],
                "benchmark_max_dd": bm["max_dd"],
                "cagr_gap_pp": cagr_gap_pp(float(bm["cagr"]), float(sm["cagr"])),
            }
        )

    dates = strategy_ledger.index.astype(str)
    r_strat_raw = compute_daily_returns(strategy_ledger, initial_equity=initial_equity)
    r_bench_raw = compute_daily_returns(benchmark_ledger, initial_equity=initial_equity)
    r_bh_raw = compute_daily_returns(bh_ledger, initial_equity=initial_equity)
    r_shy = compute_shy_daily_returns_for_dates(shy_df, dates)

    loco_results: dict[str, Any] = {}
    for label, (c_start, c_end) in crisis_windows.items():
        keep_mask = ~((dates >= c_start) & (dates <= c_end))
        kept = int(np.sum(keep_mask))
        removed = int(len(dates) - kept)
        if kept < 2:
            raise ValueError(f"LOCO window '{label}' [{c_start}, {c_end}] leaves fewer than 2 rows")

        rs = r_strat_raw.loc[keep_mask].to_numpy(dtype=float)
        rb = r_bench_raw.loc[keep_mask].to_numpy(dtype=float)
        rbh = r_bh_raw.loc[keep_mask].to_numpy(dtype=float)
        rsh = r_shy.loc[keep_mask].to_numpy(dtype=float)

        ex_s = rs - rsh
        ex_b = rb - rsh
        ex_bh = rbh - rsh

        cagr_s = float(np.prod(1.0 + rs) ** (252.0 / float(kept)) - 1.0)
        cagr_b = float(np.prod(1.0 + rb) ** (252.0 / float(kept)) - 1.0)
        loco_results[label] = {
            "excluded_window": [c_start, c_end],
            "days_removed": removed,
            "days_kept": kept,
            "strategy_cagr": cagr_s,
            "benchmark_cagr": cagr_b,
            "cagr_gap_pp": cagr_gap_pp(cagr_b, cagr_s),
            "strategy_excess_sharpe": compute_sharpe_from_returns(ex_s),
            "benchmark_excess_sharpe": compute_sharpe_from_returns(ex_b),
            "bh_excess_sharpe": compute_sharpe_from_returns(ex_bh),
            "vs_matched_benchmark_jkm": compute_jobson_korkie_memmel_test(ex_s, ex_b),
            "vs_matched_benchmark_cer": compute_cer_comparison(ex_s, ex_b),
            "vs_bh_jkm": compute_jobson_korkie_memmel_test(ex_s, ex_bh),
            "vs_bh_cer": compute_cer_comparison(ex_s, ex_bh),
        }

    return {"subperiods": subperiod_rows, "leave_one_crisis_out": loco_results}


def compute_diagnostic_d5_ablations(
    ticker: str,
    eq_adj: pd.DataFrame,
    shy_adj: pd.DataFrame,
    shy_raw: pd.DataFrame | None,
    center_weights_rms: pd.Series,
    center_base_cagr: float,
    fixed_bench_cagr: float,
    start_date: str = "2002-08",
    target_vol: float = 0.08,
    window: int = 40,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic V3-D5: Monthly-rebalance, 10 bps crash-spread, raw-SHY bound, and SPY v2 bridge."""
    monthly_ledger = run_portfolio_engine(
        eq_adj,
        shy_adj,
        center_weights_rms,
        start_date=start_date,
        rebalance_buffer=0.0,
        cost_rate=0.0003,
        initial_equity=initial_equity,
        fill_delay=1,
        rebalance_mode="monthly",
    )
    monthly_metrics = compute_ledger_metrics(
        monthly_ledger, shy_adj, initial_equity=initial_equity, initial_peak=initial_equity, target_vol=target_vol
    )
    monthly_metrics["cagr_gap_pp"] = cagr_gap_pp(fixed_bench_cagr, float(monthly_metrics["cagr"]))

    stress10_ledger = run_portfolio_engine(
        eq_adj,
        shy_adj,
        center_weights_rms,
        start_date=start_date,
        rebalance_buffer=0.05,
        cost_rate=0.0010,
        initial_equity=initial_equity,
        fill_delay=1,
        rebalance_mode="daily_buffer",
    )
    stress10_metrics = compute_ledger_metrics(
        stress10_ledger, shy_adj, initial_equity=initial_equity, initial_peak=initial_equity, target_vol=target_vol
    )
    stress10_metrics["cagr_gap_pp"] = cagr_gap_pp(fixed_bench_cagr, float(stress10_metrics["cagr"]))

    raw_shy_bound: dict[str, Any] | None = None
    if shy_raw is not None:
        raw_ledger = run_portfolio_engine(
            eq_adj,
            shy_raw,
            center_weights_rms,
            start_date=start_date,
            rebalance_buffer=0.05,
            cost_rate=0.0003,
            initial_equity=initial_equity,
            fill_delay=1,
            rebalance_mode="daily_buffer",
        )
        raw_cagr = compute_cagr(raw_ledger, initial_equity=initial_equity)
        raw_dd = compute_max_drawdown(raw_ledger, initial_peak=initial_equity)
        raw_shy_bound = {
            "adj_cagr": float(center_base_cagr),
            "raw_shy_cagr": float(raw_cagr),
            "adj_minus_raw_pp": float((center_base_cagr - raw_cagr) * 100.0),
            "raw_shy_max_dd": float(raw_dd),
        }

    v2_bridge: dict[str, Any] | None = None
    if str(ticker).upper() == "SPY":
        eq_close = normalize_price_df(eq_adj, "eq_adj", required_cols=("close",))["close"]
        std_weights = compute_vol_target_weights(
            eq_close, target_vol=target_vol, window=window, demean=True
        )["target_eq_weight"]
        std_ledger = run_portfolio_engine(
            eq_adj,
            shy_adj,
            std_weights,
            start_date=start_date,
            rebalance_buffer=0.05,
            cost_rate=0.0003,
            initial_equity=initial_equity,
            fill_delay=1,
            rebalance_mode="daily_buffer",
        )
        std_metrics = compute_ledger_metrics(
            std_ledger, shy_adj, initial_equity=initial_equity, initial_peak=initial_equity, target_vol=target_vol
        )
        v2_bridge = {
            "demeaned_std_cagr": float(std_metrics["cagr"]),
            "demeaned_std_max_dd": float(std_metrics["max_dd"]),
            "demeaned_std_excess_sharpe": float(std_metrics["excess_sharpe_ratio"]),
            "demeaned_std_raw_sharpe": float(std_metrics["raw_sharpe_ratio"]),
            "rms_minus_std_cagr_pp": float((center_base_cagr - float(std_metrics["cagr"])) * 100.0),
        }

    return {
        "monthly_rebalance_ablation": monthly_metrics,
        "crash_spread_10bps": stress10_metrics,
        "raw_shy_bound": raw_shy_bound,
        "spy_v2_demeaned_std_bridge": v2_bridge,
    }
