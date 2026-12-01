"""Track B Stress Test: Cross-Asset Time-Series Momentum (TSMOM / Managed Futures)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from pathlib import Path
from track_stress_lab.common import (
    TRADING_DAYS_PER_YEAR,
    apply_annual_drag,
    compute_perf_metrics,
    fetch_yahoo_closes,
    slice_metrics,
)


def simulate_tsmom(
    asset_returns: pd.DataFrame,
    rf: pd.Series,
    allow_short: bool = True,
    vol_window: int = 60,
    target_asset_vol: float = 0.12,
    rebalance: str = "monthly",
    cost_bps: float = 3.0,
) -> dict[str, Any]:
    """Simulate strictly causal multi-horizon (21/63/252d) cross-asset TSMOM.

    Collateralized over `rf`:
    `r_p[t] = rf[t] + sum(w_i[t] * (r_i[t] - rf[t])) - turnover * cost_bps * 1e-4`
    with gross notional sum(|w_i|) <= 1.0 (unlevered collateralized cap).
    """
    dates = [str(d) for d in asset_returns.index]
    cols = list(asset_returns.columns)
    n_days, n_assets = asset_returns.shape
    mat = asset_returns.to_numpy(dtype=float)
    rf_arr = rf.reindex(asset_returns.index).ffill().bfill().to_numpy(dtype=float)

    weights = np.zeros((n_days, n_assets), dtype=float)
    port_rets = np.empty(n_days, dtype=float)
    turnover_daily = np.zeros(n_days, dtype=float)

    w_cur = np.zeros(n_assets, dtype=float)
    warmup = 252

    for t in range(n_days):
        do_rebal = t >= warmup and (rebalance == "daily" or (t > 0 and dates[t][:7] != dates[t - 1][:7]) or t == warmup)
        if do_rebal:
            # Strictly trailing returns [0..t-1]
            signals = np.zeros(n_assets, dtype=float)
            for h in (21, 63, 252):
                cum_h = np.prod(1.0 + mat[t - h : t], axis=0) - 1.0
                s_h = np.where(cum_h > 0.0, 1.0, (-1.0 if allow_short else 0.0))
                signals += s_h
            signals /= 3.0

            trail_vol = np.std(mat[t - vol_window : t], axis=0, ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR)
            raw_w = np.where(trail_vol > 1e-8, signals * (target_asset_vol / (trail_vol * n_assets)), 0.0)
            gross = float(np.sum(np.abs(raw_w)))
            if gross > 1.0:
                raw_w = raw_w / gross
            w_tgt = raw_w
        else:
            w_tgt = w_cur if t >= warmup else np.zeros(n_assets, dtype=float)

        traded = float(np.sum(np.abs(w_tgt - w_cur)))
        turnover_daily[t] = traded
        cost = traded * (cost_bps * 1e-4)

        weights[t] = w_tgt
        excess_assets = mat[t] - rf_arr[t]
        port_rets[t] = rf_arr[t] + float(np.dot(w_tgt, excess_assets)) - cost
        w_cur = w_tgt

    return {
        "returns": pd.Series(port_rets, index=asset_returns.index, name="tsmom"),
        "weights": pd.DataFrame(weights, index=asset_returns.index, columns=cols),
        "turnover_ann": float(np.mean(turnover_daily[warmup:]) * TRADING_DAYS_PER_YEAR) if n_days > warmup else 0.0,
    }


def run_track_b_stress(repo_root: Path | None = None) -> dict[str, Any]:
    """Download multi-asset ETFs + DBMF benchmark and stress test Track B TSMOM."""
    tickers = ["SPY", "EFA", "TLT", "GLD", "DBC", "UUP", "SHY", "DBMF"]
    cache_path = (repo_root or Path.cwd()) / "track_stress_lab/data/yf_tsmom.csv"
    px = fetch_yahoo_closes(tickers, "2007-03-01", cache_path)

    core_cols = ["SPY", "EFA", "TLT", "GLD", "DBC", "UUP"]
    core_px = px[core_cols + ["SHY"]].dropna()
    core_rets = core_px[core_cols].pct_change().dropna()
    rf = core_px["SHY"].pct_change().loc[core_rets.index]

    # Evaluation starts after 252d warmup
    eval_start = str(core_rets.index[252])

    ls_3 = simulate_tsmom(core_rets, rf, allow_short=True, cost_bps=3.0)
    ls_10 = simulate_tsmom(core_rets, rf, allow_short=True, cost_bps=10.0)
    ls_20_drag = apply_annual_drag(simulate_tsmom(core_rets, rf, allow_short=True, cost_bps=20.0)["returns"], 0.0075)
    lf_3 = simulate_tsmom(core_rets, rf, allow_short=False, cost_bps=3.0)
    lf_10 = simulate_tsmom(core_rets, rf, allow_short=False, cost_bps=10.0)

    spy_rets = core_rets["SPY"]

    slices = {
        "full_2008_2026": (eval_start, "2026-12-31"),
        "gfc_2008_2009": ("2008-03-03", "2009-03-09"),
        "chop_2011_2019": ("2011-01-03", "2019-12-31"),
        "covid_2020": ("2020-02-19", "2020-03-23"),
        "rate_shock_2022": ("2022-01-03", "2022-10-12"),
        "recent_2023_2026": ("2023-01-03", "2026-12-31"),
    }

    series_map = {
        "SPY_Buy_Hold": spy_rets,
        "TSMOM_LS_3bps": ls_3["returns"],
        "TSMOM_LS_10bps": ls_10["returns"],
        "TSMOM_LS_20bps_plus_75bpsTER": ls_20_drag,
        "TSMOM_LongFlat_3bps": lf_3["returns"],
        "TSMOM_LongFlat_10bps": lf_10["returns"],
    }

    table: dict[str, Any] = {}
    for name, s in series_map.items():
        full_s = s.loc[s.index >= eval_start]
        corr_spy = float(full_s.corr(spy_rets.loc[full_s.index]))
        table[name] = {
            "corr_to_spy": corr_spy,
            **{
                sl: slice_metrics(s, rf, d0, d1)
                for sl, (d0, d1) in slices.items()
            },
        }
        # Also record exact cumulative return during short crisis episodes
        for ep_name, (d0, d1) in (("gfc_cum", ("2008-03-03", "2009-03-09")), ("covid_cum", ("2020-02-19", "2020-03-23")), ("rate22_cum", ("2022-01-03", "2022-10-12"))):
            sub = s.loc[(s.index >= d0) & (s.index <= d1)]
            table[name][ep_name] = float(np.prod(1.0 + sub.to_numpy()) - 1.0) if len(sub) else None

    # Compare vs live DBMF ETF over 2019-05-09 .. 2026-12-01
    dbmf_px = px["DBMF"].dropna()
    dbmf_rets = dbmf_px.pct_change().dropna()
    overlap = dbmf_rets.index.intersection(ls_3["returns"].index).sort_values()
    dbmf_comp = {
        "window": f"{overlap[0]}..{overlap[-1]}",
        "DBMF_live": compute_perf_metrics(dbmf_rets.loc[overlap], rf.loc[overlap]),
        "TSMOM_LS_3bps": compute_perf_metrics(ls_3["returns"].loc[overlap], rf.loc[overlap]),
        "TSMOM_LS_20bps_75bpsTER": compute_perf_metrics(ls_20_drag.loc[overlap], rf.loc[overlap]),
        "TSMOM_LongFlat_3bps": compute_perf_metrics(lf_3["returns"].loc[overlap], rf.loc[overlap]),
        "SPY_Buy_Hold": compute_perf_metrics(spy_rets.loc[overlap], rf.loc[overlap]),
        "corr_tsmom_ls_to_dbmf": float(ls_3["returns"].loc[overlap].corr(dbmf_rets.loc[overlap])),
    }

    return {
        "eval_start": eval_start,
        "turnover_ls_ann": ls_3["turnover_ann"],
        "turnover_lf_ann": lf_3["turnover_ann"],
        "summary": table,
        "dbmf_overlap": dbmf_comp,
    }
