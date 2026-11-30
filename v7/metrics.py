"""Performance, risk, tail, and Bailey-Lopez de Prado (2014) DSR metrics for Genesis v7."""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from v7.validation import ZERO_STD_EPS, normalize_price_df

EULER_MASCHERONI: float = 0.5772156649015329
_STD_NORMAL = NormalDist(0.0, 1.0)


def compute_daily_returns(ledger: pd.DataFrame, initial_equity: float = 1.0) -> pd.Series:
    eq = ledger["close_equity"].astype(float)
    prev = eq.shift(1).fillna(float(initial_equity))
    rets = (eq / prev) - 1.0
    rets.name = "daily_return"
    return rets


def compute_excess_returns_over_cash(
    ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> pd.Series:
    strat_r = compute_daily_returns(ledger, initial_equity=initial_equity)
    norm_cash = normalize_price_df(cash_df, name="cash_df", required_cols=("close",))
    cash_r_full = norm_cash["close"].pct_change()
    missing = [str(d) for d in strat_r.index if str(d) not in cash_r_full.index]
    if missing:
        raise ValueError(f"Cash series missing {len(missing)} ledger dates, first: {missing[0]}")
    cash_r = cash_r_full.loc[strat_r.index].astype(float)
    if cash_r.isna().any():
        first_na = str(cash_r[cash_r.isna()].index[0])
        raise ValueError(f"Cash return is NaN on active date '{first_na}' (needs >=1 prior close)")
    ex = strat_r - cash_r
    ex.name = "excess_return"
    return ex


def compute_active_returns(strat_ledger: pd.DataFrame, bench_ledger: pd.DataFrame) -> pd.Series:
    if list(strat_ledger.index) != list(bench_ledger.index):
        raise ValueError("Strategy and benchmark ledgers must share identical dates")
    act = compute_daily_returns(strat_ledger) - compute_daily_returns(bench_ledger)
    act.name = "active_return"
    return act


def compute_cagr(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    n = len(ledger)
    if n < 1:
        raise ValueError("Empty ledger")
    end_eq = float(ledger["close_equity"].iloc[-1])
    return float((end_eq / float(initial_equity)) ** (252.0 / float(n)) - 1.0)


def compute_max_drawdown(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    eq = ledger["close_equity"].to_numpy(dtype=float)
    peaks = np.maximum(float(initial_equity), np.maximum.accumulate(eq))
    return float(np.max((peaks - eq) / peaks))


def compute_annualized_vol(returns: pd.Series) -> float:
    arr = returns.to_numpy(dtype=float)
    if len(arr) < 2:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    return 0.0 if sd <= ZERO_STD_EPS else sd * math.sqrt(252.0)


def compute_sharpe(returns: pd.Series) -> float:
    arr = returns.to_numpy(dtype=float)
    if len(arr) < 2:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    if sd <= ZERO_STD_EPS:
        return 0.0
    return float(np.mean(arr) / sd) * math.sqrt(252.0)


def compute_sortino(excess_returns: pd.Series) -> float:
    arr = excess_returns.to_numpy(dtype=float)
    if len(arr) < 2:
        return 0.0
    down = np.minimum(0.0, arr)
    dd = math.sqrt(float(np.mean(down * down)))
    if dd <= ZERO_STD_EPS:
        return 0.0
    return float(np.mean(arr) / dd) * math.sqrt(252.0)


def compute_calmar(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    mdd = compute_max_drawdown(ledger, initial_equity=initial_equity)
    return 0.0 if mdd <= ZERO_STD_EPS else compute_cagr(ledger, initial_equity=initial_equity) / mdd


def compute_annualized_turnover(ledger: pd.DataFrame) -> float:
    n = len(ledger)
    if n < 1:
        return 0.0
    tn = ledger["traded_notional"].to_numpy(dtype=float)
    eq = ledger["open_pre_equity"].to_numpy(dtype=float)
    return float(np.sum(tn / eq) * (252.0 / float(n)))


def cagr_gap_pp(bench_cagr: float, strat_cagr: float) -> float:
    return (float(bench_cagr) - float(strat_cagr)) * 100.0


def compute_max_dd_duration_days(ledger: pd.DataFrame, initial_equity: float = 1.0) -> int:
    eq = ledger["close_equity"].to_numpy(dtype=float)
    peak = float(initial_equity)
    cur_dur, max_dur = 0, 0
    for val in eq:
        if val >= peak:
            peak = val
            cur_dur = 0
        else:
            cur_dur += 1
            max_dur = max(max_dur, cur_dur)
    return max_dur


def compute_tail_metrics(daily_returns: pd.Series) -> dict[str, float]:
    arr = daily_returns.to_numpy(dtype=float)
    if len(arr) < 25:
        return {"cvar_1pct_21d": 0.0, "cvar_5pct_21d": 0.0, "vol_of_vol": 0.0}
    log_r = np.log1p(arr)
    cs = np.concatenate(([0.0], np.cumsum(log_r)))
    r21 = np.expm1(cs[21:] - cs[:-21])
    q01 = float(np.quantile(r21, 0.01))
    q05 = float(np.quantile(r21, 0.05))
    cvar1 = float(np.mean(r21[r21 <= q01])) if np.any(r21 <= q01) else q01
    cvar5 = float(np.mean(r21[r21 <= q05])) if np.any(r21 <= q05) else q05
    roll_v = pd.Series(arr).rolling(21).std(ddof=1).dropna().to_numpy(dtype=float) * math.sqrt(252.0)
    vov = float(np.std(roll_v, ddof=1)) if len(roll_v) >= 2 else 0.0
    return {"cvar_1pct_21d": cvar1, "cvar_5pct_21d": cvar5, "vol_of_vol": vov}


def compute_deflated_sharpe_ratio(
    returns: pd.Series,
    n_trials: float,
    sr_variance_ann: float,
    periods_per_year: float = 252.0,
) -> float:
    arr = returns.to_numpy(dtype=float)
    t_len = len(arr)
    if t_len < 3:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    if sd <= ZERO_STD_EPS:
        return 0.0

    sr_hat = float(np.mean(arr) / sd)
    centered = arr - float(np.mean(arr))
    m2 = float(np.mean(centered**2))
    skew = float(np.mean(centered**3) / (m2**1.5)) if m2 > ZERO_STD_EPS else 0.0
    kurt_raw = float(np.mean(centered**4) / (m2**2)) if m2 > ZERO_STD_EPS else 3.0

    if n_trials <= 1.0 or sr_variance_ann <= 0.0:
        sr_star = 0.0
    else:
        v_per_period = float(sr_variance_ann) / float(periods_per_year)
        z1 = _STD_NORMAL.inv_cdf(1.0 - 1.0 / float(n_trials))
        z2 = _STD_NORMAL.inv_cdf(1.0 - 1.0 / (float(n_trials) * math.e))
        sr_star = math.sqrt(v_per_period) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)

    denom_inner = 1.0 - skew * sr_hat + ((kurt_raw - 1.0) / 4.0) * (sr_hat**2)
    if denom_inner <= ZERO_STD_EPS:
        return 0.0
    z_stat = (sr_hat - sr_star) * math.sqrt(float(t_len - 1)) / math.sqrt(denom_inner)
    return float(_STD_NORMAL.cdf(z_stat))


def compute_dsr_report(
    centre_returns: pd.Series,
    grid_returns_list: list[pd.Series],
    cumulative_m: int = 142,
    local_m: int = 10,
) -> dict[str, Any]:
    t_len = len(centre_returns)
    mat = np.column_stack([s.to_numpy(dtype=float) for s in grid_returns_list])
    k_grid = mat.shape[1]
    corr = np.corrcoef(mat, rowvar=False)
    off_diag = [float(corr[i, j]) for i in range(k_grid) for j in range(i + 1, k_grid) if math.isfinite(corr[i, j])]
    rho_hat = float(np.mean(off_diag)) if off_diag else 0.0
    n_hat = float(rho_hat + (1.0 - rho_hat) * float(k_grid))

    srs_ann = [compute_sharpe(s) for s in grid_returns_list]
    v_emp_ann = float(np.var(srs_ann, ddof=1)) if len(srs_ann) >= 2 else 0.0
    floor_v_ann = 252.0 / float(max(1, t_len - 1))

    tiers: dict[str, dict[str, float]] = {}
    for label, v_ann in (
        ("empirical_grid", v_emp_ann),
        ("sampling_floor_1_over_Tm1", floor_v_ann),
        ("prior_v_ann_0.10", 0.10),
        ("prior_v_ann_0.25", 0.25),
        ("prior_v_ann_0.50", 0.50),
    ):
        tiers[label] = {
            "v_ann": round(v_ann, 6),
            "psr_0": round(compute_deflated_sharpe_ratio(centre_returns, 1.0, v_ann), 6),
            f"M={local_m}": round(compute_deflated_sharpe_ratio(centre_returns, float(local_m), v_ann), 6),
            f"M={cumulative_m}": round(compute_deflated_sharpe_ratio(centre_returns, float(cumulative_m), v_ann), 6),
        }

    return {
        "ann_sr": round(compute_sharpe(centre_returns), 6),
        "rho_hat": round(rho_hat, 6),
        "n_hat": round(n_hat, 4),
        "n_hat_le_2_fallback_psr0": bool(n_hat <= 2.0),
        "v_emp_ann": round(v_emp_ann, 6),
        "floor_v_ann": round(floor_v_ann, 6),
        "tiers": tiers,
    }
