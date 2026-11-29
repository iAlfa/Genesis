"""Genesis v4 mandatory informational diagnostics V4-D1 through V4-D7 (SPEC Section 5).

Strictly informational — cannot rescue a FAIL from v4/scorer.py:
- V4-D1: Bailey & Lopez de Prado (2014) DSR (excess over BIL) & DIR (active over matched
  unmasked InvVol+BIL benchmark), Appendix C implied N_hat, 1/(T-1) floor, priors V_ann in {0.10, 0.25, 0.50}.
- V4-D2: Jobson-Korkie (1981) / Memmel (2003) Delta-SR & DeMiguel (2009) Delta-CER (gamma in {2, 5, 10}).
- V4-D3: Method-A rebased sub-periods & leave-one-crisis-out (ex_gfc_2008_2009, ex_covid_2020, ex_inflation_2022).
- V4-D5: 4-offset rebalance-timing-luck (days 1/6/11/16), 20 bps crash spread, pre-Lehman SHY, raw-BIL bound.
- V4-D6: Huang, Li, Wang & Zhou (2020) strictly causal expanding-mean-sign ablation.
- V4-D7: Full-sample & in-crisis correlations + monthly-rebalanced 50% v3 SPY + 50% v4 Primary portfolio.
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from v4.metrics import (
    cagr_gap_pp,
    compute_annualized_vol_from_returns,
    compute_cagr,
    compute_calmar_ratio,
    compute_cash_daily_returns_for_dates,
    compute_daily_returns,
    compute_excess_returns_over_cash,
    compute_ledger_summary,
    compute_max_drawdown,
    compute_sharpe_from_returns,
)
from v4.portfolio_engine import run_multi_asset_engine
from v4.trend_signal import compute_expanding_mean_trend_weights, compute_multi_asset_trend_weights
from v4.validation import ZERO_STD_EPS, require_finite_float, require_int

EULER_MASCHERONI_GAMMA: float = 0.5772156649015329
DEFAULT_TRIAL_COUNTS: tuple[int, ...] = (9, 18, 113)
DEFAULT_PRIOR_V_ANN: tuple[float, ...] = (0.10, 0.25, 0.50)
DEFAULT_RISK_AVERSIONS: tuple[float, ...] = (2.0, 5.0, 10.0)
DEFAULT_OFFSETS: tuple[int, ...] = (0, 5, 10, 15)
DEFAULT_SUBPERIOD_SLICES: tuple[tuple[str, str], ...] = (
    ("2008-06-02", "2012-12-31"),
    ("2013-01-01", "2019-12-31"),
    ("2020-01-01", "2026-11-05"),
)
DEFAULT_CRISIS_WINDOWS: dict[str, tuple[str, str]] = {
    "gfc_2008_2009": ("2008-06-02", "2009-06-30"),
    "covid_2020": ("2020-02-01", "2020-05-31"),
    "inflation_2022": ("2022-01-01", "2022-12-31"),
}


def compute_return_moments_and_daily_sr(returns: pd.Series | np.ndarray) -> dict[str, float | int]:
    """Compute non-annualized daily SR (ddof=1) and population central moments (ddof=0)."""
    r = np.asarray(returns, dtype=float)
    if r.ndim != 1 or len(r) < 2:
        raise ValueError("returns must be a 1D array with at least 2 observations")
    if not np.isfinite(r).all():
        raise ValueError("returns must contain only finite values")

    t_obs = int(len(r))
    mean_r = float(np.mean(r))
    std_r = float(np.std(r, ddof=1))
    if std_r <= ZERO_STD_EPS:
        raise ValueError(f"returns sample standard deviation must be > {ZERO_STD_EPS}")
    sr_daily = float(mean_r / std_r)

    d = r - mean_r
    m2 = float(np.mean(d ** 2))
    if m2 <= ZERO_STD_EPS ** 2:
        raise ValueError(f"returns second central moment must be > {ZERO_STD_EPS ** 2}")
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
    """Bailey & Lopez de Prado (2014) Eq. (2) PSR(sr_0) on non-annualized daily SR."""
    sr_h = require_finite_float(sr_hat, "sr_hat")
    sr_b = require_finite_float(sr_0, "sr_0")
    t_n = require_int(t_obs, "t_obs", min_val=2)
    g3 = require_finite_float(gamma_3, "gamma_3")
    g4 = require_finite_float(gamma_4, "gamma_4", min_val=1.0)

    denom_sq = 1.0 - g3 * sr_h + ((g4 - 1.0) / 4.0) * (sr_h ** 2)
    if denom_sq <= 0.0:
        raise ValueError(f"PSR denominator variance term must be > 0, got {denom_sq}")
    z_stat = ((sr_h - sr_b) * math.sqrt(float(t_n - 1))) / math.sqrt(denom_sq)
    return {"sr_0": sr_b, "z_stat": float(z_stat), "psr": float(NormalDist().cdf(z_stat))}


def compute_deflated_sharpe_ratio(
    sr_hat: float,
    v_sr: float,
    t_obs: int,
    gamma_3: float,
    gamma_4: float,
    n_eff: float,
) -> dict[str, float | bool]:
    """Bailey & Lopez de Prado (2014) DSR accepting continuous effective trials n_eff."""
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
    """Bailey & Lopez de Prado (2014) Appendix C Eqs. (C-2)-(C-3) implied N_hat."""
    m = len(return_series_list)
    if m < 2:
        raise ValueError(f"Need at least 2 return series, got {m}")
    arrays = [np.asarray(s, dtype=float) for s in return_series_list]
    t_len = len(arrays[0])
    if t_len < 2:
        raise ValueError("Return series must have at least 2 observations")
    for idx, arr in enumerate(arrays):
        if arr.ndim != 1 or len(arr) != t_len:
            raise ValueError(f"Return series {idx} length {len(arr)} != {t_len}")
        if not np.isfinite(arr).all():
            raise ValueError(f"Return series {idx} contains non-finite values")
        if float(np.std(arr, ddof=1)) <= ZERO_STD_EPS:
            raise ValueError(f"Return series {idx} has degenerate zero variance")

    corr = np.corrcoef(np.column_stack(arrays), rowvar=False)
    rho_hat = float((np.sum(corr) - float(m)) / float(m * (m - 1)))
    rho_hat = float(min(1.0, max(-1.0 / float(m - 1), rho_hat)))
    n_hat = float(rho_hat + (1.0 - rho_hat) * float(m))
    return {
        "M": int(m),
        "T": int(t_len),
        "rho_hat": rho_hat,
        "n_hat": max(1.0, n_hat),
        "well_conditioned": bool(t_len >= 0.5 * m * (m - 1)),
    }


def compute_diagnostic_d1_series_suite(
    target_returns: pd.Series | np.ndarray,
    grid_return_series: list[pd.Series | np.ndarray],
    trial_counts: tuple[int, ...] = DEFAULT_TRIAL_COUNTS,
    prior_v_ann: tuple[float, ...] = DEFAULT_PRIOR_V_ANN,
) -> dict[str, Any]:
    """Evaluate three-tier DSR/DIR suite (empirical, 1/(T-1) floor, external priors)."""
    moments = compute_return_moments_and_daily_sr(target_returns)
    t_obs = int(moments["T"])
    sr_daily = float(moments["sr_daily"])
    g3 = float(moments["gamma_3"])
    g4 = float(moments["gamma_4"])

    grid_srs = [float(compute_return_moments_and_daily_sr(s)["sr_daily"]) for s in grid_return_series]
    v_emp_daily = float(np.var(np.asarray(grid_srs, dtype=float), ddof=1))
    v_floor_daily = 1.0 / float(t_obs - 1)
    v_floored_daily = max(v_emp_daily, v_floor_daily)
    indep = compute_implied_independent_trials(grid_return_series)
    n_hat = float(indep["n_hat"])

    n_grid: list[tuple[str, float]] = [("N_hat_implied", n_hat)] + [
        (f"M_{int(m)}", float(m)) for m in trial_counts
    ]
    variance_specs: list[tuple[str, float]] = [
        ("empirical_grid", v_emp_daily),
        ("sampling_floor_1_over_Tm1", v_floored_daily),
    ] + [(f"prior_v_ann_{v_ann:.2f}", float(v_ann) / 252.0) for v_ann in prior_v_ann]

    tiers: dict[str, dict[str, Any]] = {}
    for tier_name, v_daily in variance_specs:
        if v_daily <= 0.0:
            tiers[tier_name] = {
                "v_daily": v_daily,
                "v_ann": 0.0,
                "skipped_zero_variance": True,
                "by_trials": {},
            }
            continue
        tiers[tier_name] = {
            "v_daily": float(v_daily),
            "v_ann": float(v_daily * 252.0),
            "skipped_zero_variance": False,
            "by_trials": {
                label: compute_deflated_sharpe_ratio(sr_daily, v_daily, t_obs, g3, g4, n_val)
                for label, n_val in n_grid
            },
        }

    return {
        "moments": moments,
        "implied_trials": indep,
        "v_emp_daily": v_emp_daily,
        "v_emp_ann": float(v_emp_daily * 252.0),
        "v_floor_daily": v_floor_daily,
        "v_floor_ann": float(v_floor_daily * 252.0),
        "empirical_variance_collapsed_below_floor": bool(v_emp_daily < v_floor_daily),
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
    if std_a <= ZERO_STD_EPS or std_b <= ZERO_STD_EPS:
        raise ValueError(f"Both excess return series must have std > {ZERO_STD_EPS}")

    sr_a = float(np.mean(ra) / std_a)
    sr_b = float(np.mean(rb) / std_b)
    rho = float(min(1.0, max(-1.0, float(np.corrcoef(ra, rb)[0, 1]))))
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
    """DeMiguel et al. (2009) annualized CER = mu_ex_ann - (gamma/2)*var_ex_ann."""
    ra = np.asarray(excess_returns_a, dtype=float)
    rb = np.asarray(excess_returns_b, dtype=float)
    if ra.ndim != 1 or rb.ndim != 1 or len(ra) != len(rb) or len(ra) < 2:
        raise ValueError("Input excess return arrays must be 1D with equal length >= 2")
    if not np.isfinite(ra).all() or not np.isfinite(rb).all():
        raise ValueError("Input excess return arrays must contain only finite values")

    mu_a = float(np.mean(ra) * 252.0)
    mu_b = float(np.mean(rb) * 252.0)
    var_a = float(np.var(ra, ddof=1) * 252.0)
    var_b = float(np.var(rb, ddof=1) * 252.0)

    out: dict[str, dict[str, float]] = {}
    for g in gammas:
        gf = require_finite_float(g, "gamma", min_val=0.0, min_exclusive=True)
        cer_a = mu_a - 0.5 * gf * var_a
        cer_b = mu_b - 0.5 * gf * var_b
        key = f"gamma_{int(gf) if gf.is_integer() else gf}"
        out[key] = {
            "gamma": gf,
            "cer_a_ann": float(cer_a),
            "cer_b_ann": float(cer_b),
            "delta_cer_ann": float(cer_a - cer_b),
            "delta_cer_pp": float((cer_a - cer_b) * 100.0),
        }
    return out


def compute_diagnostic_d2_direct_tests(
    strategy_ledger: pd.DataFrame,
    invvol_bench_ledger: pd.DataFrame,
    static_eqw_bench_ledger: pd.DataFrame,
    bh_eqw_ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic V4-D2: Direct JKM Delta-SR and Delta-CER vs all 3 benchmarks."""
    ex_s = compute_excess_returns_over_cash(strategy_ledger, cash_df, initial_equity=initial_equity)
    ex_inv = compute_excess_returns_over_cash(invvol_bench_ledger, cash_df, initial_equity=initial_equity)
    ex_eqw_m = compute_excess_returns_over_cash(static_eqw_bench_ledger, cash_df, initial_equity=initial_equity)
    ex_bh = compute_excess_returns_over_cash(bh_eqw_ledger, cash_df, initial_equity=initial_equity)

    def _pair(other: pd.Series) -> dict[str, Any]:
        return {
            "jkm_delta_sr": compute_jobson_korkie_memmel_test(ex_s, other),
            "cer": compute_cer_comparison(ex_s, other),
        }

    return {
        "vs_binding_matched_invvol": _pair(ex_inv),
        "vs_matched_static_1_over_3": _pair(ex_eqw_m),
        "vs_100pct_static_1_over_3": _pair(ex_bh),
    }


def _rebased_slice_metrics(
    full_ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    start_date: str,
    end_date: str,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    dates = full_ledger.index.astype(str)
    mask = (dates >= start_date) & (dates <= end_date)
    if not mask.any():
        raise ValueError(f"Empty sub-period slice [{start_date}, {end_date}]")
    positions = np.flatnonzero(mask)
    first_pos = int(positions[0])
    prev_eq = initial_equity if first_pos == 0 else float(full_ledger["close_equity"].iloc[first_pos - 1])
    sub = full_ledger.iloc[positions].copy()
    sub["close_equity"] = sub["close_equity"].astype(float) / prev_eq
    ex_rets = compute_excess_returns_over_cash(sub, cash_df, initial_equity=1.0)
    return {
        "trading_days": int(len(sub)),
        "first_date": str(sub.index[0]),
        "last_date": str(sub.index[-1]),
        "cagr": compute_cagr(sub, initial_equity=1.0),
        "max_dd": compute_max_drawdown(sub, initial_peak=1.0),
        "excess_sharpe": compute_sharpe_from_returns(ex_rets),
    }


def compute_subperiod_table(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    slices: tuple[tuple[str, str], ...] = DEFAULT_SUBPERIOD_SLICES,
    initial_equity: float = 1.0,
) -> list[dict[str, Any]]:
    """Diagnostic V4-D3: Method-A rebased sub-period metrics for strategy vs matched benchmark."""
    rows: list[dict[str, Any]] = []
    for s_start, s_end in slices:
        sm = _rebased_slice_metrics(strategy_ledger, cash_df, s_start, s_end, initial_equity=initial_equity)
        bm = _rebased_slice_metrics(benchmark_ledger, cash_df, s_start, s_end, initial_equity=initial_equity)
        rows.append(
            {
                "window": f"{s_start}..{s_end}",
                "trading_days": sm["trading_days"],
                "strategy_cagr": sm["cagr"],
                "benchmark_cagr": bm["cagr"],
                "cagr_gap_pp": cagr_gap_pp(bm["cagr"], sm["cagr"]),
                "strategy_max_dd": sm["max_dd"],
                "benchmark_max_dd": bm["max_dd"],
                "strategy_excess_sharpe": sm["excess_sharpe"],
                "benchmark_excess_sharpe": bm["excess_sharpe"],
            }
        )
    return rows


def compute_leave_one_crisis_out(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    crisis_windows: dict[str, tuple[str, str]] = DEFAULT_CRISIS_WINDOWS,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic V4-D3: Recompute metrics after excising each crisis window (keyed as ex_<regime>)."""
    ex_s = compute_excess_returns_over_cash(strategy_ledger, cash_df, initial_equity=initial_equity)
    ex_b = compute_excess_returns_over_cash(benchmark_ledger, cash_df, initial_equity=initial_equity)
    raw_s = compute_daily_returns(strategy_ledger, initial_equity=initial_equity)
    raw_b = compute_daily_returns(benchmark_ledger, initial_equity=initial_equity)
    dates = ex_s.index.astype(str)

    out: dict[str, Any] = {}
    for label, (c_start, c_end) in crisis_windows.items():
        out_key = label if label.startswith("ex_") else f"ex_{label}"
        keep = ~((dates >= c_start) & (dates <= c_end))
        n_rem = int(keep.sum())
        if n_rem < 2:
            raise ValueError(f"Crisis excision '{label}' left < 2 observations")
        rs = raw_s.loc[keep].to_numpy(dtype=float)
        rb = raw_b.loc[keep].to_numpy(dtype=float)
        es = ex_s.loc[keep].to_numpy(dtype=float)
        eb = ex_b.loc[keep].to_numpy(dtype=float)
        cagr_s = float((np.prod(1.0 + rs) ** (252.0 / n_rem)) - 1.0)
        cagr_b = float((np.prod(1.0 + rb) ** (252.0 / n_rem)) - 1.0)
        out[out_key] = {
            "excised_window": f"{c_start}..{c_end}",
            "excised_days": int(len(dates) - n_rem),
            "remaining_days": n_rem,
            "strategy_cagr": cagr_s,
            "benchmark_cagr": cagr_b,
            "cagr_gap_pp": cagr_gap_pp(cagr_b, cagr_s),
            "strategy_excess_sharpe": compute_sharpe_from_returns(es),
            "benchmark_excess_sharpe": compute_sharpe_from_returns(eb),
            "jkm_delta_sr": compute_jobson_korkie_memmel_test(es, eb),
            "cer": compute_cer_comparison(es, eb),
        }
    return out


def compute_four_offset_diagnostic(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    start_date: str = "2008-06-02",
    lookback: int = 189,
    vol_window: int = 40,
    cost_rate: float = 0.0005,
    offsets: tuple[int, ...] = DEFAULT_OFFSETS,
) -> dict[str, Any]:
    """Diagnostic V4-D5(1): Rebalance-timing-luck dispersion across trading days 1, 6, 11, 16."""
    sig = compute_multi_asset_trend_weights(
        price_frames=price_frames,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        lookback=lookback,
        vol_window=vol_window,
    )
    by_offset: dict[str, dict[str, float]] = {}
    cagrs: list[float] = []
    dds: list[float] = []
    srs: list[float] = []

    for off in offsets:
        led = run_multi_asset_engine(
            price_frames=price_frames,
            target_weights=sig["target_weights"],
            risky_tickers=risky_tickers,
            cash_ticker=cash_ticker,
            start_date=start_date,
            cost_rate=cost_rate,
            fill_delay=1,
            rebalance_offset=off,
        )
        ex = compute_excess_returns_over_cash(led, price_frames[cash_ticker], initial_equity=1.0)
        cagr = compute_cagr(led)
        dd = compute_max_drawdown(led)
        sr = compute_sharpe_from_returns(ex)
        by_offset[f"offset_{off}"] = {
            "trading_day_of_month": off + 1,
            "cagr": cagr,
            "max_dd": dd,
            "excess_sharpe": sr,
        }
        cagrs.append(cagr)
        dds.append(dd)
        srs.append(sr)

    return {
        "by_offset": by_offset,
        "cagr_spread_pp": float((max(cagrs) - min(cagrs)) * 100.0),
        "max_dd_spread_pp": float((max(dds) - min(dds)) * 100.0),
        "excess_sharpe_spread": float(max(srs) - min(srs)),
    }


def compute_huang_expanding_mean_ablation(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    start_date: str = "2008-06-02",
    min_periods: int = 189,
    vol_window: int = 40,
    cost_rate: float = 0.0005,
) -> dict[str, Any]:
    """Diagnostic V4-D6: Huang, Li, Wang & Zhou (2020) strictly causal expanding-mean-sign ablation."""
    sig = compute_expanding_mean_trend_weights(
        price_frames=price_frames,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        min_periods=min_periods,
        vol_window=vol_window,
    )
    led = run_multi_asset_engine(
        price_frames=price_frames,
        target_weights=sig["target_weights"],
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=cost_rate,
        fill_delay=1,
        rebalance_offset=0,
    )
    summary = compute_ledger_summary(led, price_frames[cash_ticker], risky_tickers, cash_ticker)
    return {"ledger": led, "summary": summary}


def compute_combined_portfolio_analytics(
    v4_ledger: pd.DataFrame,
    v3_daily_returns: pd.Series,
    spy_daily_returns: pd.Series,
    cash_df: pd.DataFrame,
    crisis_windows: dict[str, tuple[str, str]] = DEFAULT_CRISIS_WINDOWS,
    v4_weight: float = 0.50,
    rebalance_cost_rate: float = 0.0005,
) -> dict[str, Any]:
    """Diagnostic V4-D7: Correlations & monthly-rebalanced 50% v3 SPY + 50% v4 Primary portfolio."""
    w4 = require_finite_float(v4_weight, "v4_weight", min_val=0.0, max_val=1.0)
    w3 = 1.0 - w4
    c_rate = require_finite_float(rebalance_cost_rate, "rebalance_cost_rate", min_val=0.0, max_val=0.1)

    r_v4 = compute_daily_returns(v4_ledger, initial_equity=1.0)
    dates = list(r_v4.index.astype(str))
    r_v3 = v3_daily_returns.loc[dates].astype(float)
    r_spy = spy_daily_returns.loc[dates].astype(float)
    r_cash = compute_cash_daily_returns_for_dates(cash_df, dates)

    if len(r_v3) != len(dates) or len(r_spy) != len(dates):
        raise ValueError("Aligned v3/SPY returns length mismatch with v4_ledger")
    if not np.isfinite(r_v3.to_numpy(dtype=float)).all():
        raise ValueError("v3_daily_returns contains NaN or non-finite values")
    if not np.isfinite(r_spy.to_numpy(dtype=float)).all():
        raise ValueError("spy_daily_returns contains NaN or non-finite values")

    val_v3 = w3
    val_v4 = w4
    eq_comb = np.empty(len(dates), dtype=float)
    prev_ym = dates[0][:7]
    for i, d in enumerate(dates):
        ym = d[:7]
        if i > 0 and ym != prev_ym:
            tot = val_v3 + val_v4
            drift_v3 = val_v3 / tot
            drift_v4 = val_v4 / tot
            traded_frac = abs(w3 - drift_v3) + abs(w4 - drift_v4)
            tot_post = tot * (1.0 - c_rate * traded_frac)
            val_v3 = tot_post * w3
            val_v4 = tot_post * w4
            prev_ym = ym
        val_v3 *= 1.0 + float(r_v3.iloc[i])
        val_v4 *= 1.0 + float(r_v4.iloc[i])
        eq_comb[i] = val_v3 + val_v4

    comb_ledger = pd.DataFrame({"close_equity": eq_comb}, index=pd.Index(dates, name="date"))
    v3_sub_eq = np.cumprod(1.0 + r_v3.to_numpy(dtype=float))
    v3_sub_ledger = pd.DataFrame({"close_equity": v3_sub_eq}, index=pd.Index(dates, name="date"))

    ex_comb = compute_daily_returns(comb_ledger, 1.0) - r_cash
    ex_v3 = r_v3 - r_cash
    ex_v4 = r_v4 - r_cash

    def _safe_corr(a: pd.Series, b: pd.Series) -> float | None:
        if len(a) < 2 or float(a.std(ddof=1)) <= ZERO_STD_EPS or float(b.std(ddof=1)) <= ZERO_STD_EPS:
            return None
        return float(np.corrcoef(a.to_numpy(dtype=float), b.to_numpy(dtype=float))[0, 1])

    crisis_stats: dict[str, Any] = {}
    idx_str = pd.Index(dates)
    for label, (c_start, c_end) in crisis_windows.items():
        mask = (idx_str >= c_start) & (idx_str <= c_end)
        if not mask.any():
            continue
        sub_dates = idx_str[mask]
        comb_slice = _rebased_slice_metrics(comb_ledger, cash_df, c_start, c_end, initial_equity=1.0)
        v3_slice = _rebased_slice_metrics(v3_sub_ledger, cash_df, c_start, c_end, initial_equity=1.0)
        v4_slice = _rebased_slice_metrics(v4_ledger, cash_df, c_start, c_end, initial_equity=1.0)
        crisis_stats[label] = {
            "window": f"{c_start}..{c_end}",
            "corr_v4_vs_v3": _safe_corr(r_v4.loc[sub_dates], r_v3.loc[sub_dates]),
            "corr_v4_vs_spy": _safe_corr(r_v4.loc[sub_dates], r_spy.loc[sub_dates]),
            "v3_max_dd": v3_slice["max_dd"],
            "v4_max_dd": v4_slice["max_dd"],
            "combined_50_50_max_dd": comb_slice["max_dd"],
            "v3_cagr": v3_slice["cagr"],
            "v4_cagr": v4_slice["cagr"],
            "combined_50_50_cagr": comb_slice["cagr"],
        }

    return {
        "window": f"{dates[0]}..{dates[-1]}",
        "trading_days": len(dates),
        "corr_v4_vs_v3_full": _safe_corr(r_v4, r_v3),
        "corr_v4_vs_spy_full": _safe_corr(r_v4, r_spy),
        "v3_standalone_over_v4_window": {
            "cagr": compute_cagr(v3_sub_ledger),
            "max_dd": compute_max_drawdown(v3_sub_ledger),
            "annualized_vol": compute_annualized_vol_from_returns(r_v3),
            "excess_sharpe_over_bil": compute_sharpe_from_returns(ex_v3),
            "calmar_ratio": compute_calmar_ratio(v3_sub_ledger),
        },
        "v4_standalone": {
            "cagr": compute_cagr(v4_ledger),
            "max_dd": compute_max_drawdown(v4_ledger),
            "annualized_vol": compute_annualized_vol_from_returns(r_v4),
            "excess_sharpe_over_bil": compute_sharpe_from_returns(ex_v4),
            "calmar_ratio": compute_calmar_ratio(v4_ledger),
        },
        "combined_50_50": {
            "cagr": compute_cagr(comb_ledger),
            "max_dd": compute_max_drawdown(comb_ledger),
            "annualized_vol": compute_annualized_vol_from_returns(compute_daily_returns(comb_ledger)),
            "excess_sharpe_over_bil": compute_sharpe_from_returns(ex_comb),
            "calmar_ratio": compute_calmar_ratio(comb_ledger),
        },
        "crisis_regimes": crisis_stats,
    }
