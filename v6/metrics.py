"""Genesis v6 portfolio performance, excess-return, exposure, and tail-risk metrics."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v6.validation import (
    ZERO_STD_EPS,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_ledger,
)

WEIGHT_EPS: float = 1e-12


def compute_cagr(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    v_end = float(ledger["close_equity"].iloc[-1])
    return float((v_end / v0) ** (252.0 / float(len(ledger))) - 1.0)


def compute_max_drawdown(ledger: pd.DataFrame, initial_peak: float = 1.0) -> float:
    validate_ledger(ledger)
    p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    running_peak = np.maximum(p0, np.maximum.accumulate(close_eq))
    return float(np.max((running_peak - close_eq) / running_peak))


def cagr_gap_pp(bench_cagr: float, strat_cagr: float) -> float:
    b = require_finite_float(bench_cagr, "bench_cagr")
    s = require_finite_float(strat_cagr, "strat_cagr")
    return float((b - s) * 100.0)


def compute_daily_returns(ledger: pd.DataFrame, initial_equity: float = 1.0) -> pd.Series:
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float)
    prev_eq = close_eq.shift(1).fillna(v0)
    rets = (close_eq / prev_eq) - 1.0
    rets.name = "daily_return"
    return rets


def compute_cash_daily_returns_for_dates(
    cash_df: pd.DataFrame,
    trading_dates: pd.Index | list[str],
) -> pd.Series:
    cash_norm = normalize_price_df(cash_df, "cash_df", required_cols=("close",))
    dates_list = [str(d) for d in trading_dates]
    if not dates_list:
        raise ValueError("trading_dates must be non-empty")
    cash_dates = list(cash_norm.index.astype(str))
    if dates_list[0] not in cash_norm.index:
        raise ValueError(f"First trading date '{dates_list[0]}' missing from cash_df")
    first_pos = cash_dates.index(dates_list[0])
    if first_pos < 1:
        raise ValueError(f"cash_df must include prior close before '{dates_list[0]}'")
    if cash_dates[first_pos : first_pos + len(dates_list)] != dates_list:
        raise ValueError("cash_df dates do not match trading_dates 1-to-1")
    closes = cash_norm["close"].to_numpy(dtype=float)
    window = closes[first_pos - 1 : first_pos + len(dates_list)]
    rets = (window[1:] / window[:-1]) - 1.0
    return pd.Series(rets, index=pd.Index(dates_list, name="date"), name="cash_return", dtype=float)


def compute_excess_returns_over_cash(
    ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> pd.Series:
    r_p = compute_daily_returns(ledger, initial_equity=initial_equity)
    r_c = compute_cash_daily_returns_for_dates(cash_df, r_p.index)
    r_ex = r_p - r_c
    r_ex.name = "excess_return"
    return r_ex


def compute_active_returns(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    initial_equity: float = 1.0,
) -> pd.Series:
    r_p = compute_daily_returns(strategy_ledger, initial_equity=initial_equity)
    r_b = compute_daily_returns(benchmark_ledger, initial_equity=initial_equity)
    if list(r_p.index.astype(str)) != list(r_b.index.astype(str)):
        raise ValueError("strategy_ledger and benchmark_ledger must have identical dates")
    r_act = r_p - r_b
    r_act.name = "active_return"
    return r_act


def _as_finite_1d(returns: pd.Series | np.ndarray) -> np.ndarray:
    arr = np.asarray(returns, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"returns must be 1D, got shape {arr.shape}")
    if len(arr) > 0 and not np.isfinite(arr).all():
        raise ValueError("returns contains NaN or non-finite values")
    return arr


def compute_annualized_vol(returns: pd.Series | np.ndarray) -> float:
    arr = _as_finite_1d(returns)
    if len(arr) < 2:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    return 0.0 if sd <= ZERO_STD_EPS else float(sd * math.sqrt(252.0))


def compute_sharpe(returns: pd.Series | np.ndarray) -> float:
    arr = _as_finite_1d(returns)
    if len(arr) < 2:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    if sd <= ZERO_STD_EPS:
        return 0.0
    return float((float(np.mean(arr)) / sd) * math.sqrt(252.0))


def compute_sortino(returns: pd.Series | np.ndarray) -> float:
    arr = _as_finite_1d(returns)
    if len(arr) == 0:
        return 0.0
    downside_dev = float(np.sqrt(np.mean(np.minimum(arr, 0.0) ** 2)))
    if downside_dev <= ZERO_STD_EPS:
        return 0.0
    return float((float(np.mean(arr)) / downside_dev) * math.sqrt(252.0))


def compute_calmar(ledger: pd.DataFrame, initial_equity: float = 1.0, initial_peak: float = 1.0) -> float:
    cagr = compute_cagr(ledger, initial_equity=initial_equity)
    max_dd = compute_max_drawdown(ledger, initial_peak=initial_peak)
    return 0.0 if max_dd <= 0.0 else float(cagr / max_dd)


def compute_max_dd_duration(ledger: pd.DataFrame, initial_peak: float = 1.0) -> int:
    validate_ledger(ledger)
    p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    running_peak = np.maximum(p0, np.maximum.accumulate(close_eq))
    max_dur = 0
    cur_dur = 0
    for eq_val, pk_val in zip(close_eq, running_peak):
        if eq_val < pk_val:
            cur_dur += 1
            max_dur = max(max_dur, cur_dur)
        else:
            cur_dur = 0
    return int(max_dur)


def compute_annualized_turnover(ledger: pd.DataFrame) -> float:
    validate_ledger(ledger)
    for col in ("traded_notional", "open_pre_equity"):
        if col not in ledger.columns:
            raise ValueError(f"ledger missing required column '{col}'")
    tn = ledger["traded_notional"].astype(float).to_numpy(dtype=float)
    ope = ledger["open_pre_equity"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(tn).all() or not np.isfinite(ope).all():
        raise ValueError("ledger turnover columns contain non-finite values")
    if not (ope > 0.0).all():
        raise ValueError("open_pre_equity must be > 0")
    return float(np.mean(tn / ope) * 252.0)


def compute_multi_asset_exposure_stats(
    ledger: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
) -> dict[str, Any]:
    validate_ledger(ledger)
    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    for t in all_tickers:
        if f"close_w_{t}" not in ledger.columns:
            raise ValueError(f"ledger missing 'close_w_{t}'")

    per_asset: dict[str, dict[str, float]] = {}
    risky_cols: list[np.ndarray] = []
    for t in all_tickers:
        w = ledger[f"close_w_{t}"].astype(float).to_numpy(dtype=float)
        per_asset[t] = {
            "mean_weight": float(np.mean(w)),
            "p10_weight": float(np.quantile(w, 0.10)),
            "p50_weight": float(np.quantile(w, 0.50)),
            "p90_weight": float(np.quantile(w, 0.90)),
        }
        if t in risky_tickers:
            risky_cols.append(w)

    risky_sum = np.column_stack(risky_cols).sum(axis=1)
    cash_w = ledger[f"close_w_{cash_ticker}"].astype(float).to_numpy(dtype=float)
    n_rebalances = int(ledger["traded"].sum()) if "traded" in ledger.columns else 0
    non0_rebalances = max(0, n_rebalances - 1) if "traded" in ledger.columns else 0
    years = float(len(ledger)) / 252.0
    return {
        "avg_total_risky_exposure": float(np.mean(risky_sum)),
        "p10_total_risky_exposure": float(np.quantile(risky_sum, 0.10)),
        "p50_total_risky_exposure": float(np.quantile(risky_sum, 0.50)),
        "p90_total_risky_exposure": float(np.quantile(risky_sum, 0.90)),
        "avg_cash_weight": float(np.mean(cash_w)),
        "pct_days_fully_invested": float(np.mean(cash_w <= WEIGHT_EPS)),
        "rebalance_count": n_rebalances,
        "non0_rebalance_count": non0_rebalances,
        "rebalances_per_yr": float(non0_rebalances / years) if years > 0.0 else 0.0,
        "per_asset": per_asset,
    }


def compute_tail_and_vol_stability(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    horizon_days: int = 21,
) -> dict[str, float | None]:
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    h = require_int(horizon_days, "horizon_days", min_val=1)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    r_daily = compute_daily_returns(ledger, initial_equity=v0).to_numpy(dtype=float)

    if len(close_eq) >= h:
        eq_with_v0 = np.concatenate(([v0], close_eq))
        roll_21d = (eq_with_v0[h:] / eq_with_v0[:-h]) - 1.0
        q01 = float(np.quantile(roll_21d, 0.01))
        q05 = float(np.quantile(roll_21d, 0.05))
        q95 = float(np.quantile(roll_21d, 0.95))
        q99 = float(np.quantile(roll_21d, 0.99))
        cvar_1 = float(np.mean(roll_21d[roll_21d <= q01]))
        cvar_5 = float(np.mean(roll_21d[roll_21d <= q05]))
        exc_95 = float(np.mean(roll_21d[roll_21d >= q95]))
        exc_99 = float(np.mean(roll_21d[roll_21d >= q99]))
    else:
        cvar_1 = cvar_5 = exc_95 = exc_99 = None

    if len(r_daily) >= 252:
        roll_1y_vol = (
            pd.Series(r_daily).rolling(window=252, min_periods=252).std(ddof=1).dropna().to_numpy(dtype=float)
            * math.sqrt(252.0)
        )
        sd_vov = float(np.std(roll_1y_vol, ddof=1)) if len(roll_1y_vol) > 1 else 0.0
        vol_of_vol = 0.0 if sd_vov <= ZERO_STD_EPS else sd_vov
    else:
        vol_of_vol = None

    return {
        "cvar_1pct_21d": cvar_1,
        "cvar_5pct_21d": cvar_5,
        "exceed_95pct_21d": exc_95,
        "exceed_99pct_21d": exc_99,
        "vol_of_vol": vol_of_vol,
    }
