"""Genesis v3 portfolio performance, excess-return, exposure, and tail-risk metrics.

Implements SPEC_v3.0.md Sections 2.5 and 5.4:
- Core binding metrics: CAGR, never-reset Max DD, CAGR gap (pp).
- Excess returns over SHY (`r_ex = r_p - r_shy`) for all v3 Sharpe & DSR statistics (V3-DEC-13).
- Active returns over matched benchmark (`r_act = r_p - r_bench`) for IR & DIR.
- Exposure, cap-binding (`w == 1.0`), 21-day rolling 1%/5% Mean Shortfall (CVaR),
  95%/99% Mean Exceedance, and Vol-of-Vol (Harvey et al. 2018).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from v3.validation import normalize_price_df, require_finite_float, require_int, validate_ledger

CAP_AT_ONE_EPS: float = 1e-12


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


def compute_shy_daily_returns_for_dates(
    shy_df: pd.DataFrame,
    trading_dates: pd.Index | list[str],
) -> pd.Series:
    """Compute SHY close-to-close daily returns aligned exactly to `trading_dates`.

    Requires `shy_df` to include the trading day immediately preceding `trading_dates[0]`
    so Day 1 return equals SHY_close[d_0] / SHY_close[d_{-1}] - 1.
    """
    shy_norm = normalize_price_df(shy_df, "shy_df", required_cols=("close",))
    dates_list = [str(d) for d in trading_dates]
    if not dates_list:
        raise ValueError("trading_dates must be non-empty")

    shy_dates = list(shy_norm.index.astype(str))
    if dates_list[0] not in shy_norm.index:
        raise ValueError(f"First trading date '{dates_list[0]}' missing from SHY")
    first_pos = shy_dates.index(dates_list[0])
    if first_pos < 1:
        raise ValueError(
            f"SHY must include the prior close strictly before '{dates_list[0]}' for Day 1 return"
        )
    aligned_slice = shy_dates[first_pos : first_pos + len(dates_list)]
    if aligned_slice != dates_list:
        raise ValueError("SHY dates do not match trading_dates in exact 1-to-1 order")

    closes = shy_norm["close"].to_numpy(dtype=float)
    window = closes[first_pos - 1 : first_pos + len(dates_list)]
    rets = (window[1:] / window[:-1]) - 1.0
    return pd.Series(rets, index=pd.Index(dates_list, name="date"), name="shy_return", dtype=float)


def compute_excess_returns_over_shy(
    ledger: pd.DataFrame,
    shy_df: pd.DataFrame,
    initial_equity: float = 1.0,
) -> pd.Series:
    """Compute daily excess portfolio returns over SHY: r_ex[t] = r_p[t] - r_shy[t] (V3-DEC-13)."""
    r_p = compute_daily_returns(ledger, initial_equity=initial_equity)
    r_shy = compute_shy_daily_returns_for_dates(shy_df, r_p.index)
    r_ex = r_p - r_shy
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


def _as_finite_1d_returns(returns: pd.Series | np.ndarray) -> np.ndarray:
    arr = np.asarray(returns, dtype=float)
    if arr.ndim != 1:
        raise ValueError(f"returns must be 1D, got shape {arr.shape}")
    if len(arr) > 0 and not np.isfinite(arr).all():
        raise ValueError("returns contains NaN or non-finite values")
    return arr


def compute_annualized_vol_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized sample volatility (ddof=1) * sqrt(252) from daily returns."""
    arr = _as_finite_1d_returns(returns)
    if len(arr) < 2:
        return 0.0
    return float(np.std(arr, ddof=1) * np.sqrt(252.0))


def compute_sharpe_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized Sharpe / Information ratio from an excess or active return series."""
    arr = _as_finite_1d_returns(returns)
    if len(arr) < 2:
        return 0.0
    std = float(np.std(arr, ddof=1))
    if std <= 0.0:
        return 0.0
    return float((float(np.mean(arr)) / std) * np.sqrt(252.0))


def compute_sortino_from_returns(returns: pd.Series | np.ndarray) -> float:
    """Compute annualized Sortino ratio (0% target on given excess/raw return series)."""
    arr = _as_finite_1d_returns(returns)
    if len(arr) == 0:
        return 0.0
    downside_dev = float(np.sqrt(np.mean(np.minimum(arr, 0.0) ** 2)))
    if downside_dev <= 0.0:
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
        raise ValueError("ledger turnover columns contain NaN or non-finite values")
    if not (ope > 0.0).all():
        raise ValueError("ledger column 'open_pre_equity' must be > 0")
    return float(np.mean(tn / ope) * 252.0)


def compute_exposure_stats(ledger: pd.DataFrame) -> dict[str, float]:
    """Compute equity exposure distribution and % of days capped at w = 1.0 (Diagnostic V3-D4)."""
    validate_ledger(ledger)
    for col in ("target_eq_weight", "close_eq_weight"):
        if col not in ledger.columns:
            raise ValueError(f"ledger is missing required column '{col}'")
    w_close = ledger["close_eq_weight"].astype(float).to_numpy(dtype=float)
    w_target = ledger["target_eq_weight"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(w_close).all() or not np.isfinite(w_target).all():
        raise ValueError("ledger weight columns contain NaN or non-finite values")
    return {
        "avg_eq_exposure": float(np.mean(w_close)),
        "p10_eq_weight": float(np.quantile(w_close, 0.10)),
        "p50_eq_weight": float(np.quantile(w_close, 0.50)),
        "p90_eq_weight": float(np.quantile(w_close, 0.90)),
        "pct_days_capped_at_one": float(np.mean(w_target >= 1.0 - CAP_AT_ONE_EPS)),
    }


def compute_tail_and_vol_stability(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    horizon_days: int = 21,
) -> dict[str, float | None]:
    """Compute rolling 21-day 1%/5% Mean Shortfall (CVaR), 95%/99% Exceedance, and Vol-of-Vol."""
    validate_ledger(ledger)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)
    h_days = require_int(horizon_days, "horizon_days", min_val=2)
    close_eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    daily_rets = compute_daily_returns(ledger, initial_equity=v0)

    # Vol-of-Vol: std (ddof=1) of trailing 21-day annualized realized volatility (Harvey et al.)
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


def compute_ledger_metrics(
    ledger: pd.DataFrame,
    shy_df: pd.DataFrame,
    initial_equity: float = 1.0,
    initial_peak: float = 1.0,
    target_vol: float | None = None,
) -> dict[str, float | int | None]:
    """Compute full suite of Genesis v3 single-ledger metrics (excess Sharpe over SHY)."""
    raw_rets = compute_daily_returns(ledger, initial_equity=initial_equity)
    ex_rets = compute_excess_returns_over_shy(ledger, shy_df, initial_equity=initial_equity)
    ann_vol = compute_annualized_vol_from_returns(raw_rets)
    exposure = compute_exposure_stats(ledger)
    tails = compute_tail_and_vol_stability(ledger, initial_equity=initial_equity)

    out: dict[str, float | int | None] = {
        "cagr": compute_cagr(ledger, initial_equity=initial_equity),
        "max_dd": compute_max_drawdown(ledger, initial_peak=initial_peak),
        "annualized_vol": ann_vol,
        "excess_sharpe_ratio": compute_sharpe_from_returns(ex_rets),
        "raw_sharpe_ratio": compute_sharpe_from_returns(raw_rets),
        "excess_sortino_ratio": compute_sortino_from_returns(ex_rets),
        "calmar_ratio": compute_calmar_ratio(
            ledger, initial_equity=initial_equity, initial_peak=initial_peak
        ),
        "max_dd_duration": compute_max_dd_duration(ledger, initial_peak=initial_peak),
        "annualized_turnover": compute_annualized_turnover(ledger),
        **exposure,
        **tails,
    }
    if target_vol is not None:
        tv = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True)
        out["realized_to_target_vol_ratio"] = float(ann_vol / tv)
    return out
