"""Diagnostics for Genesis v7: 50/50 v3+v7 Sleeve Combo, Track F per-leg costs, and append-only ledger."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v7.metrics import compute_sharpe
from v7.validation import ZERO_STD_EPS, atomic_write_text


def _series_cagr_and_dd(daily_rets: pd.Series) -> tuple[float, float]:
    arr = daily_rets.to_numpy(dtype=float)
    eq = np.cumprod(1.0 + arr)
    cagr = float(eq[-1] ** (252.0 / float(len(arr))) - 1.0)
    peaks = np.maximum(1.0, np.maximum.accumulate(eq))
    mdd = float(np.max((peaks - eq) / peaks))
    return cagr, mdd


def compute_v3_v7_combo(
    v3_daily_rets: pd.Series,
    v7_daily_rets: pd.Series,
    cash_daily_rets: pd.Series,
) -> dict[str, Any]:
    """Compute exact daily-rebalanced 50/50 portfolio complementarity of Sleeve 1 (v3) + Sleeve 2 (v7)."""
    if list(v3_daily_rets.index) != list(v7_daily_rets.index) or list(v3_daily_rets.index) != list(cash_daily_rets.index):
        raise ValueError("v3, v7, and cash return series must be aligned 1-to-1")
    a = v3_daily_rets.to_numpy(dtype=float)
    b = v7_daily_rets.to_numpy(dtype=float)
    c = cash_daily_rets.to_numpy(dtype=float)
    if len(a) < 5:
        raise ValueError("Insufficient overlap observations for v3+v7 combo")

    corr_val = float(np.corrcoef(a, b)[0, 1]) if (np.std(a, ddof=1) > ZERO_STD_EPS and np.std(b, ddof=1) > ZERO_STD_EPS) else 0.0
    combo_r = pd.Series(0.5 * a + 0.5 * b, index=v3_daily_rets.index, name="combo_50_50")

    v3_cagr, v3_dd = _series_cagr_and_dd(v3_daily_rets)
    v7_cagr, v7_dd = _series_cagr_and_dd(v7_daily_rets)
    combo_cagr, combo_dd = _series_cagr_and_dd(combo_r)

    v3_ex_sr = compute_sharpe(pd.Series(a - c, index=v3_daily_rets.index))
    v7_ex_sr = compute_sharpe(pd.Series(b - c, index=v3_daily_rets.index))
    combo_ex_sr = compute_sharpe(pd.Series(combo_r.to_numpy(dtype=float) - c, index=v3_daily_rets.index))
    combo_vol = float(np.std(combo_r.to_numpy(dtype=float), ddof=1) * math.sqrt(252.0))

    return {
        "overlap_days": len(a),
        "first_date": str(v3_daily_rets.index[0]),
        "last_date": str(v3_daily_rets.index[-1]),
        "daily_return_corr_to_v3": corr_val,
        "v3_overlap_cagr": v3_cagr,
        "v3_overlap_max_dd": v3_dd,
        "v3_overlap_excess_sr": v3_ex_sr,
        "v7_overlap_cagr": v7_cagr,
        "v7_overlap_max_dd": v7_dd,
        "v7_overlap_excess_sr": v7_ex_sr,
        "combo_cagr": combo_cagr,
        "combo_max_dd": combo_dd,
        "combo_ann_vol": combo_vol,
        "combo_excess_sr": combo_ex_sr,
        "combo_calmar": 0.0 if combo_dd <= ZERO_STD_EPS else combo_cagr / combo_dd,
    }


def compute_track_f_multi_asset_table(
    ledger: pd.DataFrame,
    cash_ticker: str = "SHV",
    nav_levels: tuple[int, ...] = (200, 1000, 10000, 25000, 60000),
) -> list[dict[str, Any]]:
    """Compute empirical multi-asset Track F cost & PH-resident WHT drag table using actual traded legs."""
    n_days = len(ledger)
    years = float(n_days) / 252.0
    if years <= 0.0:
        raise ValueError("Ledger must contain >= 1 trading day")

    tn = ledger["traded_notional"].to_numpy(dtype=float)
    eq = ledger["open_pre_equity"].to_numpy(dtype=float)
    norm_shifts = tn / eq
    legs_arr = ledger["traded_legs"].to_numpy(dtype=int)

    # Exclude day-0 initial build from ongoing annual leg rate; ann_turnover matches portfolio_engine
    ongoing_legs = int(np.sum(legs_arr[1:]))
    legs_per_yr = float(ongoing_legs) / years
    ann_turnover = float(np.sum(norm_shifts)) / years

    w_cash_mean = float(ledger[f"close_w_{cash_ticker}"].mean())
    w_risky_mean = max(0.0, 1.0 - w_cash_mean)

    # Conservative multi-asset blended yields (2025-2026 baseline): risky blended div/coupon ~2.6%, SHV ~4.0%
    y_risky_non_qii = 0.026
    y_cash = 0.040
    wht_us_qii0 = 0.25 * (w_risky_mean * y_risky_non_qii)
    wht_us_no_qii = 0.25 * (w_risky_mean * y_risky_non_qii + w_cash_mean * y_cash)
    wht_ucits = 0.15 * (0.25 * w_risky_mean * 0.020)  # only US equity dividend slice taxed 15% inside Ireland UCITS

    spread_us = 0.0002 * ann_turnover
    spread_ucits = 0.0004 * ann_turnover

    rows: list[dict[str, Any]] = []
    for nav in nav_levels:
        nav_f = float(nav)
        # Alpaca US: $0 commission, fractional down to $1
        alpaca_qii0 = (spread_us + wht_us_qii0) * 100.0
        alpaca_no_qii = (spread_us + wht_us_no_qii) * 100.0

        # IBKR Pro US Tiered: min($0.35, 1% of leg notional) per leg
        ibkr_us_comm_dollars = 0.0
        ibkr_lse_comm_dollars = 0.0
        for d_idx in range(1, n_days):
            k_legs = int(legs_arr[d_idx])
            if k_legs <= 0:
                continue
            avg_leg_usd = (norm_shifts[d_idx] * nav_f) / float(k_legs)
            ibkr_us_comm_dollars += k_legs * min(0.01 * avg_leg_usd, max(0.35, 0.00005 * avg_leg_usd))
            ibkr_lse_comm_dollars += k_legs * max(1.90, 0.0005 * avg_leg_usd)

        ibkr_us_comm_pct = (ibkr_us_comm_dollars / years / nav_f) * 100.0
        ibkr_lse_comm_pct = (ibkr_lse_comm_dollars / years / nav_f) * 100.0
        ibkr_us_total = ibkr_us_comm_pct + (spread_us + wht_us_qii0) * 100.0
        ibkr_lse_total = ibkr_lse_comm_pct + (spread_ucits + wht_ucits) * 100.0

        rows.append(
            {
                "nav_usd": nav,
                "traded_legs_per_yr": round(legs_per_yr, 2),
                "ann_turnover_pct": round(ann_turnover * 100.0, 2),
                "alpaca_us_total_drag_qii0_pct": round(alpaca_qii0, 3),
                "alpaca_us_total_drag_no_qii_pct": round(alpaca_no_qii, 3),
                "ibkr_us_total_drag_qii0_pct": round(ibkr_us_total, 3),
                "ibkr_lse_ucits_comm_pct": round(ibkr_lse_comm_pct, 3),
                "ibkr_lse_ucits_total_drag_pct": round(ibkr_lse_total, 3),
            }
        )
    return rows


def append_trial_ledger(ledger_path: Path | str, new_entry: dict[str, Any], allow_repeat: bool = False) -> int:
    p = Path(ledger_path)
    if not p.is_file():
        raise FileNotFoundError(f"TRIAL_LEDGER.json missing: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    entries = list(data.get("entries", []))
    gen = new_entry.get("generation")
    existing_idx = next((i for i, e in enumerate(entries) if e.get("generation") == gen), None)
    if existing_idx is not None:
        if not allow_repeat:
            raise RuntimeError(f"TRIAL_LEDGER.json already contains generation '{gen}'")
        entries[existing_idx] = new_entry
    else:
        entries.append(new_entry)
    data["entries"] = entries
    atomic_write_text(p, json.dumps(data, indent=2) + "\n")
    return sum(int(e.get("trial_count_added_to_M", 0)) for e in entries)
