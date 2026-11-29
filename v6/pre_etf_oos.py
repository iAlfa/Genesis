"""Genesis v6 45-year pre-ETF out-of-sample engine (1962-2007, SPEC_v6.0.md Criterion 5).

Runs fixed 62.5% EQ / 37.5% BD10Y with dual-horizon max(RMS_short, RMS_long) + daily_center_buffer,
compounding US equity returns across bond-only holidays and causally forward-filling FRED DTB3.
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Any

import numpy as np
import pandas as pd

from v6.benchmark import build_static_target_weights
from v6.metrics import (
    compute_annualized_turnover,
    compute_cagr,
    compute_calmar,
    compute_excess_returns_over_cash,
    compute_max_drawdown,
    compute_sharpe,
)
from v6.portfolio_engine import run_engine
from v6.portfolio_signal import compute_stage2_dual_weights


def compute_synthetic_10y_treasury_returns(dgs10_pct: pd.Series) -> pd.Series:
    """Compute daily total returns of rolling 10Y semiannual par bond from FRED DGS10."""
    s = dgs10_pct.dropna().sort_index()
    if len(s) < 2:
        raise ValueError("Need at least 2 observations for synthetic 10Y returns")
    dates = pd.to_datetime(s.index)
    yields = s.to_numpy(dtype=float) / 100.0
    rets = np.empty(len(s) - 1, dtype=float)
    for i in range(1, len(s)):
        dt_days = (dates[i] - dates[i - 1]).days
        if dt_days <= 0:
            raise ValueError(f"Non-increasing dates at index {i}")
        dt_yr = dt_days / 365.0
        c = yields[i - 1]
        y = yields[i]
        n_rem = 2.0 * (10.0 - dt_yr)
        if abs(y) < 1e-10:
            price = 1.0 + c * (n_rem / 2.0)
        else:
            disc = (1.0 + y / 2.0) ** (-n_rem)
            price = (c / y) * (1.0 - disc) + disc
        rets[i - 1] = (price + c * dt_yr) - 1.0
    return pd.Series(rets, index=s.index[1:].tolist(), name="BD10Y")


def _returns_to_close_to_close_ohlcv(rets: pd.Series) -> pd.DataFrame:
    dates = [str(d) for d in rets.index]
    arr = rets.astype(float).to_numpy(dtype=float)
    closes = np.empty(len(arr), dtype=float)
    opens = np.empty(len(arr), dtype=float)
    closes[0] = 100.0
    opens[0] = 100.0
    for i in range(1, len(arr)):
        opens[i] = closes[i - 1]
        closes[i] = closes[i - 1] * (1.0 + arr[i])
    return pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, closes),
            "low": np.minimum(opens, closes),
            "close": closes,
            "volume": np.ones(len(arr), dtype=float),
        },
        index=pd.Index(dates, name="date"),
    )


def run_pre_etf_backtest(
    eq_ret: pd.Series,
    bond_ret: pd.Series,
    dtb3_pct: pd.Series,
    active_start_date: str = "1962-04-02",
    active_end_date: str = "2007-12-31",
    target_vol: float = 0.08,
    vol_window_short: int = 15,
    vol_window_long: int = 45,
    cost_rate: float = 0.0003,
    rebalance_buffer: float = 0.05,
    fill_delay: int = 1,
) -> dict[str, Any]:
    """Run causal 62.5% EQ / 37.5% BD10Y dual-horizon Stage-2 test vs unmasked static over 1962-2007."""
    eq_norm = eq_ret.dropna().copy()
    eq_norm.index = pd.Index([str(d) for d in eq_norm.index])
    eq_norm = eq_norm.sort_index()
    eq_dates = list(eq_norm.index)
    eq_vals = eq_norm.to_numpy(dtype=float)

    bd_norm = bond_ret.dropna().copy()
    bd_norm.index = pd.Index([str(d) for d in bd_norm.index])
    bd_norm = bd_norm.sort_index()
    if not eq_dates:
        raise ValueError("eq_ret must be non-empty")

    sliced = [d for d in bd_norm.index if eq_dates[0] <= d <= active_end_date]
    if len(sliced) <= vol_window_long + fill_delay:
        raise ValueError("Insufficient pre-ETF aligned observations")

    comp_eq = np.empty(len(sliced), dtype=float)
    pos0 = bisect_right(eq_dates, sliced[0])
    comp_eq[0] = float(eq_vals[pos0 - 1]) if (pos0 > 0 and eq_dates[pos0 - 1] == sliced[0]) else 0.0
    prev_pos = pos0
    for i in range(1, len(sliced)):
        curr_pos = bisect_right(eq_dates, sliced[i])
        if curr_pos == prev_pos:
            comp_eq[i] = 0.0
        else:
            comp_eq[i] = float(np.prod(1.0 + eq_vals[prev_pos:curr_pos]) - 1.0)
        prev_pos = curr_pos

    eq_s = pd.Series(comp_eq, index=pd.Index(sliced, name="date"), name="EQ")
    bd_s = bd_norm.loc[sliced].astype(float)

    tb_norm = dtb3_pct.dropna().copy()
    tb_norm.index = pd.Index([str(d) for d in tb_norm.index])
    tb_norm = tb_norm.sort_index()
    union_tb_idx = sorted(set(tb_norm.index) | set(sliced))
    tb_aligned = tb_norm.reindex(union_tb_idx).ffill().loc[sliced].astype(float)
    if tb_aligned.isna().any():
        first_na = str(tb_aligned[tb_aligned.isna()].index[0])
        raise ValueError(f"Missing causal DTB3 observation on or before '{first_na}'")

    ts = pd.to_datetime(sliced)
    cash_rets = np.zeros(len(sliced), dtype=float)
    for i in range(1, len(sliced)):
        dt_days = (ts[i] - ts[i - 1]).days
        cash_rets[i] = (float(tb_aligned.iloc[i - 1]) / 100.0) * (dt_days / 365.0)
    cash_s = pd.Series(cash_rets, index=sliced)

    eq_df = _returns_to_close_to_close_ohlcv(eq_s)
    bd_df = _returns_to_close_to_close_ohlcv(bd_s)
    cash_df = _returns_to_close_to_close_ohlcv(cash_s)

    base_w = {"EQ": 0.625, "BD10Y": 0.375}
    risky_frames = {"EQ": eq_df, "BD10Y": bd_df}
    sig = compute_stage2_dual_weights(
        risky_frames=risky_frames,
        base_weights=base_w,
        target_vol=target_vol,
        vol_window_short=vol_window_short,
        vol_window_long=vol_window_long,
        cash_ticker="TBILL3M",
        first_signal_date=sliced[vol_window_long],
    )
    res_v6 = run_engine(
        risky_frames=risky_frames,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=active_start_date,
        rebalance_mode="daily_center_buffer",
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        fill_delay=fill_delay,
        cash_ticker="TBILL3M",
    )

    static_tw = build_static_target_weights(sliced, base_w, alpha=1.0, cash_ticker="TBILL3M")
    res_static = run_engine(
        risky_frames=risky_frames,
        cash_df=cash_df,
        target_weights=static_tw,
        start_date=active_start_date,
        rebalance_mode="daily_center_buffer",
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        fill_delay=fill_delay,
        cash_ticker="TBILL3M",
    )

    ex_v6 = compute_excess_returns_over_cash(res_v6["ledger"], cash_df)
    ex_st = compute_excess_returns_over_cash(res_static["ledger"], cash_df)
    avg_risky = float((res_v6["ledger"]["close_w_EQ"] + res_v6["ledger"]["close_w_BD10Y"]).mean())

    stag_mask = [str(d) <= "1981-09-30" for d in res_v6["ledger"].index]
    stag_v6_dd = None
    stag_st_dd = None
    if sum(stag_mask) >= 10:
        stag_v6_dd = compute_max_drawdown(res_v6["ledger"].loc[stag_mask])
        stag_st_dd = compute_max_drawdown(res_static["ledger"].loc[stag_mask])

    return {
        "first_trading_date": res_v6["first_trading_date"],
        "last_trading_date": res_v6["last_trading_date"],
        "trading_days": res_v6["trading_days"],
        "v6_cagr": compute_cagr(res_v6["ledger"]),
        "v6_max_dd": compute_max_drawdown(res_v6["ledger"]),
        "v6_excess_sr": compute_sharpe(ex_v6),
        "v6_calmar": compute_calmar(res_v6["ledger"]),
        "v6_turnover": compute_annualized_turnover(res_v6["ledger"]),
        "v6_rebalances_per_yr": res_v6["rebalances_per_yr"],
        "v6_avg_risky_exposure": avg_risky,
        "static_cagr": compute_cagr(res_static["ledger"]),
        "static_max_dd": compute_max_drawdown(res_static["ledger"]),
        "static_excess_sr": compute_sharpe(ex_st),
        "static_calmar": compute_calmar(res_static["ledger"]),
        "stagflation_1962_1981_v6_max_dd": stag_v6_dd,
        "stagflation_1962_1981_static_max_dd": stag_st_dd,
    }
