"""Single-shot frozen Gate 2 orchestrator for Genesis v9 (SPEC_v9.0.md, M = 152 -> 162)."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v9.benchmark import (
    compute_static_rp_weights,
    run_static_rp_benchmark,
    solve_dd_matched_alpha,
)
from v9.data_loader import load_basket, load_ticker_csv, ticker_to_filename
from v9.diagnostics import (
    compute_combo_v3_v9,
    compute_grid_avg_corr,
    compute_subperiod_and_loco,
    compute_track_f_cost_table,
)
from v9.episodes import analyze_top3_episodes
from v9.ewmac_signal import (
    CENTRE_SIGMA,
    CENTRE_SPEED,
    SIGMA_GRID,
    SPEED_TRIADS,
    compute_v9_target_weights,
)
from v9.fetch_data import (
    CASH_TICKER,
    OOS_V9_PILLAR_WEIGHTS,
    OOS_V9_TICKERS,
    PRIMARY_PILLAR_WEIGHTS,
    PRIMARY_TICKERS,
    SGOV_TICKER,
    UCITS_ALL_TICKERS,
    UCITS_CASH_TICKER,
    UCITS_PILLAR_WEIGHTS,
    UCITS_RISKY_TICKERS,
)
from v9.metrics import compute_core_metrics, compute_dsr_tiers, compute_jkm_cer
from v9.portfolio_engine import run_portfolio_engine
from v9.scorer import evaluate_v9_scorecard
from v9.v3_reference import (
    FROZEN_V3_SHY_SHA256,
    FROZEN_V3_SPY_SHA256,
    replay_frozen_v3_on_overlap,
)
from v9.validation import atomic_write_text, sanitize_json, sha256_file

ACTIVE_START_DEFAULT: str = "2008-05-01"
ACTIVE_END_DEFAULT: str = "2026-11-27"
UCITS_ACTIVE_START_DEFAULT: str = "2020-03-02"
UCITS_ACTIVE_END_DEFAULT: str = "2026-11-27"

TAU_NORM: float = 0.100
TOP_K_NORM: int = 2
MIN_TRADE: float = 0.01
CRASH_VALVE_THRESH: float = 0.25
TAU_CRASH: float = 0.40
TOP_K_CRASH: int = 6
BASE_COST_RATE: float = 0.0003


def _render_markdown_report(payload: dict[str, Any]) -> str:
    sc = payload["scorecard"]
    gates = sc["gates"]
    c5 = payload["c5_v3_combo"]
    c6 = payload["c6_oos_v9"]
    diag = payload["diagnostics"]
    ucits = diag["V9_D7_ucits_mirror"]

    lines = [
        "# Genesis v9 — Sleeve 2 Symmetric Boyd L1 Turnover-Budget Multi-Asset Trend Gate 2 Report",
        "",
        f"- **Spec:** `SPEC_v9.0.md` | **Global Verdict:** **`{sc['global_verdict']}`**",
        f"- **Active Window:** `{payload['active_start']}..{payload['active_end']}` (`{payload['active_days']}` trading days) | **Cumulative Trials:** `M = {payload['cumulative_M']}`",
        f"- **Manifest SHA-256:** `{payload['manifest_sha256']}`",
        "",
        "## 1. Binding 9-Gate Scorecard",
        "",
        "| Gate | Status | Key Readings |",
        "|---|---|---|",
    ]
    for gname, ginfo in gates.items():
        status = "PASS" if ginfo["passed"] else "FAIL"
        summary = ", ".join(f"{k}={v}" for k, v in ginfo.items() if k != "passed")
        lines.append(f"| `{gname}` | **{status}** | `{summary}` |")

    lines.extend(
        [
            "",
            "## 2. `PRIMARY` 3x3 Grid (`monthly_boyd_l1_topk`: `tau=0.10, K=2, min=1pp`; Crash Valve `derisk>=25% -> sell-only, K=6, tau=0.40`)",
            "",
            "| Variant | CAGR | Max DD | Excess SR | Turnover/yr | Legs/yr | Crash Valve | alpha* | Bench CAGR | Gap (pp) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in payload["primary_grid"]:
        star = " **(Centre)**" if abs(r["sigma_target"] - CENTRE_SIGMA) < 1e-9 and r["speed_name"] == CENTRE_SPEED else ""
        gap_s = f"{r['cagr_gap_pp']:+.2f}" if r["bracket_ok"] else "OOB"
        bc_s = f"{r['bench_cagr']*100:.2f}%" if r["bracket_ok"] else "N/A"
        a_s = f"{r['alpha_star']:.3f}" if r["bracket_ok"] else "N/A"
        lines.append(
            f"| `{r['variant_id']}`{star} | {r['cagr']*100:.2f}% | {r['max_dd']*100:.2f}% | {r['excess_sr']:.3f} | "
            f"{r['annualized_turnover']*100:.2f}% | {r['traded_legs_per_yr']:.1f} | {r['crash_valve_count']} | {a_s} | {bc_s} | {gap_s} |"
        )

    ab_exact = diag["V9_D3_ablations"]["zero_cap_exact"]
    ab_plain = diag["V9_D3_ablations"]["plain_l1_no_valve"]
    tsh = diag["V9_D6_huang_tsh_cvol"]["tsh_static_rp"]
    cvol = diag["V9_D6_huang_tsh_cvol"]["cvol_8pct_no_trend"]
    c6_gap_str = f"{c6['cagr_gap_pp']:+.2f} pp" if c6["bracket_ok"] else "OOB"

    lines.extend(
        [
            "",
            "## 3. Sleeve Complementarity (`C5`), Sealed `OOS_V9_GLOBAL` (`C6`), UCITS Mirror (`V9-D7`), & Diagnostics",
            "",
            f"- **C5 `50/50` (`v3 + v9`):** Daily Corr `{c5['daily_corr']:.4f}` (`< 0.60`), Combo Excess SR `{c5['combo_excess_sr']:.3f}` vs `v3` `{c5['v3_excess_sr']:.3f}`, Combo Max DD `{c5['combo_max_dd']*100:.2f}%` vs `v3` `{c5['v3_max_dd']*100:.2f}%`.",
            f"- **C6 Sealed `OOS_V9_GLOBAL` (`12/12` untouched, `0/62` overlap):** CAGR `{c6['cagr']*100:.2f}%`, Max DD `{c6['max_dd']*100:.2f}%`, Excess SR `{c6['excess_sr']:.3f}`, Gap `{c6_gap_str}`, TO `{c6['annualized_turnover']*100:.2f}%/yr`, Legs `{c6['traded_legs_per_yr']:.1f}/yr`, Crash Valve `{c6['crash_valve_count']}x`.",
            f"- **V9-D7 `12`-ETF `100%` USD Acc LSE UCITS Mirror (`{ucits['window']}`, `5 bps`/side):** CAGR `{ucits['cagr']*100:.2f}%`, Max DD `{ucits['max_dd']*100:.2f}%`, Excess SR `{ucits['excess_sr']:.3f}`, TO `{ucits['annualized_turnover']*100:.2f}%/yr`, Legs `{ucits['traded_legs_per_yr']:.1f}/yr`, Crash Valve `{ucits['crash_valve_count']}x` (same-window US `PRIMARY` CAGR `{ucits['primary_same_window_cagr']*100:.2f}%`, DD `{ucits['primary_same_window_max_dd']*100:.2f}%`).",
            f"- **Ablations (`PRIMARY` Centre):** Zero-Cap Exact (`periodic_21d_exact`) CAGR `{ab_exact['cagr']*100:.2f}%` / DD `{ab_exact['max_dd']*100:.2f}%` / TO `{ab_exact['annualized_turnover']*100:.2f}%` / `{ab_exact['traded_legs_per_yr']:.1f}` legs/yr; Plain L1 No-Valve (`tau=0.115, K=2`) CAGR `{ab_plain['cagr']*100:.2f}%` / DD `{ab_plain['max_dd']*100:.2f}%` / TO `{ab_plain['annualized_turnover']*100:.2f}%` / `{ab_plain['traded_legs_per_yr']:.1f}` legs/yr.",
            f"- **Huang `TSH` / `CVOL` (Zero Trend, Blended 50/50 Vol):** `TSH` (100% Static RP) CAGR `{tsh['cagr']*100:.2f}%` / DD `{tsh['max_dd']*100:.2f}%` / SR `{tsh['excess_sr']:.3f}` / TO `{tsh['annualized_turnover']*100:.2f}%`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `{cvol['cagr']*100:.2f}%` / DD `{cvol['max_dd']*100:.2f}%` / SR `{cvol['excess_sr']:.3f}` / TO `{cvol['annualized_turnover']*100:.2f}%`.",
            f"- **DSR Excess (`M=10, 162`):** Ann SR `{diag['V9_D1_dsr_excess']['ann_sr']:.3f}`, Sampling-Floor DSR `(M=162)={diag['V9_D1_dsr_excess']['tiers']['sampling_floor_1_over_Tm1']['M=162']:.4f}`.",
            "",
            "## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag",
            "",
            "| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in diag["V9_D5_track_f_cost_table"]:
        lines.append(
            f"| \\${row['nav_usd']:,} | {row['traded_legs_per_yr']:.1f} | {row['alpaca_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['alpaca_us_total_drag_no_qii_pct']:.3f}% | {row['ibkr_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['ibkr_lse_ucits_comm_pct']:.3f}% | {row['ibkr_lse_ucits_total_drag_pct']:.3f}% |"
        )
    return "\n".join(lines) + "\n"


def run_v9_gate2(
    data_dir: Path = Path("v9/data"),
    integrity_path: Path = Path("v9/integrity_metrics.json"),
    results_dir: Path = Path("v9/results"),
    ledger_path: Path = Path("v9/TRIAL_LEDGER.json"),
    active_start: str = ACTIVE_START_DEFAULT,
    active_end: str = ACTIVE_END_DEFAULT,
    ucits_active_start: str = UCITS_ACTIVE_START_DEFAULT,
    ucits_active_end: str = UCITS_ACTIVE_END_DEFAULT,
) -> dict[str, Any]:
    if not integrity_path.is_file():
        raise FileNotFoundError(f"Gate 1B integrity report missing: {integrity_path}")
    integ = json.loads(integrity_path.read_text(encoding="utf-8"))
    if integ.get("all_checks_passed") is not True:
        raise ValueError("Gate 1B integrity report has all_checks_passed != True; refusing Gate 2 run")

    manifest_path = data_dir / "MANIFEST.json"
    manifest_sha = sha256_file(manifest_path)
    if integ.get("manifest_sha256") != manifest_sha:
        raise ValueError("MANIFEST.json SHA-256 does not match integrity_metrics.json")

    if not ledger_path.is_file():
        raise FileNotFoundError(f"TRIAL_LEDGER.json missing: {ledger_path}")
    ledger_data = json.loads(ledger_path.read_text(encoding="utf-8"))
    entries = ledger_data.get("entries")
    if not isinstance(entries, list):
        raise TypeError("TRIAL_LEDGER.json 'entries' must be a list")
    if any(e.get("generation") == "v9" or e.get("version") == "v9" for e in entries):
        raise ValueError("TRIAL_LEDGER.json already contains a v9 entry; refusing duplicate Gate 2 run")
    prev_m = sum(int(e["trial_count_added_to_M"]) for e in entries)
    if prev_m != 152:
        raise ValueError(f"Expected summed TRIAL_LEDGER.json M == 152 before v9, got {prev_m}")

    # Load verified baskets
    prim_frames = load_basket(data_dir, (*PRIMARY_TICKERS, CASH_TICKER), manifest_path=manifest_path)
    oos_frames = load_basket(data_dir, (*OOS_V9_TICKERS, CASH_TICKER), manifest_path=manifest_path)
    ucits_frames = load_basket(data_dir, UCITS_ALL_TICKERS, manifest_path=manifest_path, require_exact_dates=False)

    ref_spy_p = data_dir / "ref_spy_daily_adj.csv"
    ref_shy_p = data_dir / "ref_shy_daily_adj.csv"
    if sha256_file(ref_spy_p) != FROZEN_V3_SPY_SHA256 or sha256_file(ref_shy_p) != FROZEN_V3_SHY_SHA256:
        raise ValueError("Frozen v3 reference CSV SHA-256 mismatch")
    ref_spy_df = load_ticker_csv(ref_spy_p, manifest_path=manifest_path)
    ref_shy_df = load_ticker_csv(ref_shy_p, manifest_path=manifest_path)

    prim_dates = prim_frames[CASH_TICKER].index.astype(str).tolist()
    first_act_idx = next((i for i, d in enumerate(prim_dates) if d >= active_start), -1)
    if first_act_idx < 1:
        raise ValueError(f"active_start '{active_start}' has insufficient preceding history (idx={first_act_idx})")
    first_sig_date = prim_dates[first_act_idx - 1]
    shv_close = prim_frames[CASH_TICKER]["close"]

    # Static RP weights for PRIMARY (symmetric 50/50 blended vol)
    prim_rp_w = compute_static_rp_weights(
        prim_frames,
        PRIMARY_TICKERS,
        PRIMARY_PILLAR_WEIGHTS,
        first_signal_date=first_sig_date,
        use_blended_vol=True,
    )
    prim_static_100 = run_static_rp_benchmark(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        prim_rp_w,
        alpha=1.0,
        active_start=active_start,
        active_end=active_end,
        cost_rate=BASE_COST_RATE,
    )

    # 3x3 PRIMARY Grid
    grid_rows: list[dict[str, Any]] = []
    grid_equities: list[pd.Series] = []
    grid_excess_srs: list[float] = []
    centre_sig: dict[str, Any] = {}
    centre_res: dict[str, Any] = {}
    centre_bench: dict[str, Any] = {}

    for sig in SIGMA_GRID:
        for sp in SPEED_TRIADS:
            sig_out = compute_v9_target_weights(
                prim_frames,
                PRIMARY_TICKERS,
                CASH_TICKER,
                PRIMARY_PILLAR_WEIGHTS,
                sigma_target=sig,
                speed_name=sp,
                first_signal_date=first_sig_date,
                use_blended_vol=True,
            )
            eng = run_portfolio_engine(
                prim_frames,
                PRIMARY_TICKERS,
                CASH_TICKER,
                sig_out["target_weights"],
                active_start=active_start,
                active_end=active_end,
                mode="monthly_boyd_l1_topk",
                tau_norm=TAU_NORM,
                top_k_norm=TOP_K_NORM,
                min_trade=MIN_TRADE,
                crash_valve_thresh=CRASH_VALVE_THRESH,
                tau_crash=TAU_CRASH,
                top_k_crash=TOP_K_CRASH,
                rebalance_cycle=21,
                rebalance_offset=0,
                cost_rate=BASE_COST_RATE,
                fill_delay=1,
            )
            m = compute_core_metrics(eng["equity"], shv_close, eng["total_turnover"], eng["total_ongoing_legs"])
            bsol = solve_dd_matched_alpha(
                prim_frames,
                PRIMARY_TICKERS,
                CASH_TICKER,
                prim_rp_w,
                target_dd=m["max_dd"],
                active_start=active_start,
                active_end=active_end,
                tol=0.0001,
                cost_rate=BASE_COST_RATE,
                fill_delay=1,
            )
            gap_pp = (bsol["bench_cagr"] - m["cagr"]) * 100.0 if bsol["bracket_ok"] else float("nan")
            row = {
                "variant_id": f"v{int(sig*100)}_{sp}",
                "sigma_target": sig,
                "speed_name": sp,
                "cagr": m["cagr"],
                "max_dd": m["max_dd"],
                "ann_vol": m["ann_vol"],
                "excess_sr": m["excess_sr"],
                "calmar": m["calmar"],
                "annualized_turnover": m["annualized_turnover"],
                "traded_legs_per_yr": m["traded_legs_per_yr"],
                "crash_valve_count": eng["crash_valve_count"],
                "alpha_star": bsol["alpha_star"],
                "bracket_ok": bsol["bracket_ok"],
                "bench_status": bsol["status"],
                "bench_cagr": bsol["bench_cagr"],
                "bench_max_dd": bsol["bench_max_dd"],
                "cagr_gap_pp": gap_pp,
            }
            grid_rows.append(row)
            grid_equities.append(eng["equity"])
            grid_excess_srs.append(m["excess_sr"])
            if abs(sig - CENTRE_SIGMA) < 1e-9 and sp == CENTRE_SPEED:
                centre_sig, centre_res, centre_bench = sig_out, eng, bsol

    # C3: 21-offset sweep on PRIMARY Centre
    offset_cagrs: list[float] = []
    offset_dds: list[float] = []
    offset_rows: list[dict[str, float]] = []
    for off in range(21):
        oe = run_portfolio_engine(
            prim_frames,
            PRIMARY_TICKERS,
            CASH_TICKER,
            centre_sig["target_weights"],
            active_start=active_start,
            active_end=active_end,
            mode="monthly_boyd_l1_topk",
            tau_norm=TAU_NORM,
            top_k_norm=TOP_K_NORM,
            min_trade=MIN_TRADE,
            crash_valve_thresh=CRASH_VALVE_THRESH,
            tau_crash=TAU_CRASH,
            top_k_crash=TOP_K_CRASH,
            rebalance_cycle=21,
            rebalance_offset=off,
            cost_rate=BASE_COST_RATE,
            fill_delay=1,
        )
        om = compute_core_metrics(oe["equity"], shv_close, oe["total_turnover"], oe["total_ongoing_legs"])
        offset_cagrs.append(om["cagr"])
        offset_dds.append(om["max_dd"])
        offset_rows.append(
            {
                "offset": off,
                "cagr": om["cagr"],
                "max_dd": om["max_dd"],
                "annualized_turnover": om["annualized_turnover"],
                "traded_legs_per_yr": om["traded_legs_per_yr"],
                "crash_valve_count": oe["crash_valve_count"],
            }
        )
    offset_sweep = {
        "median_max_dd": float(np.median(offset_dds)),
        "cagr_iqr_pp": float((np.quantile(offset_cagrs, 0.75) - np.quantile(offset_cagrs, 0.25)) * 100.0),
        "median_cagr": float(np.median(offset_cagrs)),
        "min_cagr": float(np.min(offset_cagrs)),
        "max_cagr": float(np.max(offset_cagrs)),
        "offsets": offset_rows,
    }

    # C4a (T+2 open fill, 3 bps) & C4b (T+1 open fill, 6 bps) against FIXED base alpha*
    c4a_eng = run_portfolio_engine(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        centre_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=2,
    )
    c4a_m = compute_core_metrics(c4a_eng["equity"], shv_close, c4a_eng["total_turnover"], c4a_eng["total_ongoing_legs"])
    c4a_out = {
        "cagr": c4a_m["cagr"],
        "max_dd": c4a_m["max_dd"],
        "bracket_ok": centre_bench["bracket_ok"] is True,
        "cagr_gap_pp": (centre_bench["bench_cagr"] - c4a_m["cagr"]) * 100.0 if centre_bench["bracket_ok"] else float("nan"),
    }

    c4b_eng = run_portfolio_engine(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        centre_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=0.0006,
        fill_delay=1,
    )
    c4b_m = compute_core_metrics(c4b_eng["equity"], shv_close, c4b_eng["total_turnover"], c4b_eng["total_ongoing_legs"])
    c4b_out = {
        "cagr": c4b_m["cagr"],
        "max_dd": c4b_m["max_dd"],
        "bracket_ok": centre_bench["bracket_ok"] is True,
        "cagr_gap_pp": (centre_bench["bench_cagr"] - c4b_m["cagr"]) * 100.0 if centre_bench["bracket_ok"] else float("nan"),
    }

    # C5: 50/50 Sleeve Complementarity vs frozen v3
    ov_dates = centre_res["equity"].index.intersection(ref_spy_df.index).intersection(ref_shy_df.index)
    v3_replay = replay_frozen_v3_on_overlap(ref_spy_df, ref_shy_df, overlap_dates=ov_dates)
    c5_out = compute_combo_v3_v9(v3_replay["equity"], centre_res["equity"], shv_close)

    # C6: Single-Shot Sealed 12/12 Untouched OOS_V9_GLOBAL (Centre ONLY)
    oos_sig = compute_v9_target_weights(
        oos_frames,
        OOS_V9_TICKERS,
        CASH_TICKER,
        OOS_V9_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA,
        speed_name=CENTRE_SPEED,
        first_signal_date=first_sig_date,
        use_blended_vol=True,
    )
    oos_eng = run_portfolio_engine(
        oos_frames,
        OOS_V9_TICKERS,
        CASH_TICKER,
        oos_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    oos_m = compute_core_metrics(oos_eng["equity"], oos_frames[CASH_TICKER]["close"], oos_eng["total_turnover"], oos_eng["total_ongoing_legs"])
    oos_rp_w = compute_static_rp_weights(
        oos_frames,
        OOS_V9_TICKERS,
        OOS_V9_PILLAR_WEIGHTS,
        first_signal_date=first_sig_date,
        use_blended_vol=True,
    )
    oos_static_100 = run_static_rp_benchmark(
        oos_frames,
        OOS_V9_TICKERS,
        CASH_TICKER,
        oos_rp_w,
        alpha=1.0,
        active_start=active_start,
        active_end=active_end,
        cost_rate=BASE_COST_RATE,
    )
    oos_bench = solve_dd_matched_alpha(
        oos_frames,
        OOS_V9_TICKERS,
        CASH_TICKER,
        oos_rp_w,
        target_dd=oos_m["max_dd"],
        active_start=active_start,
        active_end=active_end,
        tol=0.0001,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    c6_out = {
        "cagr": oos_m["cagr"],
        "max_dd": oos_m["max_dd"],
        "ann_vol": oos_m["ann_vol"],
        "excess_sr": oos_m["excess_sr"],
        "annualized_turnover": oos_m["annualized_turnover"],
        "traded_legs_per_yr": oos_m["traded_legs_per_yr"],
        "crash_valve_count": oos_eng["crash_valve_count"],
        "alpha_star": oos_bench["alpha_star"],
        "bracket_ok": oos_bench["bracket_ok"],
        "bench_cagr": oos_bench["bench_cagr"],
        "bench_max_dd": oos_bench["bench_max_dd"],
        "cagr_gap_pp": (oos_bench["bench_cagr"] - oos_m["cagr"]) * 100.0 if oos_bench["bracket_ok"] else float("nan"),
    }

    # 4-series Top-3 (+#4) Episodes & Tie Tripwire
    ep_prim_own = analyze_top3_episodes(centre_res["equity"])
    ep_prim_static = analyze_top3_episodes(prim_static_100["equity"])
    ep_oos_own = analyze_top3_episodes(oos_eng["equity"])
    ep_oos_static = analyze_top3_episodes(oos_static_100["equity"])
    tripwire_statuses = {
        "primary_own": ep_prim_own["tripwire_status"],
        "primary_static": ep_prim_static["tripwire_status"],
        "oos_own": ep_oos_own["tripwire_status"],
        "oos_static": ep_oos_static["tripwire_status"],
    }

    scorecard = evaluate_v9_scorecard(
        primary_grid=grid_rows,
        offset_sweep=offset_sweep,
        c4a_late_fill=c4a_out,
        c4b_doubled_cost=c4b_out,
        c5_v3_combo=c5_out,
        c6_oos_v9=c6_out,
        tripwire_statuses=tripwire_statuses,
    )

    # Non-binding diagnostics (V9-D1..V9-D7)
    centre_row = next(r for r in grid_rows if abs(r["sigma_target"] - CENTRE_SIGMA) < 1e-9 and r["speed_name"] == CENTRE_SPEED)
    rho_hat = compute_grid_avg_corr(grid_equities)
    ex_ret_centre = centre_res["equity"].pct_change().dropna().to_numpy(dtype=float) - shv_close.loc[centre_res["equity"].index].pct_change().dropna().to_numpy(dtype=float)
    dsr_excess = compute_dsr_tiers(ex_ret_centre, grid_excess_srs, m_trials=(10, 162), rho_hat=rho_hat)

    jkm_prim = compute_jkm_cer(centre_res["equity"], centre_bench["bench_equity"], shv_close) if centre_bench["bracket_ok"] else None
    jkm_oos = compute_jkm_cer(oos_eng["equity"], oos_bench["bench_equity"], oos_frames[CASH_TICKER]["close"]) if oos_bench["bracket_ok"] else None
    sub_diag, loco_diag = compute_subperiod_and_loco(centre_res["equity"], centre_bench["bench_equity"], shv_close) if centre_bench["bracket_ok"] else ({}, {})

    # Ablations (V9-DEC-8): (a) zero_cap_exact, (b) plain_l1_no_valve (tau=0.115, K=2, crash_valve_thresh=None)
    ab_exact_eng = run_portfolio_engine(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        centre_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="periodic_21d_exact",
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    ab_exact_m = compute_core_metrics(ab_exact_eng["equity"], shv_close, ab_exact_eng["total_turnover"], ab_exact_eng["total_ongoing_legs"])

    ab_plain_eng = run_portfolio_engine(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        centre_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="monthly_boyd_l1_topk",
        tau_norm=0.115,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=None,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    ab_plain_m = compute_core_metrics(ab_plain_eng["equity"], shv_close, ab_plain_eng["total_turnover"], ab_plain_eng["total_ongoing_legs"])

    # Huang TSH / CVOL (zero trend, f===1, matching symmetric 50/50 blended vol)
    tsh_m = compute_core_metrics(prim_static_100["equity"], shv_close, prim_static_100["total_turnover"], prim_static_100["total_ongoing_legs"])
    cvol_sig = compute_v9_target_weights(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        PRIMARY_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA,
        speed_name=CENTRE_SPEED,
        first_signal_date=first_sig_date,
        use_blended_vol=True,
        constant_forecast_one=True,
    )
    cvol_eng = run_portfolio_engine(
        prim_frames,
        PRIMARY_TICKERS,
        CASH_TICKER,
        cvol_sig["target_weights"],
        active_start=active_start,
        active_end=active_end,
        mode="periodic_21d_exact",
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    cvol_m = compute_core_metrics(cvol_eng["equity"], shv_close, cvol_eng["total_turnover"], cvol_eng["total_ongoing_legs"])

    # SGOV post-2020 cash parity
    sgov_df = load_ticker_csv(data_dir / ticker_to_filename(SGOV_TICKER), manifest_path=manifest_path)
    sgov_common = prim_frames[CASH_TICKER].index.intersection(sgov_df.index)
    sgov_frames = {t: prim_frames[t].loc[sgov_common] for t in PRIMARY_TICKERS}
    sgov_frames[SGOV_TICKER] = sgov_df.loc[sgov_common]
    sgov_tw = centre_sig["target_weights"].loc[sgov_common].rename(columns={CASH_TICKER: SGOV_TICKER})
    sgov_start_act = str(sgov_common[1])
    sgov_end_act = str(sgov_common[-1])
    sgov_eng = run_portfolio_engine(
        sgov_frames,
        PRIMARY_TICKERS,
        SGOV_TICKER,
        sgov_tw,
        active_start=sgov_start_act,
        active_end=sgov_end_act,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    shv_sub_eng = run_portfolio_engine(
        {t: prim_frames[t].loc[sgov_common] for t in (*PRIMARY_TICKERS, CASH_TICKER)},
        PRIMARY_TICKERS,
        CASH_TICKER,
        centre_sig["target_weights"].loc[sgov_common],
        active_start=sgov_start_act,
        active_end=sgov_end_act,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    sgov_m = compute_core_metrics(sgov_eng["equity"], sgov_df.loc[sgov_common, "close"], sgov_eng["total_turnover"], sgov_eng["total_ongoing_legs"])
    shv_sub_m = compute_core_metrics(shv_sub_eng["equity"], shv_close.loc[sgov_common], shv_sub_eng["total_turnover"], shv_sub_eng["total_ongoing_legs"])

    # V9-D7: 12-ETF 100% USD Accumulating LSE UCITS Multi-Asset Mirror (non-binding)
    u_dates = ucits_frames[UCITS_CASH_TICKER].index.astype(str).tolist()
    u_first_act_idx = next((i for i, d in enumerate(u_dates) if d >= ucits_active_start), -1)
    if u_first_act_idx < 1:
        raise ValueError(f"ucits_active_start '{ucits_active_start}' has insufficient preceding history (idx={u_first_act_idx})")
    u_sig = compute_v9_target_weights(
        ucits_frames,
        UCITS_RISKY_TICKERS,
        UCITS_CASH_TICKER,
        UCITS_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA,
        speed_name=CENTRE_SPEED,
        first_signal_date=u_dates[u_first_act_idx - 1],
        use_blended_vol=True,
    )
    u_eng = run_portfolio_engine(
        ucits_frames,
        UCITS_RISKY_TICKERS,
        UCITS_CASH_TICKER,
        u_sig["target_weights"],
        active_start=ucits_active_start,
        active_end=ucits_active_end,
        mode="monthly_boyd_l1_topk",
        tau_norm=TAU_NORM,
        top_k_norm=TOP_K_NORM,
        min_trade=MIN_TRADE,
        crash_valve_thresh=CRASH_VALVE_THRESH,
        tau_crash=TAU_CRASH,
        top_k_crash=TOP_K_CRASH,
        rebalance_cycle=21,
        rebalance_offset=0,
        cost_rate=0.0005,
        fill_delay=1,
    )
    u_m = compute_core_metrics(u_eng["equity"], ucits_frames[UCITS_CASH_TICKER]["close"], u_eng["total_turnover"], u_eng["total_ongoing_legs"])
    p_u_mask = (centre_res["equity"].index >= ucits_active_start) & (centre_res["equity"].index <= ucits_active_end)
    if int(np.sum(p_u_mask)) >= 20:
        p_same_eq = centre_res["equity"].iloc[p_u_mask]
        p_same_m = compute_core_metrics(p_same_eq, shv_close.loc[p_same_eq.index], initial_equity=None)
    else:
        p_same_m = {"cagr": float("nan"), "max_dd": float("nan")}

    track_f = compute_track_f_cost_table(centre_row["annualized_turnover"], centre_row["traded_legs_per_yr"])

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v9.0.md",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "manifest_sha256": manifest_sha,
        "active_start": active_start,
        "active_end": active_end,
        "active_days": len(centre_res["equity"]),
        "cumulative_M": prev_m + 10,
        "scorecard": scorecard,
        "primary_grid": grid_rows,
        "c4a_late_fill": c4a_out,
        "c4b_doubled_cost": c4b_out,
        "c5_v3_combo": c5_out,
        "c6_oos_v9": c6_out,
        "diagnostics": {
            "V9_D1_dsr_excess": dsr_excess,
            "V9_D2_statistical_tests": {"primary_vs_matched_bench": jkm_prim, "oos_vs_matched_bench": jkm_oos},
            "V9_D3_21_offset_sweep": offset_sweep,
            "V9_D3_ablations": {
                "zero_cap_exact": ab_exact_m,
                "plain_l1_no_valve": ab_plain_m,
            },
            "V9_D4_subperiods_vs_matched_bench": sub_diag,
            "V9_D4_loco_vs_matched_bench": loco_diag,
            "V9_D4_episodes": {
                "primary_own": ep_prim_own,
                "primary_static": ep_prim_static,
                "oos_own": ep_oos_own,
                "oos_static": ep_oos_static,
            },
            "V9_D5_sgov_parity": {
                "window": f"{sgov_start_act}..{sgov_end_act}",
                "sgov_cagr": sgov_m["cagr"],
                "sgov_max_dd": sgov_m["max_dd"],
                "shv_cagr": shv_sub_m["cagr"],
                "shv_max_dd": shv_sub_m["max_dd"],
            },
            "V9_D5_track_f_cost_table": track_f,
            "V9_D6_huang_tsh_cvol": {"tsh_static_rp": tsh_m, "cvol_8pct_no_trend": cvol_m},
            "V9_D7_ucits_mirror": {
                "window": f"{u_eng['equity'].index[0]}..{u_eng['equity'].index[-1]}",
                "days": len(u_eng["equity"]),
                "cagr": u_m["cagr"],
                "max_dd": u_m["max_dd"],
                "excess_sr": u_m["excess_sr"],
                "annualized_turnover": u_m["annualized_turnover"],
                "traded_legs_per_yr": u_m["traded_legs_per_yr"],
                "crash_valve_count": u_eng["crash_valve_count"],
                "primary_same_window_cagr": p_same_m["cagr"],
                "primary_same_window_max_dd": p_same_m["max_dd"],
            },
        },
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = results_dir / "v9_grid_metrics.json"
    report_path = results_dir / "v9_baseline_report.md"
    atomic_write_text(metrics_path, json.dumps(sanitize_json(payload), indent=2, allow_nan=False) + "\n")
    atomic_write_text(report_path, _render_markdown_report(payload))

    # Append-only TRIAL_LEDGER.json update (M = 152 -> 162)
    entries.append(
        {
            "generation": "v9",
            "strategy": "SPEC_v9.0.md Sleeve 2 Symmetric Boyd L1 Turnover-Budget + Top-K + Systemic Crash Valve + 50/50 Blended Vol",
            "date": payload["generated_at_utc"][:10],
            "markets": {
                "primary": [*list(PRIMARY_TICKERS), CASH_TICKER],
                "oos_v9_global": [*list(OOS_V9_TICKERS), CASH_TICKER],
                "ucits_mirror_non_binding": list(UCITS_ALL_TICKERS),
                "parity_substitute": [SGOV_TICKER],
            },
            "sample_window": f"{active_start}..{active_end}",
            "trial_count_added_to_M": 10,
            "breakdown": {"primary_grid": 9, "oos_v9_global_centre": 1},
            "verdict": scorecard["global_verdict"],
            "manifest_sha256": manifest_sha,
            "metrics_json_sha256": sha256_file(metrics_path),
            "report_md_sha256": sha256_file(report_path),
        }
    )
    atomic_write_text(ledger_path, json.dumps(sanitize_json(ledger_data), indent=2, allow_nan=False) + "\n")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis v9 single-shot frozen Gate 2 evaluator.")
    parser.add_argument("--data-dir", type=Path, default=Path("v9/data"))
    parser.add_argument("--integrity-path", type=Path, default=Path("v9/integrity_metrics.json"))
    parser.add_argument("--results-dir", type=Path, default=Path("v9/results"))
    parser.add_argument("--ledger-path", type=Path, default=Path("v9/TRIAL_LEDGER.json"))
    args = parser.parse_args()
    out = run_v9_gate2(args.data_dir, args.integrity_path, args.results_dir, args.ledger_path)
    print(f"Genesis v9 Gate 2 Verdict: {out['scorecard']['global_verdict']}")


if __name__ == "__main__":
    main()
