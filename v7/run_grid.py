"""Single-shot frozen Gate 2 execution runner for Genesis v7 Sleeve 2 (SPEC_v7.0.md)."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v7.benchmark import evaluate_fixed_rp_benchmark, solve_benchmark
from v7.data_loader import load_basket, load_ticker_csv
from v7.diagnostics import (
    append_trial_ledger,
    compute_track_f_multi_asset_table,
    compute_v3_v7_combo,
)
from v7.episodes import (
    compute_cer_diff_pp,
    compute_episodes_and_tripwire,
    compute_jkm_sharpe_test,
)
from v7.ewmac_signal import (
    CANONICAL_EWMAC_PAIRS,
    FAST_EWMAC_PAIRS,
    IDM_FIXED,
    SLOW_EWMAC_PAIRS,
    compute_v7_target_weights,
)
from v7.fetch_data import CASH_TICKER, OOS_BROAD_TICKERS, PRIMARY_TICKERS, SGOV_TICKER
from v7.metrics import (
    cagr_gap_pp,
    compute_active_returns,
    compute_annualized_vol,
    compute_calmar,
    compute_daily_returns,
    compute_dsr_report,
    compute_excess_returns_over_cash,
    compute_max_dd_duration_days,
    compute_sharpe,
    compute_sortino,
    compute_tail_metrics,
)
from v7.portfolio_engine import run_engine
from v7.scorer import score_v7_gate2
from v7.v3_reference import run_v3_spy_reference
from v7.validation import atomic_write_text, sha256_file

ACTIVE_START: str = "2008-05-01"
PRIMARY_PILLAR_WEIGHTS: dict[str, float] = {t: 1.0 / 12.0 for t in PRIMARY_TICKERS}
OOS_BROAD_PILLAR_WEIGHTS: dict[str, float] = {
    "MDY": 0.25 / 4.0, "EWJ": 0.25 / 4.0, "EWC": 0.25 / 4.0, "FXI": 0.25 / 4.0,
    "IEI": 0.25 / 2.0, "BND": 0.25 / 2.0,
    "RWR": 0.25 / 3.0, "RWX": 0.25 / 3.0, "XLU": 0.25 / 3.0,
    "XME": 0.25 / 3.0, "GDX": 0.25 / 3.0, "XLB": 0.25 / 3.0,
}

SIGMA_GRID: tuple[float, ...] = (0.06, 0.08, 0.10)
SPEED_GRID: tuple[tuple[str, tuple[tuple[int, int], ...]], ...] = (
    ("fast", FAST_EWMAC_PAIRS),
    ("canonical", CANONICAL_EWMAC_PAIRS),
    ("slow", SLOW_EWMAC_PAIRS),
)
CENTRE_SIGMA: float = 0.08
CENTRE_SPEED_NAME: str = "canonical"
CENTRE_PAIRS: tuple[tuple[int, int], ...] = CANONICAL_EWMAC_PAIRS

BASELINE_INERTIA: float = 0.02
BASELINE_COST_RATE: float = 0.0003


def _slice_series_metrics(
    strat_ret: pd.Series,
    bench_ret: pd.Series,
    cash_ret: pd.Series,
    dates: list[str],
) -> dict[str, Any]:
    sr = strat_ret.loc[dates].to_numpy(dtype=float)
    br = bench_ret.loc[dates].to_numpy(dtype=float)
    cr = cash_ret.loc[dates].to_numpy(dtype=float)
    n = len(sr)
    if n < 5:
        return {"days": n}
    s_eq, b_eq = np.cumprod(1.0 + sr), np.cumprod(1.0 + br)
    s_cagr, b_cagr = float(s_eq[-1] ** (252.0 / n) - 1.0), float(b_eq[-1] ** (252.0 / n) - 1.0)
    s_pk, b_pk = np.maximum(1.0, np.maximum.accumulate(s_eq)), np.maximum(1.0, np.maximum.accumulate(b_eq))
    s_dd, b_dd = float(np.max((s_pk - s_eq) / s_pk)), float(np.max((b_pk - b_eq) / b_pk))
    return {
        "days": n,
        "strat_cagr": s_cagr,
        "bench_cagr": b_cagr,
        "gap_pp": cagr_gap_pp(b_cagr, s_cagr),
        "strat_max_dd": s_dd,
        "bench_max_dd": b_dd,
        "strat_excess_sr": compute_sharpe(pd.Series(sr - cr)),
        "bench_excess_sr": compute_sharpe(pd.Series(br - cr)),
    }


def _evaluate_variant(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    pillar_weights: dict[str, float],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    active_start: str,
    sigma: float,
    speed_name: str,
    ewmac_pairs: tuple[tuple[int, int], ...],
) -> dict[str, Any]:
    sig = compute_v7_target_weights(
        risky_frames=risky_frames,
        pillar_weights=pillar_weights,
        target_vol=sigma,
        ewmac_pairs=ewmac_pairs,
        vol_window=40,
        cov_window=60,
        idm=IDM_FIXED,
        cash_ticker=cash_ticker,
    )
    strat = run_engine(
        risky_frames=risky_frames,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=active_start,
        rebalance_mode="monthly_inertia",
        inertia_band=BASELINE_INERTIA,
        rebalance_offset=0,
        rebalance_period=21,
        cost_rate=BASELINE_COST_RATE,
        initial_equity=1.0,
        fill_delay=1,
        cash_ticker=cash_ticker,
    )
    bench = solve_benchmark(
        risky_frames=risky_frames,
        cash_df=cash_df,
        pillar_weights=pillar_weights,
        target_max_dd=strat["max_dd"],
        start_date=active_start,
        vol_window=40,
        cost_rate=BASELINE_COST_RATE,
        tol=0.0001,
        max_iter=100,
        initial_equity=1.0,
        fill_delay=1,
        cash_ticker=cash_ticker,
    )
    strat_led, bench_led = strat["ledger"], bench["ledger"]
    strat_raw = compute_daily_returns(strat_led)
    strat_ex = compute_excess_returns_over_cash(strat_led, cash_df)
    bench_ex = compute_excess_returns_over_cash(bench_led, cash_df)
    active_r = compute_active_returns(strat_led, bench_led)

    risky_sum = sum(strat_led[f"close_w_{t}"] for t in risky_tickers)
    is_centre = (abs(sigma - CENTRE_SIGMA) < 1e-12) and (speed_name == CENTRE_SPEED_NAME)
    return {
        "variant_id": f"v{round(sigma * 100)}_{speed_name}",
        "target_vol": sigma,
        "speed_name": speed_name,
        "ewmac_pairs": [list(pair) for pair in ewmac_pairs],
        "is_center": is_centre,
        "trading_days": strat["trading_days"],
        "first_trading_date": strat["first_trading_date"],
        "last_trading_date": strat["last_trading_date"],
        "cagr": strat["cagr"],
        "max_dd": strat["max_dd"],
        "ann_vol": compute_annualized_vol(strat_raw),
        "excess_sr": compute_sharpe(strat_ex),
        "sortino": compute_sortino(strat_ex),
        "calmar": compute_calmar(strat_led),
        "max_dd_duration": compute_max_dd_duration_days(strat_led),
        "annualized_turnover": strat["annualized_turnover"],
        "rebalances_per_yr": strat["rebalances_per_yr"],
        "traded_legs_per_yr": strat["traded_legs_per_yr"],
        "avg_total_risky_exposure": float(risky_sum.mean()),
        "avg_cash_weight": float(strat_led[f"close_w_{cash_ticker}"].mean()),
        "alpha_star": bench["alpha_star"],
        "bracket_ok": bench["bracket_ok"],
        "bracket_status": bench["bracket_status"],
        "bench_cagr": bench["bench_cagr"],
        "bench_max_dd": bench["bench_max_dd"],
        "bench_turnover": bench["bench_turnover"],
        "bench_excess_sr": compute_sharpe(bench_ex),
        "cagr_gap_pp": cagr_gap_pp(bench["bench_cagr"], strat["cagr"]),
        "active_ir": compute_sharpe(active_r),
        "tail": compute_tail_metrics(strat_raw),
        "_sig": sig,
        "_strat_ledger": strat_led,
        "_bench_ledger": bench_led,
        "_strat_ex": strat_ex,
        "_bench_ex": bench_ex,
        "_active_r": active_r,
    }


def _strip_private(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _render_markdown_report(payload: dict[str, Any]) -> str:
    sc = payload["scorer"]
    g = sc["gates"]
    centre_row = next(r for r in payload["primary_grid"] if r["is_center"])
    lines = [
        "# Genesis v7 — Sleeve 2 Broad Multi-Asset Continuous Trend Gate 2 Report",
        "",
        f"> **Global Gate 2 Verdict:** `{sc['global_verdict']}`",
        f"> **Sample (`PRIMARY` & `OOS_BROAD`):** `{centre_row['first_trading_date']}..{centre_row['last_trading_date']}` (`{centre_row['trading_days']}` trading days) | **Cumulative Trials `M`:** `{payload['cumulative_M']}`",
        f"> **Data Manifest SHA-256:** `{payload['manifest_sha256']}`",
        "",
        "## 1. Binding Gate 2 Scorecard (`SPEC_v7.0.md` Section 3)",
        "",
        "| Gate | Description | Measured | Threshold | Result |",
        "|---|---|---|---|---|",
        f"| **C1** | `PRIMARY` Centre `(8% / Canonical)` Max DD | `{g['C1_max_dd']['value'] * 100:.2f}%` | `<= 15.00%` | `{'PASS' if g['C1_max_dd']['passed'] else 'FAIL'}` |",
        f"| **C2a** | Centre CAGR gap vs DD-matched Static RP (`α*={centre_row['alpha_star']:.4f}`) | `{g['C2a_centre_gap']['value_pp']:+.2f} pp` (`bracket={g['C2a_centre_gap']['bracket_ok']}`) | `<= 0.00 pp` & bracketed | `{'PASS' if g['C2a_centre_gap']['passed'] else 'FAIL'}` |",
        f"| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `{g['C2b_plateau']['n_passed']} / 9` | `>= 7 / 9` | `{'PASS' if g['C2b_plateau']['passed'] else 'FAIL'}` |",
        f"| **C3** | Turnover & 21-Offset Anti-Timing-Luck | TO `{g['C3_turnover_and_timing']['annualized_turnover'] * 100:.2f}%/yr`, med DD `{g['C3_turnover_and_timing']['offset_median_max_dd'] * 100:.2f}%`, IQR `{g['C3_turnover_and_timing']['offset_cagr_iqr_pp']:.2f} pp` | `<= 150%`, `<= 16%`, `<= 1.00 pp` | `{'PASS' if g['C3_turnover_and_timing']['passed'] else 'FAIL'}` |",
        f"| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `{g['C4a_late_fill']['max_dd'] * 100:.2f}%`, gap `{g['C4a_late_fill']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if g['C4a_late_fill']['passed'] else 'FAIL'}` |",
        f"| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `{g['C4b_doubled_cost']['max_dd'] * 100:.2f}%`, gap `{g['C4b_doubled_cost']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if g['C4b_doubled_cost']['passed'] else 'FAIL'}` |",
        f"| **C5** | Sleeve Complementarity vs `v3` (`50/50` combo) | corr `{g['C5_sleeve_complementarity']['daily_return_corr_to_v3']:.3f}`, combo SR `{g['C5_sleeve_complementarity']['combo_excess_sr']:.3f}` vs v3 `{g['C5_sleeve_complementarity']['v3_overlap_excess_sr']:.3f}`, combo DD `{g['C5_sleeve_complementarity']['combo_max_dd'] * 100:.2f}%` vs v3 `{g['C5_sleeve_complementarity']['v3_overlap_max_dd'] * 100:.2f}%` | `corr < 0.60`, SR up, DD down | `{'PASS' if g['C5_sleeve_complementarity']['passed'] else 'FAIL'}` |",
        f"| **C6** | Sealed `12/12` Untouched `OOS_BROAD` (Centre only) | DD `{g['C6_oos_broad']['max_dd'] * 100:.2f}%`, gap `{g['C6_oos_broad']['cagr_gap_pp']:+.2f} pp`, SR `{g['C6_oos_broad']['excess_sr']:.3f}` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `{'PASS' if g['C6_oos_broad']['passed'] else 'FAIL'}` |",
        f"| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | `{g['tie_tripwire']['primary_own']}/{g['tie_tripwire']['primary_static']}/{g['tie_tripwire']['oos_own']}/{g['tie_tripwire']['oos_static']}` | All `CLEAR` | `{'PASS' if g['tie_tripwire']['passed'] else 'FAIL'}` |",
        "",
        "## 2. `3×3` Grid (`PRIMARY` 12-ETF Multi-Asset, `monthly_inertia`, `3 bps`/side)",
        "",
        "| Variant | `σ_tgt` | Speed | CAGR | Max DD | Excess SR | Calmar | Turnover | Legs/yr | `α*` | Bench CAGR | Gap | Plateau |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in payload["primary_grid"]:
        p_ok = (r["bracket_ok"] is True) and (r["max_dd"] <= 0.18 + 1e-12) and (r["cagr_gap_pp"] <= 1.00 + 1e-12)
        tag = f"**{r['variant_id']}**" if r["is_center"] else r["variant_id"]
        lines.append(
            f"| {tag} | {r['target_vol'] * 100:.0f}% | {r['speed_name']} | {r['cagr'] * 100:.2f}% | {r['max_dd'] * 100:.2f}% | "
            f"{r['excess_sr']:.3f} | {r['calmar']:.3f} | {r['annualized_turnover'] * 100:.2f}% | {r['traded_legs_per_yr']:.1f} | "
            f"{r['alpha_star']:.4f} | {r['bench_cagr'] * 100:.2f}% | {r['cagr_gap_pp']:+.2f} pp | {'PASS' if p_ok else 'FAIL'} |"
        )

    oos = payload["oos_broad_centre"]
    c5 = payload["v3_v7_combo"]
    off = payload["diagnostics"]["V7_D3_21_offset_sweep"]
    dsr = payload["diagnostics"]["V7_D1_dsr_excess"]
    huang = payload["diagnostics"]["V7_D6_huang_tsh_cvol"]
    lines.extend(
        [
            "",
            "## 3. Sealed `OOS_BROAD`, `v3 + v7` Hedge-Fund Combo & Diagnostics",
            "",
            f"- **Sealed `12/12` Untouched `OOS_BROAD` Centre:** CAGR `{oos['cagr'] * 100:.2f}%` vs Matched RP Bench `{oos['bench_cagr'] * 100:.2f}%` (`{oos['cagr_gap_pp']:+.2f} pp`, `α*={oos['alpha_star']:.4f}`), Max DD `{oos['max_dd'] * 100:.2f}%` vs 100% Static RP `{payload['benchmarks_unmasked']['oos_static_rp_100pct']['max_dd'] * 100:.2f}%`, Excess SR `{oos['excess_sr']:.3f}`, Turnover `{oos['annualized_turnover'] * 100:.2f}%/yr`.",
            f"- **50/50 Hedge-Fund Combo (`v3` + `v7`, `{c5['overlap_days']}` days):** Daily corr `{c5['daily_return_corr_to_v3']:.3f}`; Standalone `v3` CAGR `{c5['v3_overlap_cagr'] * 100:.2f}%` / DD `{c5['v3_overlap_max_dd'] * 100:.2f}%` / SR `{c5['v3_overlap_excess_sr']:.3f}` -> **50/50 Combo** CAGR `{c5['combo_cagr'] * 100:.2f}%` / DD `{c5['combo_max_dd'] * 100:.2f}%` / SR `{c5['combo_excess_sr']:.3f}`.",
            f"- **21-Offset Anti-Timing-Luck Sweep:** CAGR `{off['cagr_min'] * 100:.2f}%..{off['cagr_max'] * 100:.2f}%` (IQR `{off['cagr_iqr_pp']:.2f} pp`), Max DD `{off['max_dd_min'] * 100:.2f}%..{off['max_dd_max'] * 100:.2f}%` (median `{off['max_dd_median'] * 100:.2f}%`).",
            f"- **Huang `TSH` / `CVOL` Benchmarks (Zero Trend):** `TSH` (100% Static RP) CAGR `{huang['tsh_static_rp']['cagr'] * 100:.2f}%` / DD `{huang['tsh_static_rp']['max_dd'] * 100:.2f}%` / SR `{huang['tsh_static_rp']['excess_sr']:.3f}`; `CVOL` (`8%` Vol-Capped RP, `f===1`) CAGR `{huang['cvol_8pct_no_trend']['cagr'] * 100:.2f}%` / DD `{huang['cvol_8pct_no_trend']['max_dd'] * 100:.2f}%` / SR `{huang['cvol_8pct_no_trend']['excess_sr']:.3f}`.",
            f"- **DSR Excess (`M=10, 142`):** Ann SR `{dsr['ann_sr']:.3f}`, `N_hat={dsr['n_hat']:.2f}`, Sampling-Floor DSR `(M=142)={dsr['tiers']['sampling_floor_1_over_Tm1']['M=142']:.4f}`.",
            "",
            "## 4. Track F Empirical Multi-Asset Cost & PH-Resident WHT Drag",
            "",
            "| NAV (USD) | Legs/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in payload["diagnostics"]["V7_D5_track_f_cost_table"]:
        lines.append(
            f"| \\${row['nav_usd']:,} | {row['traded_legs_per_yr']:.1f} | {row['alpaca_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['alpaca_us_total_drag_no_qii_pct']:.3f}% | {row['ibkr_us_total_drag_qii0_pct']:.3f}% | "
            f"{row['ibkr_lse_ucits_comm_pct']:.3f}% | {row['ibkr_lse_ucits_total_drag_pct']:.3f}% |"
        )
    return "\n".join(lines) + "\n"


def run_all(
    data_dir: Path,
    results_dir: Path,
    integrity_path: Path,
    ledger_path: Path,
    allow_repeat: bool = False,
) -> dict[str, Any]:
    metrics_out = results_dir / "v7_grid_metrics.json"
    report_out = results_dir / "v7_baseline_report.md"
    if not allow_repeat and (metrics_out.exists() or report_out.exists()):
        raise FileExistsError(f"Gate 2 results already exist in {results_dir}; refusing repeat without --allow-repeat")

    manifest_path = data_dir / "MANIFEST.json"
    manifest_sha = sha256_file(manifest_path)

    if not integrity_path.is_file():
        raise FileNotFoundError(f"Gate 1B integrity report missing: {integrity_path}")
    integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
    if not integrity.get("all_checks_passed", False):
        raise RuntimeError(f"Gate 1B integrity checks have not passed in {integrity_path}")
    if integrity.get("manifest_sha256") != manifest_sha:
        raise RuntimeError(f"Stale Gate 1B integrity report: {integrity.get('manifest_sha256')} != {manifest_sha}")

    if not ledger_path.is_file():
        raise FileNotFoundError(f"Append-only TRIAL_LEDGER.json missing: {ledger_path}")
    existing_entries = json.loads(ledger_path.read_text(encoding="utf-8")).get("entries", [])
    has_v7 = any(e.get("generation") == "v7" for e in existing_entries)
    if not allow_repeat and has_v7:
        raise RuntimeError(f"TRIAL_LEDGER.json ({ledger_path}) already contains 'v7'; refusing repeat.")
    prior_m = sum(int(e.get("trial_count_added_to_M", 0)) for e in existing_entries if e.get("generation") != "v7")
    if prior_m != 132:
        raise RuntimeError(f"Expected prior cumulative M=132 in {ledger_path}, got {prior_m}")

    # 1. Load verified PRIMARY & OOS_BROAD universes + SHV cash
    all_25 = load_basket(data_dir, PRIMARY_TICKERS + OOS_BROAD_TICKERS + (CASH_TICKER,), manifest_path=manifest_path)
    primary_risky = {t: all_25[t] for t in PRIMARY_TICKERS}
    oos_risky = {t: all_25[t] for t in OOS_BROAD_TICKERS}
    cash_df = all_25[CASH_TICKER]

    # 2. Run 3x3 PRIMARY grid
    grid_full: list[dict[str, Any]] = [
        _evaluate_variant(
            primary_risky, cash_df, PRIMARY_PILLAR_WEIGHTS, PRIMARY_TICKERS, CASH_TICKER, ACTIVE_START, sigma, s_name, pairs
        )
        for sigma in SIGMA_GRID
        for (s_name, pairs) in SPEED_GRID
    ]
    centre = next(r for r in grid_full if r["is_center"])
    centre_alpha = float(centre["alpha_star"])
    centre_sig = centre["_sig"]
    fixed_alpha_bench_cagr = float(centre["bench_cagr"])

    # 3. Single locked Centre on sealed 12/12 untouched OOS_BROAD (zero grid search on OOS!)
    oos_centre = _evaluate_variant(
        oos_risky, cash_df, OOS_BROAD_PILLAR_WEIGHTS, OOS_BROAD_TICKERS, CASH_TICKER, ACTIVE_START,
        CENTRE_SIGMA, CENTRE_SPEED_NAME, CENTRE_PAIRS,
    )

    # Unmasked 100% Static Equal-Risk Parity benchmarks (PRIMARY & OOS_BROAD)
    prim_static_100 = evaluate_fixed_rp_benchmark(
        primary_risky, cash_df, PRIMARY_PILLAR_WEIGHTS, 1.0, ACTIVE_START, 40, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER
    )
    oos_static_100 = evaluate_fixed_rp_benchmark(
        oos_risky, cash_df, OOS_BROAD_PILLAR_WEIGHTS, 1.0, ACTIVE_START, 40, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER
    )
    prim_st_ex = compute_excess_returns_over_cash(prim_static_100["ledger"], cash_df)
    oos_st_ex = compute_excess_returns_over_cash(oos_static_100["ledger"], cash_df)

    # 4. Binding 21-offset anti-timing-luck sweep at Centre
    offset_rows: list[dict[str, Any]] = []
    for off in range(21):
        res_o = run_engine(
            primary_risky, cash_df, centre_sig["target_weights"], ACTIVE_START,
            "monthly_inertia", BASELINE_INERTIA, off, 21, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER,
        )
        ex_o = compute_excess_returns_over_cash(res_o["ledger"], cash_df)
        offset_rows.append(
            {
                "offset": off,
                "cagr": res_o["cagr"],
                "max_dd": res_o["max_dd"],
                "excess_sr": compute_sharpe(ex_o),
                "annualized_turnover": res_o["annualized_turnover"],
                "traded_legs_per_yr": res_o["traded_legs_per_yr"],
            }
        )
    off_cagrs = np.array([r["cagr"] for r in offset_rows], dtype=float)
    off_dds = np.array([r["max_dd"] for r in offset_rows], dtype=float)
    offset_summary = {
        "offsets": offset_rows,
        "cagr_min": float(np.min(off_cagrs)),
        "cagr_median": float(np.median(off_cagrs)),
        "cagr_max": float(np.max(off_cagrs)),
        "cagr_iqr_pp": float((np.quantile(off_cagrs, 0.75) - np.quantile(off_cagrs, 0.25)) * 100.0),
        "cagr_spread_pp": float((np.max(off_cagrs) - np.min(off_cagrs)) * 100.0),
        "max_dd_min": float(np.min(off_dds)),
        "max_dd_median": float(np.median(off_dds)),
        "max_dd_max": float(np.max(off_dds)),
    }

    # Exact zero-inertia ablation
    res_no_inertia = run_engine(
        primary_risky, cash_df, centre_sig["target_weights"], ACTIVE_START,
        "periodic_21d_exact", 0.0, 0, 21, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER,
    )

    # 5. Execution stresses (C4a T+2 3 bps, C4b T+1 6 bps, crash 10 bps — fixed base alpha*)
    def _run_stress(fill_delay: int, cost_rate: float) -> dict[str, Any]:
        s_res = run_engine(
            primary_risky, cash_df, centre_sig["target_weights"], ACTIVE_START,
            "monthly_inertia", BASELINE_INERTIA, 0, 21, cost_rate, 1.0, fill_delay, CASH_TICKER,
        )
        ex_r = compute_excess_returns_over_cash(s_res["ledger"], cash_df)
        return {
            "fill_delay": fill_delay,
            "cost_rate": cost_rate,
            "cagr": s_res["cagr"],
            "max_dd": s_res["max_dd"],
            "excess_sr": compute_sharpe(ex_r),
            "calmar": compute_calmar(s_res["ledger"]),
            "annualized_turnover": s_res["annualized_turnover"],
            "traded_legs_per_yr": s_res["traded_legs_per_yr"],
            "alpha_star_fixed": centre_alpha,
            "bracket_ok": bool(centre["bracket_ok"]),
            "bench_cagr": fixed_alpha_bench_cagr,
            "cagr_gap_pp": cagr_gap_pp(fixed_alpha_bench_cagr, s_res["cagr"]),
        }

    late_fill_res = _run_stress(fill_delay=2, cost_rate=BASELINE_COST_RATE)
    doubled_cost_res = _run_stress(fill_delay=1, cost_rate=0.0006)
    crash_10bps_res = _run_stress(fill_delay=1, cost_rate=0.0010)

    # 6. Binding C5: Hedge-fund Sleeve Complementarity vs frozen v3 SPY (8%/40d)
    v3_full = run_v3_spy_reference(data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv")
    ov_dates = sorted(
        {str(d) for d in v3_full["close_equity"].index if ACTIVE_START <= str(d) <= "2026-11-05"}
        & {str(d) for d in centre["_strat_ledger"].index}
    )
    v3_ov_ret = v3_full["daily_returns"].loc[ov_dates]
    v7_ov_ret = compute_daily_returns(centre["_strat_ledger"]).loc[ov_dates]
    v7_ov_cash = (v7_ov_ret - centre["_strat_ex"].loc[ov_dates]).loc[ov_dates]
    v3_v7_combo = compute_v3_v7_combo(v3_ov_ret, v7_ov_ret, v7_ov_cash)

    # 7. Episode Finders & 4-series Tie Tripwire
    ep_prim_own = compute_episodes_and_tripwire(centre["_strat_ledger"]["close_equity"], ACTIVE_START, initial_peak=1.0)
    ep_prim_static = compute_episodes_and_tripwire(prim_static_100["ledger"]["close_equity"], ACTIVE_START, initial_peak=1.0)
    ep_oos_own = compute_episodes_and_tripwire(oos_centre["_strat_ledger"]["close_equity"], ACTIVE_START, initial_peak=1.0)
    ep_oos_static = compute_episodes_and_tripwire(oos_static_100["ledger"]["close_equity"], ACTIVE_START, initial_peak=1.0)
    tripwires = {
        "primary_own": ep_prim_own["tripwire_status"],
        "primary_static": ep_prim_static["tripwire_status"],
        "oos_own": ep_oos_own["tripwire_status"],
        "oos_static": ep_oos_static["tripwire_status"],
    }

    # 8. Binding Scorer
    scorer_out = score_v7_gate2(
        grid_results=[_strip_private(r) for r in grid_full],
        offset_summary=offset_summary,
        late_fill_result=late_fill_res,
        doubled_cost_result=doubled_cost_res,
        v3_combo_result=v3_v7_combo,
        oos_broad_result=_strip_private(oos_centre),
        tripwires=tripwires,
    )

    # 9. Rich diagnostics (DSR, JKM/CER, sub-periods/LOCO, SGOV cash parity, Track F)
    dsr_excess = compute_dsr_report(centre["_strat_ex"], [r["_strat_ex"] for r in grid_full], cumulative_m=142, local_m=10)
    dsr_active = compute_dsr_report(centre["_active_r"], [r["_active_r"] for r in grid_full], cumulative_m=142, local_m=10)

    centre_raw = compute_daily_returns(centre["_strat_ledger"])
    bench_raw = compute_daily_returns(centre["_bench_ledger"])
    cash_ret_full = centre_raw - centre["_strat_ex"]
    act_dates = list(centre_raw.index.astype(str))
    sub_windows = {
        "gfc_2008_2009": [d for d in act_dates if "2008-05-01" <= d <= "2009-12-31"],
        "zirp_2011_2017": [d for d in act_dates if "2011-01-03" <= d <= "2017-12-29"],
        "covid_2020": [d for d in act_dates if "2020-01-02" <= d <= "2020-12-31"],
        "rate_shock_2022_2026": [d for d in act_dates if "2022-01-03" <= d <= "2026-11-27"],
    }
    subperiods = {k: _slice_series_metrics(centre_raw, bench_raw, cash_ret_full, v) for k, v in sub_windows.items()}
    loco_windows = {
        "ex_gfc_2008_2009": [d for d in act_dates if not ("2008-05-01" <= d <= "2009-12-31")],
        "ex_covid_2020": [d for d in act_dates if not ("2020-01-02" <= d <= "2020-12-31")],
        "ex_rate_shock_2022": [d for d in act_dates if not ("2022-01-03" <= d <= "2022-12-30")],
    }
    loco_metrics = {k: _slice_series_metrics(centre_raw, bench_raw, cash_ret_full, v) for k, v in loco_windows.items()}

    # Warmed-signal SGOV vs SHV cash parity (reuses already-warmed centre_sig weights!)
    sgov_df = load_ticker_csv(data_dir / "sgov_daily_adj.csv", manifest_path=manifest_path)
    sgov_common = sorted({str(d) for d in sgov_df.index} & {str(d) for d in all_25["SPY"].index})
    sgov_parity: dict[str, Any] = {}
    if len(sgov_common) > 10:
        sgov_risky = {t: all_25[t].loc[sgov_common] for t in PRIMARY_TICKERS}
        sgov_start = sgov_common[1]
        warmed_tw_shv = centre_sig["target_weights"].loc[sgov_common]
        warmed_tw_sgov = warmed_tw_shv.rename(columns={CASH_TICKER: SGOV_TICKER})
        r_sgov = run_engine(sgov_risky, sgov_df.loc[sgov_common], warmed_tw_sgov, sgov_start, "monthly_inertia", BASELINE_INERTIA, 0, 21, BASELINE_COST_RATE, 1.0, 1, SGOV_TICKER)
        r_shv_sub = run_engine(sgov_risky, cash_df.loc[sgov_common], warmed_tw_shv, sgov_start, "monthly_inertia", BASELINE_INERTIA, 0, 21, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER)
        sgov_parity = {
            "window": f"{sgov_start}..{sgov_common[-1]}",
            "sgov_cagr": r_sgov["cagr"],
            "sgov_max_dd": r_sgov["max_dd"],
            "shv_cagr": r_shv_sub["cagr"],
            "shv_max_dd": r_shv_sub["max_dd"],
        }

    # Huang et al. (2020) TSH (always-long static RP) & CVOL (8% Stage-2 vol-capped RP with f===1, zero trend!)
    cvol_tw_mat = np.full((len(all_25["SPY"]), len(PRIMARY_TICKERS) + 1), np.nan, dtype=float)
    close_m = np.column_stack([primary_risky[t]["close"].to_numpy(dtype=float) for t in PRIMARY_TICKERS])
    ret_m = np.zeros_like(close_m)
    ret_m[1:] = (close_m[1:] / close_m[:-1]) - 1.0
    p_vec = np.array([PRIMARY_PILLAR_WEIGHTS[t] for t in PRIMARY_TICKERS], dtype=float)
    av_df = centre_sig["ann_vol"]
    for i in range(60, len(ret_m)):
        av = av_df.iloc[i].to_numpy(dtype=float)
        w1 = IDM_FIXED * CENTRE_SIGMA * (p_vec / av)
        r_w = ret_m[i - 59 : i + 1]
        cov_m = (252.0 / 60.0) * (r_w.T @ r_w)
        vp = float(np.sqrt(max(0.0, float(w1 @ cov_m @ w1))))
        w_v = (min(1.0, CENTRE_SIGMA / vp) if vp > 1e-12 else 1.0) * w1
        s_t = float(np.sum(w_v))
        w_f = (w_v / s_t) if s_t > 1.0 else w_v
        cvol_tw_mat[i, :-1] = w_f
        cvol_tw_mat[i, -1] = max(0.0, 1.0 - float(np.sum(w_f)))
    cvol_tw_df = pd.DataFrame(cvol_tw_mat, index=all_25["SPY"].index, columns=list(PRIMARY_TICKERS) + [CASH_TICKER])
    res_cvol = run_engine(primary_risky, cash_df, cvol_tw_df, ACTIVE_START, "monthly_inertia", BASELINE_INERTIA, 0, 21, BASELINE_COST_RATE, 1.0, 1, CASH_TICKER)
    cvol_ex = compute_excess_returns_over_cash(res_cvol["ledger"], cash_df)
    huang_diag = {
        "tsh_static_rp": {
            "cagr": prim_static_100["cagr"],
            "max_dd": prim_static_100["max_dd"],
            "excess_sr": compute_sharpe(prim_st_ex),
            "annualized_turnover": prim_static_100["annualized_turnover"],
        },
        "cvol_8pct_no_trend": {
            "cagr": res_cvol["cagr"],
            "max_dd": res_cvol["max_dd"],
            "excess_sr": compute_sharpe(cvol_ex),
            "annualized_turnover": res_cvol["annualized_turnover"],
        },
    }

    track_f = compute_track_f_multi_asset_table(centre["_strat_ledger"], cash_ticker=CASH_TICKER)

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v7.0.md",
        "run_timestamp_utc": datetime.now(UTC).isoformat(),
        "manifest_sha256": manifest_sha,
        "integrity_all_checks_passed": True,
        "cumulative_M": 142,
        "scorer": scorer_out,
        "primary_grid": [_strip_private(r) for r in grid_full],
        "oos_broad_centre": _strip_private(oos_centre),
        "benchmarks_unmasked": {
            "primary_static_rp_100pct": {
                "cagr": prim_static_100["cagr"],
                "max_dd": prim_static_100["max_dd"],
                "excess_sr": compute_sharpe(prim_st_ex),
                "annualized_turnover": prim_static_100["annualized_turnover"],
            },
            "oos_static_rp_100pct": {
                "cagr": oos_static_100["cagr"],
                "max_dd": oos_static_100["max_dd"],
                "excess_sr": compute_sharpe(oos_st_ex),
                "annualized_turnover": oos_static_100["annualized_turnover"],
            },
        },
        "stresses": {
            "late_fill_t2_3bps": late_fill_res,
            "doubled_cost_t1_6bps": doubled_cost_res,
            "crash_10bps": crash_10bps_res,
        },
        "v3_v7_combo": v3_v7_combo,
        "diagnostics": {
            "V7_D1_dsr_excess": dsr_excess,
            "V7_D1_dsr_active": dsr_active,
            "V7_D2_statistical_tests": {
                "primary_vs_matched_bench": {
                    "jkm": compute_jkm_sharpe_test(centre["_strat_ex"], centre["_bench_ex"]),
                    "cer_pp": compute_cer_diff_pp(centre["_strat_ex"], centre["_bench_ex"]),
                },
                "oos_vs_matched_bench": {
                    "jkm": compute_jkm_sharpe_test(oos_centre["_strat_ex"], oos_centre["_bench_ex"]),
                    "cer_pp": compute_cer_diff_pp(oos_centre["_strat_ex"], oos_centre["_bench_ex"]),
                },
            },
            "V7_D3_21_offset_sweep": offset_summary,
            "V7_D3_zero_inertia_ablation": {
                "cagr": res_no_inertia["cagr"],
                "max_dd": res_no_inertia["max_dd"],
                "annualized_turnover": res_no_inertia["annualized_turnover"],
                "traded_legs_per_yr": res_no_inertia["traded_legs_per_yr"],
            },
            "V7_D4_subperiods_vs_matched_bench": subperiods,
            "V7_D4_loco_vs_matched_bench": loco_metrics,
            "V7_D4_episodes": {
                "primary_own": ep_prim_own,
                "primary_static": ep_prim_static,
                "oos_own": ep_oos_own,
                "oos_static": ep_oos_static,
            },
            "V7_D5_sgov_parity": sgov_parity,
            "V7_D5_track_f_cost_table": track_f,
            "V7_D6_huang_tsh_cvol": huang_diag,
        },
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(metrics_out, json.dumps(payload, indent=2, allow_nan=False) + "\n")
    atomic_write_text(report_out, _render_markdown_report(payload))

    new_m = append_trial_ledger(
        ledger_path,
        {
            "generation": "v7",
            "strategy": "sleeve2_broad_multi_asset_continuous_ewmac_two_stage_rp_monthly_inertia",
            "date": datetime.now(UTC).isoformat(),
            "markets": {
                "primary": list(PRIMARY_TICKERS) + [CASH_TICKER],
                "oos_broad": list(OOS_BROAD_TICKERS) + [CASH_TICKER],
                "parity_substitute": [SGOV_TICKER],
            },
            "sample_window": f"{centre['first_trading_date']}..{centre['last_trading_date']}",
            "trial_count_added_to_M": 10,
            "breakdown": {"primary_grid": 9, "oos_broad_centre": 1},
            "verdict": scorer_out["global_verdict"],
            "manifest_sha256": manifest_sha,
            "metrics_json_sha256": sha256_file(metrics_out),
            "report_md_sha256": sha256_file(report_out),
        },
        allow_repeat=allow_repeat,
    )
    if new_m != 142:
        raise RuntimeError(f"Expected cumulative M=142 after v7 append, got {new_m}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis v7 single-shot frozen Gate 2 runner.")
    parser.add_argument("--data-dir", type=Path, default=Path("v7/data"))
    parser.add_argument("--results-dir", type=Path, default=Path("v7/results"))
    parser.add_argument("--integrity-path", type=Path, default=Path("v7/integrity_metrics.json"))
    parser.add_argument("--ledger-path", type=Path, default=Path("v7/TRIAL_LEDGER.json"))
    parser.add_argument("--allow-repeat", action="store_true")
    args = parser.parse_args()
    out = run_all(args.data_dir, args.results_dir, args.integrity_path, args.ledger_path, allow_repeat=args.allow_repeat)
    print(f"Genesis v7 Gate 2 Verdict: {out['scorer']['global_verdict']}")


if __name__ == "__main__":
    main()
