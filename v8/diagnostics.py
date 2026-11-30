"""Diagnostics for Genesis v8: 50/50 v3+v8 combo, sub-periods, LOCO, and Track F real-world costs."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v8.metrics import compute_core_metrics
from v8.validation import ZERO_STD_EPS

SUBPERIODS: dict[str, tuple[str, str]] = {
    "gfc_2008_2009": ("2008-05-01", "2009-12-31"),
    "zirp_2011_2017": ("2011-01-03", "2017-12-29"),
    "covid_2020": ("2020-01-02", "2020-12-31"),
    "rate_shock_2022_2026": ("2022-01-03", "2026-11-27"),
}
LOCO_EXCLUSIONS: dict[str, tuple[str, str]] = {
    "ex_gfc_2008_2009": ("2008-05-01", "2009-12-31"),
    "ex_covid_2020": ("2020-01-02", "2020-12-31"),
    "ex_rate_shock_2022": ("2022-01-03", "2022-12-30"),
}


def compute_combo_v3_v8(
    v3_eq: pd.Series,
    v8_eq: pd.Series,
    cash_close: pd.Series,
) -> dict[str, Any]:
    """Compute daily-rebalanced 50/50 (v3 + v8) hedge-fund sleeve combination over exact date overlap."""
    idx = v3_eq.index.intersection(v8_eq.index).intersection(cash_close.index)
    if len(idx) < 20:
        raise ValueError(f"Insufficient overlap for v3+v8 combo: {len(idx)}")
    e3 = v3_eq.loc[idx] / float(v3_eq.loc[idx].iloc[0])
    e8 = v8_eq.loc[idx] / float(v8_eq.loc[idx].iloc[0])
    cc = cash_close.loc[idx]

    r3 = e3.pct_change().dropna().to_numpy(dtype=float)
    r8 = e8.pct_change().dropna().to_numpy(dtype=float)
    s3, s8 = float(np.std(r3, ddof=1)), float(np.std(r8, ddof=1))
    corr = float(np.corrcoef(r3, r8)[0, 1]) if (s3 > ZERO_STD_EPS and s8 > ZERO_STD_EPS) else 0.0

    r_combo = 0.5 * r3 + 0.5 * r8
    combo_vals = np.empty(len(idx), dtype=float)
    combo_vals[0] = 1.0
    combo_vals[1:] = np.cumprod(1.0 + r_combo)
    e_combo = pd.Series(combo_vals, index=idx, name="combo_equity")

    m3 = compute_core_metrics(e3, cc)
    m8 = compute_core_metrics(e8, cc)
    mc = compute_core_metrics(e_combo, cc)
    return {
        "overlap_start": str(idx[0]),
        "overlap_end": str(idx[-1]),
        "overlap_days": len(idx),
        "daily_corr": corr,
        "v3_cagr": m3["cagr"],
        "v3_max_dd": m3["max_dd"],
        "v3_excess_sr": m3["excess_sr"],
        "v8_cagr": m8["cagr"],
        "v8_max_dd": m8["max_dd"],
        "v8_excess_sr": m8["excess_sr"],
        "combo_cagr": mc["cagr"],
        "combo_max_dd": mc["max_dd"],
        "combo_excess_sr": mc["excess_sr"],
    }


def _slice_stats(strat_eq: pd.Series, bench_eq: pd.Series, cash_close: pd.Series, mask: np.ndarray) -> dict[str, Any] | None:
    if int(np.sum(mask)) < 20:
        return None
    s_sub = strat_eq.iloc[mask]
    b_sub = bench_eq.iloc[mask]
    c_sub = cash_close.loc[s_sub.index]
    ms = compute_core_metrics(s_sub, c_sub, initial_equity=None)
    mb = compute_core_metrics(b_sub, c_sub, initial_equity=None)
    return {
        "days": len(s_sub),
        "strat_cagr": ms["cagr"],
        "bench_cagr": mb["cagr"],
        "gap_pp": (mb["cagr"] - ms["cagr"]) * 100.0,
        "strat_max_dd": ms["max_dd"],
        "bench_max_dd": mb["max_dd"],
        "strat_excess_sr": ms["excess_sr"],
        "bench_excess_sr": mb["excess_sr"],
    }


def compute_subperiod_and_loco(
    strat_eq: pd.Series,
    bench_eq: pd.Series,
    cash_close: pd.Series,
) -> tuple[dict[str, Any], dict[str, Any]]:
    dates = strat_eq.index.astype(str).to_numpy()
    sub_out: dict[str, Any] = {}
    for name, (d0, d1) in SUBPERIODS.items():
        st = _slice_stats(strat_eq, bench_eq, cash_close, (dates >= d0) & (dates <= d1))
        if st is not None:
            sub_out[name] = st

    loco_out: dict[str, Any] = {}
    for name, (d0, d1) in LOCO_EXCLUSIONS.items():
        # Stitch daily returns excluding crisis window [d0..d1] so excluded shock does not distort compounding
        keep_mask = ~((dates >= d0) & (dates <= d1))
        if int(np.sum(keep_mask)) < 40:
            continue
        r_s = strat_eq.pct_change().fillna(0.0).to_numpy(dtype=float)[keep_mask]
        r_b = bench_eq.pct_change().fillna(0.0).to_numpy(dtype=float)[keep_mask]
        r_c = cash_close.loc[strat_eq.index].pct_change().fillna(0.0).to_numpy(dtype=float)[keep_mask]
        keep_idx = strat_eq.index[keep_mask]
        s_stitched = pd.Series(np.cumprod(1.0 + np.concatenate([[0.0], r_s[1:]])), index=keep_idx)
        b_stitched = pd.Series(np.cumprod(1.0 + np.concatenate([[0.0], r_b[1:]])), index=keep_idx)
        c_stitched = pd.Series(100.0 * np.cumprod(1.0 + np.concatenate([[0.0], r_c[1:]])), index=keep_idx)
        ms = compute_core_metrics(s_stitched, c_stitched)
        mb = compute_core_metrics(b_stitched, c_stitched)
        loco_out[name] = {
            "days": len(keep_idx),
            "strat_cagr": ms["cagr"],
            "bench_cagr": mb["cagr"],
            "gap_pp": (mb["cagr"] - ms["cagr"]) * 100.0,
            "strat_max_dd": ms["max_dd"],
            "bench_max_dd": mb["max_dd"],
            "strat_excess_sr": ms["excess_sr"],
            "bench_excess_sr": mb["excess_sr"],
        }
    return sub_out, loco_out


def compute_track_f_cost_table(
    ann_turnover: float,
    traded_legs_per_yr: float,
    nav_grid: tuple[int, ...] = (200, 1000, 10000, 25000, 60000),
) -> list[dict[str, float]]:
    """Empirical Track F broker commission, spread, and Philippine-resident WHT drag table across NAVs.

    Assumptions (consistent with v5-v7 Track F dossier):
    - US blended multi-asset ETF spread/slippage = 3 bps per side (0.0003 * two-way turnover).
    - PH-resident US ETF dividend WHT (25% treaty): ~0.399%/yr with QII=0% on bond/cash ETFs, ~0.717%/yr without QII.
    - IBKR Pro US tiered/fixed proxy: max($0.35, 0.0005 * trade_val) per leg at small NAVs, min $1.00 fixed cap proxy.
    - IBKR LSE UCITS (100% USD Accumulating Irish ETFs): 0% PH dividend WHT drag; spread/slippage ~5 bps/side;
      commission = max($1.90, 0.0005 * avg_trade_notional) per leg.
    """
    rows: list[dict[str, float]] = []
    spread_us_pct = ann_turnover * 0.0003 * 100.0
    wht_qii0_pct = 0.399
    wht_no_qii_pct = 0.717
    spread_ucits_pct = ann_turnover * 0.0005 * 100.0

    for nav in nav_grid:
        avg_leg_usd = (ann_turnover * nav / traded_legs_per_yr) if traded_legs_per_yr > ZERO_STD_EPS else 0.0
        # IBKR Pro US proxy ($0.35 tiered minimum per leg, capped at 1% trade value -> conservative $0.35/$1.00 blend)
        ibkr_us_leg_fee = min(0.01 * avg_leg_usd, max(0.35, 0.0005 * avg_leg_usd)) if nav <= 500 else max(0.35, 0.0005 * avg_leg_usd)
        ibkr_us_comm_pct = (traded_legs_per_yr * ibkr_us_leg_fee / float(nav)) * 100.0

        ucits_leg_fee = max(1.90, 0.0005 * avg_leg_usd)
        ucits_comm_pct = (traded_legs_per_yr * ucits_leg_fee / float(nav)) * 100.0
        ucits_total_pct = ucits_comm_pct + spread_ucits_pct + 0.095  # +9.5 bps avg UCITS TER delta vs US ETFs

        rows.append(
            {
                "nav_usd": nav,
                "traded_legs_per_yr": round(traded_legs_per_yr, 2),
                "ann_turnover_pct": round(ann_turnover * 100.0, 2),
                "alpaca_us_total_drag_qii0_pct": round(spread_us_pct + wht_qii0_pct, 3),
                "alpaca_us_total_drag_no_qii_pct": round(spread_us_pct + wht_no_qii_pct, 3),
                "ibkr_us_total_drag_qii0_pct": round(spread_us_pct + wht_qii0_pct + ibkr_us_comm_pct, 3),
                "ibkr_lse_ucits_comm_pct": round(ucits_comm_pct, 3),
                "ibkr_lse_ucits_total_drag_pct": round(ucits_total_pct, 3),
            }
        )
    return rows


def compute_grid_avg_corr(equity_series_list: list[pd.Series]) -> float:
    if len(equity_series_list) < 2:
        return 0.0
    mat = np.column_stack([s.pct_change().dropna().to_numpy(dtype=float) for s in equity_series_list])
    cm = np.corrcoef(mat, rowvar=False)
    k = cm.shape[0]
    vals = [float(cm[i, j]) for i in range(k) for j in range(i + 1, k) if math.isfinite(float(cm[i, j]))]
    return float(np.mean(vals)) if vals else 0.0
