"""Genesis v4 portfolio performance, excess-return, multi-asset exposure, and tail-risk metrics.

Implements SPEC_v4.0.md Section 2.5 and Section 5 (V4-D4):
- Core metrics: CAGR, never-reset Max DD, one-sided benchmark-minus-strategy CAGR gap (pp).
- Daily excess returns over cash sleeve (BIL in main runs; SHY in pre-Lehman diagnostic).
- Active returns over matched benchmark.
- Multi-asset exposure distribution, % days in 100% cash, % days all risky assets ON,
  rolling 21-day 1%/5% CVaR, 95%/99% Exceedance, and Vol-of-Vol.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v4.validation import ZERO_STD_EPS, normalize_price_df, require_finite_float, require_int, validate_ledger

WEIGHT_EPS: float = 1e-12


def compute_cagr(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    """Compute compound annual growth rate: (V_T / V0) ** (252 / T) - 1."""
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    v_end = float(ledger["close_equity"].iloc[-1])
    return float((v_end / v0) ** (252.0 / float(len(ledger))) - 1.0)


def compute_max_drawdown(ledger: pd.DataFrame, initial_peak: float = 1.0) -> float:
    """Compute never-reset maximum drawdown against P_t = max(initial_peak, cummax(close_equity))."""
    validate_ledger(ledger)
    p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    running_peak = np.maximum(p0, np.maximum.accumulate(close_eq))
    return float(np.max((running_peak - close_eq) / running_peak))


def cagr_gap_pp(bench_cagr: float, strat_cagr: float) -> float:
    """Compute one-sided benchmark-minus-strategy CAGR gap in percentage points."""
    b = require_finite_float(bench_cagr, "bench_cagr")
    s = require_finite_float(strat_cagr, "strat_cagr")
    return float((b - s) * 100.0)


def compute_daily_returns(ledger: pd.DataFrame, initial_equity: float = 1.0) -> pd.Series:
    """Compute daily net close-to-close portfolio returns starting from V0 = initial_equity."""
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
    """Compute cash-sleeve close-to-close daily returns aligned 1-to-1 to `trading_dates`."""
    cash_norm = normalize_price_df(cash_df, "cash_df", required_cols=("close",))
    dates_list = [str(d) for d in trading_dates]
    if not dates_list:
        raise ValueError("trading_dates must be non-empty")

    cash_dates = list(cash_norm.index.astype(str))
    if dates_list[0] not in cash_norm.index:
        raise ValueError(f"First trading date '{dates_list[0]}' missing from cash_df")
    first_pos = cash_dates.index(dates_list[0])
    if first_pos < 1:
        raise ValueError(f"cash_df must include the prior close before '{dates_list[0]}'")
    aligned_slice = cash_dates[first_pos : first_pos + len(dates_list)]
    if aligned_slice != dates_list:
        raise ValueError("cash_df dates do not match trading_dates in exact 1-to-1 order")

    closes = cash_norm["close"].to_numpy(dtype=float)
    window = closes[first_pos - 1 : first_pos + len(dates_list)]
    rets = (window[1:] / window[:-1]) - 1.0
    return pd.Series(rets, index=pd.Index(dates_list, name="date"), name="cash_return", dtype=float)


def compute_excess_returns_over_cash(
    ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> pd.Series:
    """Compute daily excess portfolio returns over the cash sleeve: r_ex[t] = r_p[t] - r_cash[t]."""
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
    """Compute daily active returns over matched benchmark: r_act[t] = r_p[t] - r_bench[t]."""
    r_p = compute_daily_returns(strategy_ledger, initial_equity=initial_equity)
    r_b = compute_daily_returns(benchmark_ledger, initial_equity=initial_equity)
    if list(r_p.index.astype(str)) != list(r_b.index.astype(str)):
        raise ValueError("strategy_ledger and benchmark_ledger must have identical date indices")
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


def compute_annualized_vol_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized sample volatility (ddof=1) * sqrt(252)."""
    arr = _as_finite_1d(returns)
    if len(arr) < 2:
        return 0.0
    return float(np.std(arr, ddof=1) * np.sqrt(252.0))


def compute_sharpe_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized Sharpe / Information ratio from excess or active daily returns."""
    arr = _as_finite_1d(returns)
    if len(arr) < 2:
        return 0.0
    std = float(np.std(arr, ddof=1))
    if std <= ZERO_STD_EPS:
        return 0.0
    return float((float(np.mean(arr)) / std) * np.sqrt(252.0))


def compute_sortino_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized Sortino ratio (0% target on given excess/raw return series)."""
    arr = _as_finite_1d(returns)
    if len(arr) == 0:
        return 0.0
    downside_dev = float(np.sqrt(np.mean(np.minimum(arr, 0.0) ** 2)))
    if downside_dev <= ZERO_STD_EPS:
        return 0.0
    return float((float(np.mean(arr)) / downside_dev) * np.sqrt(252.0))


def compute_calmar_ratio(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    initial_peak: float = 1.0,
) -> float:
    """Compute CAGR / never-reset Max DD (0.0 when Max DD == 0)."""
    cagr = compute_cagr(ledger, initial_equity=initial_equity)
    max_dd = compute_max_drawdown(ledger, initial_peak=initial_peak)
    if max_dd <= 0.0:
        return 0.0
    return float(cagr / max_dd)


def compute_max_dd_duration(ledger: pd.DataFrame, initial_peak: float = 1.0) -> int:
    """Compute max consecutive trading days strictly below never-reset running peak."""
    validate_ledger(ledger)
    p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    running_peak = np.maximum(p0, np.maximum.accumulate(close_eq))

    max_dur = 0
    cur_dur = 0
    for eq_val, pk_val in zip(close_eq, running_peak):
        if eq_val < pk_val:
            cur_dur += 1
            if cur_dur > max_dur:
                max_dur = cur_dur
        else:
            cur_dur = 0
    return int(max_dur)


def compute_annualized_turnover(ledger: pd.DataFrame) -> float:
    """Compute mean daily two-sided traded notional fraction * 252."""
    validate_ledger(ledger)
    for col in ("traded_notional", "open_pre_equity"):
        if col not in ledger.columns:
            raise ValueError(f"ledger is missing required column '{col}'")
    tn = ledger["traded_notional"].astype(float).to_numpy(dtype=float)
    ope = ledger["open_pre_equity"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(tn).all() or not np.isfinite(ope).all():
        raise ValueError("ledger turnover columns contain non-finite values")
    if not (ope > 0.0).all():
        raise ValueError("ledger 'open_pre_equity' must be > 0")
    return float(np.mean(tn / ope) * 252.0)


def compute_multi_asset_exposure_stats(
    ledger: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
) -> dict[str, Any]:
    """Compute Diagnostic V4-D4 per-asset weight distributions and all-cash/all-ON frequencies."""
    validate_ledger(ledger)
    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    for t in all_tickers:
        col = f"close_w_{t}"
        if col not in ledger.columns:
            raise ValueError(f"ledger missing required weight column '{col}'")

    per_asset: dict[str, dict[str, float]] = {}
    risky_mat_cols: list[np.ndarray] = []
    for t in all_tickers:
        w = ledger[f"close_w_{t}"].astype(float).to_numpy(dtype=float)
        if not np.isfinite(w).all():
            raise ValueError(f"ledger column 'close_w_{t}' contains non-finite values")
        per_asset[t] = {
            "mean_weight": float(np.mean(w)),
            "p10_weight": float(np.quantile(w, 0.10)),
            "p50_weight": float(np.quantile(w, 0.50)),
            "p90_weight": float(np.quantile(w, 0.90)),
            "pct_days_invested": float(np.mean(w > WEIGHT_EPS)),
        }
        if t in risky_tickers:
            risky_mat_cols.append(w)

    risky_mat = np.column_stack(risky_mat_cols)
    cash_w = ledger[f"close_w_{cash_ticker}"].astype(float).to_numpy(dtype=float)
    total_risky_w = risky_mat.sum(axis=1)

    # Monthly rebalance-day frequencies (if 'traded' column is available)
    rebal_rows = ledger.loc[ledger["traded"]] if "traded" in ledger.columns else ledger
    if len(rebal_rows) > 0:
        r_cash = rebal_rows[f"close_w_{cash_ticker}"].astype(float).to_numpy(dtype=float)
        r_risky = np.column_stack([rebal_rows[f"close_w_{t}"].astype(float).to_numpy(dtype=float) for t in risky_tickers])
        pct_months_all_cash = float(np.mean(r_cash >= 1.0 - WEIGHT_EPS))
        pct_months_all_risky_on = float(np.mean((r_risky > WEIGHT_EPS).all(axis=1)))
    else:
        pct_months_all_cash = 0.0
        pct_months_all_risky_on = 0.0

    return {
        "avg_total_risky_exposure": float(np.mean(total_risky_w)),
        "avg_cash_weight": float(np.mean(cash_w)),
        "pct_days_all_cash": float(np.mean(cash_w >= 1.0 - WEIGHT_EPS)),
        "pct_days_all_risky_on": float(np.mean((risky_mat > WEIGHT_EPS).all(axis=1))),
        "pct_months_all_cash": pct_months_all_cash,
        "pct_months_all_risky_on": pct_months_all_risky_on,
        "per_asset": per_asset,
    }


def compute_tail_and_vol_stability(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    horizon_days: int = 21,
) -> dict[str, float | None]:
    """Compute rolling 21-day 1%/5% CVaR, 95%/99% Exceedance, and Vol-of-Vol."""
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    h_days = require_int(horizon_days, "horizon_days", min_val=2)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    daily_rets = compute_daily_returns(ledger, initial_equity=v0)

    roll_vol = daily_rets.rolling(window=h_days, min_periods=h_days).std(ddof=1) * np.sqrt(252.0)
    valid_rv = roll_vol.dropna().to_numpy(dtype=float)
    vol_of_vol: float | None = float(np.std(valid_rv, ddof=1)) if len(valid_rv) >= 2 else None

    eq_with_v0 = np.concatenate(([v0], close_eq))
    if len(close_eq) < h_days:
        return {
            "vol_of_vol": vol_of_vol,
            "cvar_1pct_21d": None,
            "cvar_5pct_21d": None,
            "exceed_95pct_21d": None,
            "exceed_99pct_21d": None,
        }

    r_h = (eq_with_v0[h_days:] / eq_with_v0[:-h_days]) - 1.0
    q01, q05, q95, q99 = np.quantile(r_h, [0.01, 0.05, 0.95, 0.99])
    return {
        "vol_of_vol": vol_of_vol,
        "cvar_1pct_21d": float(np.mean(r_h[r_h <= q01])),
        "cvar_5pct_21d": float(np.mean(r_h[r_h <= q05])),
        "exceed_95pct_21d": float(np.mean(r_h[r_h >= q95])),
        "exceed_99pct_21d": float(np.mean(r_h[r_h >= q99])),
    }


def compute_ledger_summary(
    ledger: pd.DataFrame,
    cash_df: pd.DataFrame,
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Compute complete core + exposure + tail summary dictionary for a portfolio ledger."""
    raw_rets = compute_daily_returns(ledger, initial_equity=initial_equity)
    ex_rets = compute_excess_returns_over_cash(ledger, cash_df, initial_equity=initial_equity)
    summary: dict[str, Any] = {
        "cagr": compute_cagr(ledger, initial_equity=initial_equity),
        "max_dd": compute_max_drawdown(ledger, initial_peak=initial_equity),
        "annualized_vol": compute_annualized_vol_from_returns(raw_rets),
        "excess_sharpe_ratio": compute_sharpe_from_returns(ex_rets),
        "raw_sharpe_ratio": compute_sharpe_from_returns(raw_rets),
        "excess_sortino_ratio": compute_sortino_from_returns(ex_rets),
        "calmar_ratio": compute_calmar_ratio(ledger, initial_equity=initial_equity, initial_peak=initial_equity),
        "max_dd_duration": compute_max_dd_duration(ledger, initial_peak=initial_equity),
        "annualized_turnover": compute_annualized_turnover(ledger),
        "n_rebalances": int(ledger["traded"].sum()) if "traded" in ledger.columns else 0,
        "exposure": compute_multi_asset_exposure_stats(ledger, risky_tickers, cash_ticker),
    }
    summary.update(compute_tail_and_vol_stability(ledger, initial_equity=initial_equity))
    return summary
