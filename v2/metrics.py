"""Portfolio performance and risk metrics computed from a daily engine ledger.

Implements Section M of the Session 3 specification:
- Core metrics: CAGR, never-reset maximum drawdown, CAGR gap (pp), whipsaw cost (pp).
- Report-only metrics (never affect PASS/FAIL): annualized volatility, Sharpe ratio,
  Sortino ratio, Calmar ratio, maximum drawdown duration, annualized turnover,
  average SPY exposure, and kill-switch trigger count.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _validate_ledger(ledger: pd.DataFrame) -> None:
    """Validate that the ledger is a non-empty DataFrame with valid close_equity."""
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    ledger_dates = ledger.index.astype(str)
    if ledger_dates.duplicated().any() or not ledger_dates.is_monotonic_increasing:
        raise ValueError("ledger dates must be strictly increasing")
    if "close_equity" not in ledger.columns:
        raise ValueError("ledger is missing required column 'close_equity'")
    close_eq = ledger["close_equity"].astype(float)
    if close_eq.isna().any():
        raise ValueError("ledger column 'close_equity' contains NaN values")
    if not (close_eq > 0.0).all():
        raise ValueError("ledger column 'close_equity' must be strictly positive")


def compute_cagr(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    """Compute compound annual growth rate: (V_T / V0) ** (252 / T) - 1."""
    _validate_ledger(ledger)
    if initial_equity <= 0.0:
        raise ValueError(f"initial_equity must be > 0, got {initial_equity}")
    t_days = len(ledger)
    v_end = float(ledger["close_equity"].iloc[-1])
    return float((v_end / float(initial_equity)) ** (252.0 / float(t_days)) - 1.0)


def compute_max_drawdown(ledger: pd.DataFrame, initial_peak: float = 1.0) -> float:
    """Compute never-reset maximum drawdown against P_t = max(initial_peak, cummax(close_equity))."""
    _validate_ledger(ledger)
    if initial_peak <= 0.0:
        raise ValueError(f"initial_peak must be > 0, got {initial_peak}")
    close_eq = ledger["close_equity"].astype(float)
    running_peak = np.maximum(float(initial_peak), close_eq.cummax())
    drawdowns = (running_peak - close_eq) / running_peak
    return float(drawdowns.max())


def cagr_gap_pp(bench_cagr: float, strat_cagr: float) -> float:
    """Compute benchmark-minus-strategy CAGR gap in percentage points.

    ASSUMPTION (M1): Direction is (bench_cagr - strat_cagr) * 100.0, so positive values
    indicate the strategy trails the equal-risk benchmark (pending owner confirmation).
    """
    if np.isnan(bench_cagr) or np.isnan(strat_cagr):
        raise ValueError("bench_cagr and strat_cagr must not be NaN")
    return float((float(bench_cagr) - float(strat_cagr)) * 100.0)


def whipsaw_pp(cagr_no_ks: float, cagr_ks: float) -> float:
    """Compute kill-switch whipsaw cost in percentage points: (cagr_no_ks - cagr_ks) * 100."""
    if np.isnan(cagr_no_ks) or np.isnan(cagr_ks):
        raise ValueError("cagr_no_ks and cagr_ks must not be NaN")
    return float((float(cagr_no_ks) - float(cagr_ks)) * 100.0)


def compute_daily_returns(ledger: pd.DataFrame, initial_equity: float = 1.0) -> pd.Series:
    """Compute daily net close-to-close portfolio returns from V0 = initial_equity.

    ASSUMPTION (M2): Day 1 return is close_equity[0] / initial_equity - 1.0 (including
    Day 1 entry cost and intraday move); subsequent days use close_equity[t] / close_equity[t-1] - 1.0.
    """
    _validate_ledger(ledger)
    if initial_equity <= 0.0:
        raise ValueError(f"initial_equity must be > 0, got {initial_equity}")
    close_eq = ledger["close_equity"].astype(float)
    prev_eq = close_eq.shift(1).fillna(float(initial_equity))
    return (close_eq / prev_eq) - 1.0


def compute_annualized_vol(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    """Compute report-only annualized volatility of daily strategy returns.

    ASSUMPTION (M3): Sample standard deviation (ddof=1) of daily returns multiplied by
    sqrt(252); returns 0.0 if fewer than 2 rows exist.
    """
    rets = compute_daily_returns(ledger, initial_equity=initial_equity)
    if len(rets) < 2:
        return 0.0
    return float(rets.std(ddof=1) * np.sqrt(252.0))


def compute_sharpe_ratio(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    """Compute report-only annualized Sharpe ratio with zero risk-free rate.

    ASSUMPTION (M3): (mean(r) / std(r, ddof=1)) * sqrt(252) with 0% risk-free rate;
    returns 0.0 if fewer than 2 rows exist or sample standard deviation is 0.0.
    """
    rets = compute_daily_returns(ledger, initial_equity=initial_equity)
    if len(rets) < 2:
        return 0.0
    std = float(rets.std(ddof=1))
    if std == 0.0:
        return 0.0
    return float((float(rets.mean()) / std) * np.sqrt(252.0))


def compute_sortino_ratio(ledger: pd.DataFrame, initial_equity: float = 1.0) -> float:
    """Compute report-only annualized Sortino ratio with 0% target return.

    ASSUMPTION (M4): Uses full-sample downside semi-deviation sqrt(mean(min(r, 0)^2))
    across all T daily returns and multiplies by sqrt(252); returns 0.0 if downside
    deviation is 0.0.
    """
    rets = compute_daily_returns(ledger, initial_equity=initial_equity)
    downside_sq = np.minimum(rets.to_numpy(dtype=float), 0.0) ** 2
    downside_dev = float(np.sqrt(np.mean(downside_sq)))
    if downside_dev == 0.0:
        return 0.0
    return float((float(rets.mean()) / downside_dev) * np.sqrt(252.0))


def compute_calmar_ratio(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    initial_peak: float = 1.0,
) -> float:
    """Compute report-only Calmar ratio: CAGR / max_drawdown.

    ASSUMPTION (M5): Defined as compute_cagr / compute_max_drawdown; returns 0.0 when
    max_drawdown == 0.0.
    """
    cagr = compute_cagr(ledger, initial_equity=initial_equity)
    max_dd = compute_max_drawdown(ledger, initial_peak=initial_peak)
    if max_dd == 0.0:
        return 0.0
    return float(cagr / max_dd)


def compute_max_dd_duration(ledger: pd.DataFrame, initial_peak: float = 1.0) -> int:
    """Compute report-only maximum drawdown duration in trading days.

    ASSUMPTION (M6): Maximum number of consecutive trading days where close_equity is
    strictly below the never-reset running peak P_t = max(initial_peak, cummax(close_equity)),
    counting through the end of the ledger if unrecovered.
    """
    _validate_ledger(ledger)
    if initial_peak <= 0.0:
        raise ValueError(f"initial_peak must be > 0, got {initial_peak}")
    close_eq = ledger["close_equity"].astype(float).to_numpy()
    running_peak = np.maximum(float(initial_peak), np.maximum.accumulate(close_eq))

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
    """Compute report-only annualized portfolio turnover.

    ASSUMPTION (M7): Mean daily two-sided traded notional fraction
    mean(traded_notional / open_pre_equity) * 252.0.
    """
    _validate_ledger(ledger)
    for col in ("traded_notional", "open_pre_equity"):
        if col not in ledger.columns:
            raise ValueError(f"ledger is missing required column '{col}'")
    tn = ledger["traded_notional"].astype(float)
    ope = ledger["open_pre_equity"].astype(float)
    if tn.isna().any() or not np.isfinite(tn.to_numpy()).all():
        raise ValueError("ledger column traded_notional contains NaN or non-finite values")
    if ope.isna().any() or not np.isfinite(ope.to_numpy()).all():
        raise ValueError("ledger column open_pre_equity contains NaN or non-finite values")
    if not (ope > 0.0).all():
        raise ValueError("ledger column open_pre_equity must be > 0")
    daily_turnover = tn / ope
    return float(daily_turnover.mean() * 252.0)


def compute_avg_spy_exposure(ledger: pd.DataFrame) -> float:
    """Compute report-only average end-of-day SPY weight across the ledger.

    ASSUMPTION (M7): Arithmetic mean of close_spy_weight over all T rows.
    """
    _validate_ledger(ledger)
    if "close_spy_weight" not in ledger.columns:
        raise ValueError("ledger is missing required column 'close_spy_weight'")
    w_spy = ledger["close_spy_weight"].astype(float)
    if w_spy.isna().any() or not np.isfinite(w_spy.to_numpy()).all():
        raise ValueError("ledger column close_spy_weight contains NaN or non-finite values")
    return float(w_spy.mean())


def compute_trigger_count(ledger: pd.DataFrame) -> int:
    """Compute report-only count of kill-switch pause entries observed in the ledger.

    ASSUMPTION (M7): Counts rows where kill_active is True and days_in_pause == 1
    (Pause Day 1 entry into 100% SHY); returns 0 when kill-switch columns are absent.
    """
    _validate_ledger(ledger)
    if "kill_active" not in ledger.columns or "days_in_pause" not in ledger.columns:
        return 0
    for val in ledger["kill_active"]:
        if not isinstance(val, (bool, np.bool_)):
            raise ValueError(f"ledger column kill_active must be bool, got {val!r}")
    kill_active = ledger["kill_active"].astype(bool)
    days_in_pause = ledger["days_in_pause"].astype(int)
    return int((kill_active & (days_in_pause == 1)).sum())


def compute_ledger_metrics(
    ledger: pd.DataFrame,
    initial_equity: float = 1.0,
    initial_peak: float = 1.0,
) -> dict[str, float | int]:
    """Compute all core and report-only single-ledger metrics."""
    return {
        "cagr": compute_cagr(ledger, initial_equity=initial_equity),
        "max_dd": compute_max_drawdown(ledger, initial_peak=initial_peak),
        "annualized_vol": compute_annualized_vol(ledger, initial_equity=initial_equity),
        "sharpe_ratio": compute_sharpe_ratio(ledger, initial_equity=initial_equity),
        "sortino_ratio": compute_sortino_ratio(ledger, initial_equity=initial_equity),
        "calmar_ratio": compute_calmar_ratio(
            ledger, initial_equity=initial_equity, initial_peak=initial_peak
        ),
        "max_dd_duration": compute_max_dd_duration(ledger, initial_peak=initial_peak),
        "annualized_turnover": compute_annualized_turnover(ledger),
        "avg_spy_exposure": compute_avg_spy_exposure(ledger),
        "trigger_count": compute_trigger_count(ledger),
    }
