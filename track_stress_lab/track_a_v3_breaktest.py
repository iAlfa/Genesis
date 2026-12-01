"""Track A Break-Test: Genesis v3 (SPY/SHY) vs. Static Mixes + UCITS (CSPX.L/IB01.L)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from track_stress_lab.common import apply_annual_drag, compute_perf_metrics, fetch_yahoo_closes, slice_metrics
from v3.benchmark import run_benchmark, solve_benchmark
from v3.data_loader import load_aligned_pair
from v3.metrics import (
    compute_annualized_turnover,
    compute_daily_returns,
    compute_shy_daily_returns_for_dates,
)
from v3.portfolio_engine import run_portfolio_engine
from v3.vol_signal import compute_vol_target_weights

# Non-US / Philippine W-8BEN US-ETF withholding estimate:
# ~1.5% SPY yield * 25% + ~3.5% SHY yield * 25% blended across 60/40 weights -> ~0.60%/yr drag.
# UCITS Irish-domiciled CSPX.L (~1.5% yield * 15% internal) + IB01.L (0% Treasury interest) -> ~0.15%/yr internal.
US_ETF_BLENDED_WHT_DRAG = 0.0060


def run_track_a_breaktest(repo_root: Path) -> dict[str, Any]:
    """Run frozen v3 break-test vs matched-DD/matched-vol static & UCITS mirror."""
    pair = load_aligned_pair("SPY", data_dir=repo_root / "v3/data")
    spy_df = pair["eq_adj"]
    shy_df = pair["shy_adj"]
    start_date = "2002-08-01"

    close_s = spy_df.set_index("date")["close"].astype(float)
    w_df = compute_vol_target_weights(close_s, target_vol=0.08, window=40)
    target_weights = w_df["target_eq_weight"].dropna()

    v3_ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        target_eq_weights=target_weights,
        start_date=start_date,
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        fill_delay=1,
    )
    v3_rets = compute_daily_returns(v3_ledger)
    shy_rets = compute_shy_daily_returns_for_dates(shy_df, v3_rets.index)
    v3_dd = float(compute_perf_metrics(v3_rets, shy_rets)["max_dd"])

    matched_dd = solve_benchmark(spy_df, shy_df, start_date=start_date, target_max_dd=v3_dd, cost_rate=0.0003)
    matched_dd_rets = compute_daily_returns(matched_dd["ledger"])

    # Matched realized-vol static (~45% SPY / 55% SHY matches v3's ~8.53% ann vol)
    static_45_55 = run_benchmark(spy_df, shy_df, eq_weight=0.45, start_date=start_date, cost_rate=0.0003)
    static_45_rets = compute_daily_returns(static_45_55)

    static_60_40 = run_benchmark(spy_df, shy_df, eq_weight=0.60, start_date=start_date, cost_rate=0.0003)
    static_60_rets = compute_daily_returns(static_60_40)

    bh_100 = run_benchmark(spy_df, shy_df, eq_weight=1.0, start_date=start_date, cost_rate=0.0003)
    bh_rets = compute_daily_returns(bh_100)

    slices = {
        "full_2002_2026": ("2002-08-01", "2026-11-05"),
        "gfc_era_2002_2009": ("2002-08-01", "2009-12-31"),
        "post_gfc_2010_2026": ("2010-01-04", "2026-11-05"),
        "modern_2020_2026": ("2020-01-02", "2026-11-05"),
    }

    series_map = {
        "v3_8pct_rms40": v3_rets,
        "v3_after_25pct_us_wht": apply_annual_drag(v3_rets, US_ETF_BLENDED_WHT_DRAG),
        f"static_matched_dd_{matched_dd['eq_weight']*100:.1f}pct": matched_dd_rets,
        "static_matched_vol_45_55": static_45_rets,
        "static_60_40": static_60_rets,
        "spy_buy_and_hold": bh_rets,
    }

    us_results: dict[str, dict[str, Any]] = {}
    for name, s in series_map.items():
        us_results[name] = {
            sl_name: slice_metrics(s, shy_rets, d0, d1) for sl_name, (d0, d1) in slices.items()
        }

    # UCITS Mirror (CSPX.L + IB01.L, 2019-02-20 .. 2026-12-01, LSE trading calendar)
    ucits_px = fetch_yahoo_closes(["CSPX.L", "IB01.L"], "2019-02-20", repo_root / "track_stress_lab/data/yf_ucits.csv")
    ucits_px = ucits_px.dropna()
    cspx_c = ucits_px["CSPX.L"].pct_change().dropna()
    ib01_c = ucits_px["IB01.L"].pct_change().dropna()

    # Causal v3-style RMS-40 vol targeting on UCITS close-to-close (5pp buffer, 5 bps LSE cost)
    dates_u = list(cspx_c.index)
    r_eq = cspx_c.to_numpy(dtype=float)
    r_cash = ib01_c.to_numpy(dtype=float)
    w_cur = 0.0
    u_rets = np.empty(len(dates_u), dtype=float)
    for t in range(len(dates_u)):
        if t < 40:
            w_tgt = 0.0
        else:
            rms = float(np.sqrt(np.mean(r_eq[t - 40 : t] ** 2)) * np.sqrt(252.0))
            w_tgt = min(1.0, 0.08 / rms) if rms > 1e-12 else 1.0
        cost = 0.0
        if abs(w_tgt - w_cur) > 0.05 + 1e-12:
            cost = abs(w_tgt - w_cur) * 0.0005  # 5 bps LSE spread+commission stress
            w_cur = w_tgt
        r_p = w_cur * r_eq[t] + (1.0 - w_cur) * r_cash[t] - cost
        u_rets[t] = r_p
        # drift EOD
        w_cur = (w_cur * (1.0 + r_eq[t])) / (1.0 + w_cur * r_eq[t] + (1.0 - w_cur) * r_cash[t])

    u_v3 = pd.Series(u_rets[40:], index=dates_u[40:], name="ucits_v3")
    u_cash = pd.Series(r_cash[40:], index=dates_u[40:], name="ib01")
    u_45_55 = pd.Series(0.45 * r_eq[40:] + 0.55 * r_cash[40:], index=dates_u[40:], name="ucits_45_55")
    u_60_40 = pd.Series(0.60 * r_eq[40:] + 0.40 * r_cash[40:], index=dates_u[40:], name="ucits_60_40")
    u_cspx = pd.Series(r_eq[40:], index=dates_u[40:], name="cspx_bh")

    ucits_results = {
        "window": f"{dates_u[40]}..{dates_u[-1]}",
        "ucits_v3_8pct_rms40_5bps": compute_perf_metrics(u_v3, u_cash),
        "ucits_static_45_55": compute_perf_metrics(u_45_55, u_cash),
        "ucits_static_60_40": compute_perf_metrics(u_60_40, u_cash),
        "ucits_cspx_bh": compute_perf_metrics(u_cspx, u_cash),
    }

    return {
        "v3_turnover_ann": float(compute_annualized_turnover(v3_ledger)),
        "matched_dd_weight": float(matched_dd["eq_weight"]),
        "us_spy_shy": us_results,
        "ucits_cspx_ib01": ucits_results,
    }
