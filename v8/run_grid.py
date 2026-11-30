"""Single-shot frozen Gate 2 evaluation runner for Genesis v8 (SPEC_v8.0.md)."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v8.benchmark import (
    compute_static_rp_weights,
    run_static_rp_benchmark,
    solve_dd_matched_alpha,
)
from v8.data_loader import load_basket, load_ticker_csv, ticker_to_filename
from v8.diagnostics import (
    compute_combo_v3_v8,
    compute_grid_avg_corr,
    compute_subperiod_and_loco,
    compute_track_f_cost_table,
)
from v8.episodes import analyze_top3_episodes
from v8.ewmac_signal import (
    CENTRE_SIGMA,
    CENTRE_SPEED,
    SIGMA_GRID,
    SPEED_TRIADS,
    compute_v8_target_weights,
)
from v8.fetch_data import (
    CASH_TICKER,
    END_DATE,
    OOS_V8_PILLAR_WEIGHTS,
    OOS_V8_TICKERS,
    PRIMARY_PILLAR_WEIGHTS,
    PRIMARY_TICKERS,
    SGOV_TICKER,
    UCITS_ALL_TICKERS,
    UCITS_CASH_TICKER,
    UCITS_PILLAR_WEIGHTS,
    UCITS_RISKY_TICKERS,
)
from v8.metrics import compute_core_metrics, compute_dsr_tiers, compute_jkm_cer
from v8.portfolio_engine import run_portfolio_engine
from v8.scorer import evaluate_v8_scorecard
from v8.v3_reference import (
    FROZEN_V3_SHY_SHA256,
    FROZEN_V3_SPY_SHA256,
    replay_frozen_v3_on_overlap,
)
from v8.validation import SCORER_EPS, atomic_write_text, sanitize_json, sha256_file

ACTIVE_START_DEFAULT: str = "2008-05-01"
ACTIVE_END_DEFAULT: str = END_DATE
UCITS_ACTIVE_START_DEFAULT: str = "2020-03-02"
UCITS_ACTIVE_END_DEFAULT: str = END_DATE
PROP_BUFFER: float = 0.50
MIN_TRADE: float = 0.02
BASE_COST_RATE: float = 0.0003


def _render_markdown_report(payload: dict[str, Any]) -> str:
    sc = payload["scorecard"]
    gates = sc["gates"]
    grid = payload["primary_grid"]
    centre = next(r for r in grid if abs(r["sigma_target"] - CENTRE_SIGMA) < 1e-9 and r["speed_name"] == CENTRE_SPEED)
    c4a, c4b = payload["c4a_late_fill"], payload["c4b_doubled_cost"]
    c5, c6 = payload["c5_v3_combo"], payload["c6_oos_v8"]
    diag = payload["diagnostics"]
    oos_eps = diag["V8_D4_episodes"]["oos_static"]["top3_episodes"]
    oos_st = float(oos_eps[0]["depth"]) if oos_eps else 0.0
    tw = gates["tie_tripwire"]["statuses"]
    tw_str = "/".join(str(tw[k]) for k in ("primary_own", "primary_static", "oos_own", "oos_static"))

    lines = [
        "# Genesis v8 — Sleeve 2 Low-Turnover Broad Multi-Asset Continuous Trend Gate 2 Report",
        "",
        f"> **Global Gate 2 Verdict:** `{sc['global_verdict']}`",
        f"> **Sample (`PRIMARY` & `OOS_V8_GLOBAL`):** `{payload['active_start']}..{payload['active_end']}` (`{payload['active_days']}` trading days) | **Cumulative Trials `M`:** `{payload['cumulative_M']}`",
        f"> **Data Manifest SHA-256:** `{payload['manifest_sha256']}`",
        "",
        "## 1. Binding Gate 2 Scorecard (`SPEC_v8.0.md` Section 1, `V8-DEC-6`)",
        "",
        "| Gate | Description | Measured | Threshold | Result |",
        "|---|---|---|---|---|",
        f"| **C1** | `PRIMARY` Centre `(8% / Slow)` Max DD | `{centre['max_dd']*100:.2f}%` | `<= 15.00%` | `{'PASS' if gates['C1_max_dd']['passed'] else 'FAIL'}` |",
        f"| **C2a** | Centre CAGR gap vs DD-matched Static RP (`α*={centre['alpha_star']:.4f}`) | `{centre['cagr_gap_pp']:+.2f} pp` (`bracket={centre['bracket_ok']}`) | `<= 0.00 pp` & bracketed | `{'PASS' if gates['C2a_centre_gap']['passed'] else 'FAIL'}` |",
        f"| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `{gates['C2b_plateau']['passing_cells']} / {gates['C2b_plateau']['total_cells']}` | `>= 7 / 9` | `{'PASS' if gates['C2b_plateau']['passed'] else 'FAIL'}` |",
        f"| **C3** | Turnover, Legs & 21-Offset Anti-Timing-Luck | TO `{centre['annualized_turnover']*100:.2f}%/yr`, `{centre['traded_legs_per_yr']:.1f}` legs/yr, med DD `{diag['V8_D3_21_offset_sweep']['median_max_dd']*100:.2f}%`, IQR `{diag['V8_D3_21_offset_sweep']['cagr_iqr_pp']:.2f} pp` | `<= 150%`, `<= 45 legs`, `<= 16%`, `<= 1.00 pp` | `{'PASS' if gates['C3_turnover_and_timing']['passed'] else 'FAIL'}` |",
        f"| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `{c4a['max_dd']*100:.2f}%`, gap `{c4a['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4a_late_fill']['passed'] else 'FAIL'}` |",
        f"| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `{c4b['max_dd']*100:.2f}%`, gap `{c4b['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4b_doubled_cost']['passed'] else 'FAIL'}` |",
        f"| **C5** | Sleeve Complementarity vs `v3` (`50/50` combo) | corr `{c5['daily_corr']:.3f}`, combo SR `{c5['combo_excess_sr']:.3f}` vs v3 `{c5['v3_excess_sr']:.3f}`, combo DD `{c5['combo_max_dd']*100:.2f}%` vs v3 `{c5['v3_max_dd']*100:.2f}%` | `corr < 0.60`, SR up, DD down | `{'PASS' if gates['C5_sleeve_complementarity']['passed'] else 'FAIL'}` |",
        f"| **C6** | Sealed `12/12` Untouched `OOS_V8_GLOBAL` (Centre only) | DD `{c6['max_dd']*100:.2f}%`, gap `{c6['cagr_gap_pp']:+.2f} pp`, SR `{c6['excess_sr']:.3f}` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `{'PASS' if gates['C6_oos_v8_global']['passed'] else 'FAIL'}` |",
        f"| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | `{tw_str}` | All `CLEAR` | `{'PASS' if gates['tie_tripwire']['passed'] else 'FAIL'}` |",
        "",
        "## 2. `3×3` Grid (`PRIMARY` 12-ETF Multi-Asset, `monthly_carver_prop_edge`, `3 bps`/side)",
        "",
        "| Variant | `σ_tgt` | Speed | CAGR | Max DD | Excess SR | Calmar | Turnover | Legs/yr | `α*` | Bench CAGR | Gap | Plateau |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in grid:
        vid = f"**{r['variant_id']}**" if (abs(r["sigma_target"] - CENTRE_SIGMA) < 1e-9 and r["speed_name"] == CENTRE_SPEED) else r["variant_id"]
        plat = "PASS" if (r["bracket_ok"] is True and r["max_dd"] <= 0.18 + SCORER_EPS and r["cagr_gap_pp"] <= 1.00 + SCORER_EPS) else "FAIL"
        lines.append(
            f"| {vid} | {int(r['sigma_target']*100)}% | {r['speed_name']} | {r['cagr']*100:.2f}% | {r['max_dd']*100:.2f}% | "
            f"{r['excess_sr']:.3f} | {r['calmar']:.3f} | {r['annualized_turnover']*100:.2f}% | {r['traded_legs_per_yr']:.1f} | "
            f"{r['alpha_star']:.4f} | {r['bench_cagr']*100:.2f}% | {r['cagr_gap_pp']:+.2f} pp | {plat} |"
        )

    uc = diag["V8_D7_ucits_mirror"]
    tsh, cvol = diag["V8_D6_huang_tsh_cvol"]["tsh_static_rp"], diag["V8_D6_huang_tsh_cvol"]["cvol_8pct_no_trend"]
    ab_nb, ab_40 = diag["V8_D3_ablations"]["zero_buffer_exact"], diag["V8_D3_ablations"]["v7_style_40d_vol_with_buffer"]
    lines.extend(
        [
            "",
            "## 3. Sealed `OOS_V8_GLOBAL`, `v3 + v8` Combo, UCITS Mirror & Diagnostics",
            "",
            f"- **Sealed `12/12` Untouched `OOS_V8_GLOBAL` Centre:** CAGR `{c6['cagr']*100:.2f}%` vs Matched RP Bench `{c6['bench_cagr']*100:.2f}%` (`{c6['cagr_gap_pp']:+.2f} pp`, `α*={c6['alpha_star']:.4f}`), Max DD `{c6['max_dd']*100:.2f}%` vs 100% Static RP `{oos_st*100:.2f}%`, Excess SR `{c6['excess_sr']:.3f}`, Turnover `{c6['annualized_turnover']*100:.2f}%/yr`, Legs/yr `{c6['traded_legs_per_yr']:.1f}`.",
            f"- **50/50 Hedge-Fund Combo (`v3` + `v8`, `{c5['overlap_days']}` days):** Daily corr `{c5['daily_corr']:.3f}`; Standalone `v3` CAGR `{c5['v3_cagr']*100:.2f}%` / DD `{c5['v3_max_dd']*100:.2f}%` / SR `{c5['v3_excess_sr']:.3f}` -> **50/50 Combo** CAGR `{c5['combo_cagr']*100:.2f}%` / DD `{c5['combo_max_dd']*100:.2f}%` / SR `{c5['combo_excess_sr']:.3f}`.",
            f"- **100% USD Accumulating LSE UCITS Multi-Asset Mirror (`V8-D7`, `{uc['window']}`, `12` ETFs, `0` dividends):** CAGR `{uc['cagr']*100:.2f}%`, Max DD `{uc['max_dd']*100:.2f}%`, Excess SR `{uc['excess_sr']:.3f}`, Turnover `{uc['annualized_turnover']*100:.2f}%/yr`, Legs/yr `{uc['traded_legs_per_yr']:.1f}` (vs `PRIMARY` same window: CAGR `{uc['primary_same_window_cagr']*100:.2f}%`, DD `{uc['primary_same_window_max_dd']*100:.2f}%`).",
            f"- **Ablations (`PRIMARY` Centre):** Zero-Buffer Exact (`b=0, min=0`) CAGR `{ab_nb['cagr']*100:.2f}%` / DD `{ab_nb['max_dd']*100:.2f}%` / TO `{ab_nb['annualized_turnover']*100:.2f}%` / `{ab_nb['traded_legs_per_yr']:.1f}` legs/yr; `40d`-Vol Only (with Carver buffer) CAGR `{ab_40['cagr']*100:.2f}%` / DD `{ab_40['max_dd']*100:.2f}%` / TO `{ab_40['annualized_turnover']*100:.2f}%` / `{ab_40['traded_legs_per_yr']:.1f}` legs/yr.",
            f"- **Huang `TSH` / `CVOL` (Zero Trend, Asymmetric Vol):** `TSH` (100% Static RP) CAGR `{tsh['cagr']*100:.2f}%` / DD `{tsh['max_dd']*100:.2f}%` / SR `{tsh['excess_sr']:.3f}` / TO `{tsh['annualized_turnover']*100:.2f}%`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `{cvol['cagr']*100:.2f}%` / DD `{cvol['max_dd']*100:.2f}%` / SR `{cvol['excess_sr']:.3f}` / TO `{cvol['annualized_turnover']*100:.2f}%`.",
            f"- **DSR Excess (`M=10, 152`):** Ann SR `{diag['V8_D1_dsr_excess']['ann_sr']:.3f}`, Sampling-Floor DSR `(M=152)={diag['V8_D1_dsr_excess']['tiers']['sampling_floor_1_over_Tm1']['M=152']:.4f}`.",
            "",
            "## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag",
            "",
            "| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in diag["V8_D5_track_f_cost_table"]:
        lines.append(
            f"| \\${row['nav_usd']:,} | {row['traded_legs_per_yr']:.1f} | {row['alpaca_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['alpaca_us_total_drag_no_qii_pct']:.3f}% | {row['ibkr_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['ibkr_lse_ucits_comm_pct']:.3f}% | {row['ibkr_lse_ucits_total_drag_pct']:.3f}% |"
        )
    return "\n".join(lines) + "\n"


def run_v8_gate2(
    data_dir: Path = Path("v8/data"),
    integrity_path: Path = Path("v8/integrity_metrics.json"),
    results_dir: Path = Path("v8/results"),
    ledger_path: Path = Path("v8/TRIAL_LEDGER.json"),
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
    if any(e.get("generation") == "v8" or e.get("version") == "v8" for e in entries):
        raise ValueError("TRIAL_LEDGER.json already contains a v8 entry; refusing duplicate Gate 2 run")
    prev_m = sum(int(e["trial_count_added_to_M"]) for e in entries)
    if prev_m != 142:
        raise ValueError(f"Expected summed TRIAL_LEDGER.json M == 142 before v8, got {prev_m}")

    # Load verified baskets
    prim_frames = load_basket(data_dir, (*PRIMARY_TICKERS, CASH_TICKER), manifest_path=manifest_path)
    oos_frames = load_basket(data_dir, (*OOS_V8_TICKERS, CASH_TICKER), manifest_path=manifest_path)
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

    # Static RP weights for PRIMARY (asymmetric max(40d,126d) vol)
    prim_rp_w = compute_static_rp_weights(
        prim_frames, PRIMARY_TICKERS, PRIMARY_PILLAR_WEIGHTS,
        first_signal_date=first_sig_date, use_asymmetric_vol=True,
    )
    prim_static_100 = run_static_rp_benchmark(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, prim_rp_w,
        alpha=1.0, active_start=active_start, active_end=active_end, cost_rate=BASE_COST_RATE,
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
            sig_out = compute_v8_target_weights(
                prim_frames, PRIMARY_TICKERS, CASH_TICKER, PRIMARY_PILLAR_WEIGHTS,
                sigma_target=sig, speed_name=sp, first_signal_date=first_sig_date, use_asymmetric_vol=True,
            )
            eng = run_portfolio_engine(
                prim_frames, PRIMARY_TICKERS, CASH_TICKER, sig_out["target_weights"],
                active_start=active_start, active_end=active_end,
                mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
                rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
            )
            m = compute_core_metrics(eng["equity"], shv_close, eng["total_turnover"], eng["total_ongoing_legs"])
            bsol = solve_dd_matched_alpha(
                prim_frames, PRIMARY_TICKERS, CASH_TICKER, prim_rp_w,
                target_dd=m["max_dd"], active_start=active_start, active_end=active_end,
                tol=0.0001, cost_rate=BASE_COST_RATE, fill_delay=1,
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
        eng_o = run_portfolio_engine(
            prim_frames, PRIMARY_TICKERS, CASH_TICKER, centre_sig["target_weights"],
            active_start=active_start, active_end=active_end,
            mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
            rebalance_cycle=21, rebalance_offset=off, cost_rate=BASE_COST_RATE, fill_delay=1,
        )
        mo = compute_core_metrics(eng_o["equity"], shv_close, eng_o["total_turnover"], eng_o["total_ongoing_legs"])
        offset_cagrs.append(mo["cagr"])
        offset_dds.append(mo["max_dd"])
        offset_rows.append({"offset": off, "cagr": mo["cagr"], "max_dd": mo["max_dd"], "annualized_turnover": mo["annualized_turnover"], "traded_legs_per_yr": mo["traded_legs_per_yr"]})
    offset_sweep = {
        "min_cagr": float(np.min(offset_cagrs)),
        "max_cagr": float(np.max(offset_cagrs)),
        "cagr_iqr_pp": float((np.quantile(offset_cagrs, 0.75) - np.quantile(offset_cagrs, 0.25)) * 100.0),
        "min_max_dd": float(np.min(offset_dds)),
        "median_max_dd": float(np.median(offset_dds)),
        "max_max_dd": float(np.max(offset_dds)),
        "offsets": offset_rows,
    }

    # C4a & C4b Execution Stress Tests (fixed base alpha_star & bench_cagr)
    c4a_eng = run_portfolio_engine(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, centre_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=2,
    )
    c4a_m = compute_core_metrics(c4a_eng["equity"], shv_close, c4a_eng["total_turnover"], c4a_eng["total_ongoing_legs"])
    c4a_out = {
        "cagr": c4a_m["cagr"],
        "max_dd": c4a_m["max_dd"],
        "bracket_ok": centre_bench["bracket_ok"] is True,
        "cagr_gap_pp": (centre_bench["bench_cagr"] - c4a_m["cagr"]) * 100.0 if centre_bench["bracket_ok"] else float("nan"),
    }

    c4b_eng = run_portfolio_engine(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, centre_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0006, fill_delay=1,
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
    c5_out = compute_combo_v3_v8(v3_replay["equity"], centre_res["equity"], shv_close)

    # C6: Single-Shot Sealed 12/12 Untouched OOS_V8_GLOBAL (Centre ONLY)
    oos_sig = compute_v8_target_weights(
        oos_frames, OOS_V8_TICKERS, CASH_TICKER, OOS_V8_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA, speed_name=CENTRE_SPEED, first_signal_date=first_sig_date, use_asymmetric_vol=True,
    )
    oos_eng = run_portfolio_engine(
        oos_frames, OOS_V8_TICKERS, CASH_TICKER, oos_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    oos_m = compute_core_metrics(oos_eng["equity"], oos_frames[CASH_TICKER]["close"], oos_eng["total_turnover"], oos_eng["total_ongoing_legs"])
    oos_rp_w = compute_static_rp_weights(
        oos_frames, OOS_V8_TICKERS, OOS_V8_PILLAR_WEIGHTS,
        first_signal_date=first_sig_date, use_asymmetric_vol=True,
    )
    oos_static_100 = run_static_rp_benchmark(
        oos_frames, OOS_V8_TICKERS, CASH_TICKER, oos_rp_w,
        alpha=1.0, active_start=active_start, active_end=active_end, cost_rate=BASE_COST_RATE,
    )
    oos_bench = solve_dd_matched_alpha(
        oos_frames, OOS_V8_TICKERS, CASH_TICKER, oos_rp_w,
        target_dd=oos_m["max_dd"], active_start=active_start, active_end=active_end,
        tol=0.0001, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    c6_out = {
        "cagr": oos_m["cagr"],
        "max_dd": oos_m["max_dd"],
        "ann_vol": oos_m["ann_vol"],
        "excess_sr": oos_m["excess_sr"],
        "annualized_turnover": oos_m["annualized_turnover"],
        "traded_legs_per_yr": oos_m["traded_legs_per_yr"],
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

    scorecard = evaluate_v8_scorecard(
        primary_grid=grid_rows,
        offset_sweep=offset_sweep,
        c4a_late_fill=c4a_out,
        c4b_doubled_cost=c4b_out,
        c5_v3_combo=c5_out,
        c6_oos_v8=c6_out,
        tripwire_statuses=tripwire_statuses,
    )

    # Non-binding diagnostics (V8-D1..V8-D7)
    centre_row = next(r for r in grid_rows if abs(r["sigma_target"] - CENTRE_SIGMA) < 1e-9 and r["speed_name"] == CENTRE_SPEED)
    rho_hat = compute_grid_avg_corr(grid_equities)
    ex_ret_centre = centre_res["equity"].pct_change().dropna().to_numpy(dtype=float) - shv_close.loc[centre_res["equity"].index].pct_change().dropna().to_numpy(dtype=float)
    dsr_excess = compute_dsr_tiers(ex_ret_centre, grid_excess_srs, m_trials=(10, 152), rho_hat=rho_hat)

    jkm_prim = compute_jkm_cer(centre_res["equity"], centre_bench["bench_equity"], shv_close) if centre_bench["bracket_ok"] else None
    jkm_oos = compute_jkm_cer(oos_eng["equity"], oos_bench["bench_equity"], oos_frames[CASH_TICKER]["close"]) if oos_bench["bracket_ok"] else None
    sub_diag, loco_diag = compute_subperiod_and_loco(centre_res["equity"], centre_bench["bench_equity"], shv_close) if centre_bench["bracket_ok"] else ({}, {})

    # Ablations: (a) Zero-buffer exact, (b) 40d-vol only with Carver buffer
    ab_zero_buf_eng = run_portfolio_engine(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, centre_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="periodic_21d_exact", rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    ab_zero_buf_m = compute_core_metrics(ab_zero_buf_eng["equity"], shv_close, ab_zero_buf_eng["total_turnover"], ab_zero_buf_eng["total_ongoing_legs"])

    ab_40d_sig = compute_v8_target_weights(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, PRIMARY_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA, speed_name=CENTRE_SPEED, first_signal_date=first_sig_date, use_asymmetric_vol=False,
    )
    ab_40d_eng = run_portfolio_engine(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, ab_40d_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    ab_40d_m = compute_core_metrics(ab_40d_eng["equity"], shv_close, ab_40d_eng["total_turnover"], ab_40d_eng["total_ongoing_legs"])

    # Huang TSH / CVOL (zero trend, f===1, matching asymmetric vol)
    tsh_m = compute_core_metrics(prim_static_100["equity"], shv_close, prim_static_100["total_turnover"], prim_static_100["total_ongoing_legs"])
    cvol_sig = compute_v8_target_weights(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, PRIMARY_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA, speed_name=CENTRE_SPEED, first_signal_date=first_sig_date,
        use_asymmetric_vol=True, constant_forecast_one=True,
    )
    cvol_eng = run_portfolio_engine(
        prim_frames, PRIMARY_TICKERS, CASH_TICKER, cvol_sig["target_weights"],
        active_start=active_start, active_end=active_end,
        mode="periodic_21d_exact", rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    cvol_m = compute_core_metrics(cvol_eng["equity"], shv_close, cvol_eng["total_turnover"], cvol_eng["total_ongoing_legs"])

    # SGOV post-2020 cash parity (using already-warmed centre target weights!)
    sgov_df = load_ticker_csv(data_dir / ticker_to_filename(SGOV_TICKER), manifest_path=manifest_path)
    sgov_common = prim_frames[CASH_TICKER].index.intersection(sgov_df.index)
    sgov_frames = {t: prim_frames[t].loc[sgov_common] for t in PRIMARY_TICKERS}
    sgov_frames[SGOV_TICKER] = sgov_df.loc[sgov_common]
    sgov_tw = centre_sig["target_weights"].loc[sgov_common].rename(columns={CASH_TICKER: SGOV_TICKER})
    sgov_start_act = str(sgov_common[1])
    sgov_end_act = str(sgov_common[-1])
    sgov_eng = run_portfolio_engine(
        sgov_frames, PRIMARY_TICKERS, SGOV_TICKER, sgov_tw,
        active_start=sgov_start_act, active_end=sgov_end_act,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    shv_sub_eng = run_portfolio_engine(
        {t: prim_frames[t].loc[sgov_common] for t in (*PRIMARY_TICKERS, CASH_TICKER)},
        PRIMARY_TICKERS, CASH_TICKER, centre_sig["target_weights"].loc[sgov_common],
        active_start=sgov_start_act, active_end=sgov_end_act,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=BASE_COST_RATE, fill_delay=1,
    )
    sgov_m = compute_core_metrics(sgov_eng["equity"], sgov_df.loc[sgov_common, "close"], sgov_eng["total_turnover"], sgov_eng["total_ongoing_legs"])
    shv_sub_m = compute_core_metrics(shv_sub_eng["equity"], shv_close.loc[sgov_common], shv_sub_eng["total_turnover"], shv_sub_eng["total_ongoing_legs"])

    # V8-D7: 12-ETF 100% USD Accumulating LSE UCITS Multi-Asset Mirror (non-binding)
    u_dates = ucits_frames[UCITS_CASH_TICKER].index.astype(str).tolist()
    u_first_act_idx = next((i for i, d in enumerate(u_dates) if d >= ucits_active_start), -1)
    if u_first_act_idx < 1:
        raise ValueError(f"ucits_active_start '{ucits_active_start}' has insufficient preceding history (idx={u_first_act_idx})")
    u_sig = compute_v8_target_weights(
        ucits_frames, UCITS_RISKY_TICKERS, UCITS_CASH_TICKER, UCITS_PILLAR_WEIGHTS,
        sigma_target=CENTRE_SIGMA, speed_name=CENTRE_SPEED, first_signal_date=u_dates[u_first_act_idx - 1],
        use_asymmetric_vol=True,
    )
    u_eng = run_portfolio_engine(
        ucits_frames, UCITS_RISKY_TICKERS, UCITS_CASH_TICKER, u_sig["target_weights"],
        active_start=ucits_active_start, active_end=ucits_active_end,
        mode="monthly_carver_prop_edge", prop_buffer=PROP_BUFFER, min_trade=MIN_TRADE,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0005, fill_delay=1,
    )
    u_m = compute_core_metrics(u_eng["equity"], ucits_frames[UCITS_CASH_TICKER]["close"], u_eng["total_turnover"], u_eng["total_ongoing_legs"])
    # Same-window PRIMARY comparison (mid-sample slice -> initial_equity=None)
    p_u_mask = (centre_res["equity"].index >= ucits_active_start) & (centre_res["equity"].index <= ucits_active_end)
    if int(np.sum(p_u_mask)) >= 20:
        p_same_eq = centre_res["equity"].iloc[p_u_mask]
        p_same_m = compute_core_metrics(p_same_eq, shv_close.loc[p_same_eq.index], initial_equity=None)
    else:
        p_same_m = {"cagr": float("nan"), "max_dd": float("nan")}

    track_f = compute_track_f_cost_table(centre_row["annualized_turnover"], centre_row["traded_legs_per_yr"])

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v8.0.md",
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
        "c6_oos_v8": c6_out,
        "diagnostics": {
            "V8_D1_dsr_excess": dsr_excess,
            "V8_D2_statistical_tests": {"primary_vs_matched_bench": jkm_prim, "oos_vs_matched_bench": jkm_oos},
            "V8_D3_21_offset_sweep": offset_sweep,
            "V8_D3_ablations": {
                "zero_buffer_exact": ab_zero_buf_m,
                "v7_style_40d_vol_with_buffer": ab_40d_m,
            },
            "V8_D4_subperiods_vs_matched_bench": sub_diag,
            "V8_D4_loco_vs_matched_bench": loco_diag,
            "V8_D4_episodes": {
                "primary_own": ep_prim_own,
                "primary_static": ep_prim_static,
                "oos_own": ep_oos_own,
                "oos_static": ep_oos_static,
            },
            "V8_D5_sgov_parity": {
                "window": f"{sgov_start_act}..{sgov_end_act}",
                "sgov_cagr": sgov_m["cagr"],
                "sgov_max_dd": sgov_m["max_dd"],
                "shv_cagr": shv_sub_m["cagr"],
                "shv_max_dd": shv_sub_m["max_dd"],
            },
            "V8_D5_track_f_cost_table": track_f,
            "V8_D6_huang_tsh_cvol": {"tsh_static_rp": tsh_m, "cvol_8pct_no_trend": cvol_m},
            "V8_D7_ucits_mirror": {
                "window": f"{u_eng['equity'].index[0]}..{u_eng['equity'].index[-1]}",
                "days": len(u_eng["equity"]),
                "cagr": u_m["cagr"],
                "max_dd": u_m["max_dd"],
                "excess_sr": u_m["excess_sr"],
                "annualized_turnover": u_m["annualized_turnover"],
                "traded_legs_per_yr": u_m["traded_legs_per_yr"],
                "primary_same_window_cagr": p_same_m["cagr"],
                "primary_same_window_max_dd": p_same_m["max_dd"],
            },
        },
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = results_dir / "v8_grid_metrics.json"
    report_path = results_dir / "v8_baseline_report.md"
    atomic_write_text(metrics_path, json.dumps(sanitize_json(payload), indent=2, allow_nan=False) + "\n")
    atomic_write_text(report_path, _render_markdown_report(payload))

    # Append-only TRIAL_LEDGER.json update (M = 142 -> 152, matching v1-v7 generation/markets schema)
    entries.append(
        {
            "generation": "v8",
            "strategy": "SPEC_v8.0.md Sleeve 2 Low-Turnover Broad Multi-Asset Continuous EWMAC + Asymmetric Two-Stage RP + Carver Prop-Edge",
            "date": payload["generated_at_utc"][:10],
            "markets": {
                "primary": [*list(PRIMARY_TICKERS), CASH_TICKER],
                "oos_v8_global": [*list(OOS_V8_TICKERS), CASH_TICKER],
                "ucits_mirror_non_binding": list(UCITS_ALL_TICKERS),
                "parity_substitute": [SGOV_TICKER],
            },
            "sample_window": f"{active_start}..{active_end}",
            "trial_count_added_to_M": 10,
            "breakdown": {"primary_grid": 9, "oos_v8_global_centre": 1},
            "verdict": scorecard["global_verdict"],
            "manifest_sha256": manifest_sha,
            "metrics_json_sha256": sha256_file(metrics_path),
            "report_md_sha256": sha256_file(report_path),
        }
    )
    atomic_write_text(ledger_path, json.dumps(sanitize_json(ledger_data), indent=2, allow_nan=False) + "\n")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis v8 single-shot frozen Gate 2 evaluator.")
    parser.add_argument("--data-dir", type=Path, default=Path("v8/data"))
    parser.add_argument("--integrity-path", type=Path, default=Path("v8/integrity_metrics.json"))
    parser.add_argument("--results-dir", type=Path, default=Path("v8/results"))
    parser.add_argument("--ledger-path", type=Path, default=Path("v8/TRIAL_LEDGER.json"))
    args = parser.parse_args()
    out = run_v8_gate2(args.data_dir, args.integrity_path, args.results_dir, args.ledger_path)
    print(f"Genesis v8 Gate 2 Verdict: {out['scorecard']['global_verdict']}")


if __name__ == "__main__":
    main()
