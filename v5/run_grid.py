"""Single-shot frozen Gate 2 runner for Genesis v5 (SPEC_v5.0.md).

Computes:
- Binding 3x3 MAIN grid (SPY/IEF/GLD + BIL, 2007-09-04..2026-11-27) + DD-matched benchmarks
- Binding Centre stresses (T+2 late fill, 6 bps doubled cost) + informational 10 bps spread
- Binding Criterion 5: 45-year Pre-ETF OOS (1962-04-02..2007-12-31)
- Binding Episode Finder & 1e-9 Tie Tripwire
- Informational V5-D1..V5-D7 diagnostics (DSR/DIR, JKM/CER, sub-periods/LOCO,
  NTZ-edge vs center ablation, 21-offset timing luck, v3 overlap + SGOV/SHY parity,
  USD Ireland UCITS mirror, and empirical Track F $200/$10k/$25k/$60k fee+WHT audit)
- Append-only update to v5/TRIAL_LEDGER.json (cumulative M = 113 + 9 = 122)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v5.benchmark import evaluate_fixed_benchmark, solve_benchmark
from v5.data_loader import load_basket, load_ticker_csv
from v5.diagnostics import (
    compute_demiguel_delta_cer_pp,
    compute_dsr_table,
    compute_jkm_delta_sr,
    compute_subperiod_and_loco_stats,
    compute_track_f_cost_table,
)
from v5.episodes import compute_episodes_and_tripwire
from v5.metrics import (
    cagr_gap_pp,
    compute_active_returns,
    compute_annualized_turnover,
    compute_annualized_vol,
    compute_cagr,
    compute_calmar,
    compute_daily_returns,
    compute_excess_returns_over_cash,
    compute_max_dd_duration,
    compute_max_drawdown,
    compute_multi_asset_exposure_stats,
    compute_sharpe,
    compute_sortino,
    compute_tail_and_vol_stability,
)
from v5.portfolio_engine import run_engine
from v5.portfolio_signal import compute_stage2_weights
from v5.pre_etf_oos import compute_synthetic_10y_treasury_returns, run_pre_etf_backtest
from v5.scorer import score_v5_gate2
from v5.v3_reference import run_v3_spy_reference
from v5.validation import ZERO_STD_EPS, assert_exact_date_alignment, atomic_write_text, sha256_file

MAIN_RISKY_TICKERS: tuple[str, ...] = ("SPY", "IEF", "GLD")
MAIN_CASH_TICKER: str = "BIL"
MAIN_BASE_WEIGHTS: dict[str, float] = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
MAIN_ACTIVE_START: str = "2007-09-04"
MAIN_ACTIVE_END: str = "2026-11-27"

UCITS_RISKY_TICKERS: tuple[str, ...] = ("CSPX.L", "IDTM.L", "IGLN.L")
UCITS_CASH_TICKER: str = "IB01.L"
UCITS_BASE_WEIGHTS: dict[str, float] = {"CSPX.L": 0.50, "IDTM.L": 0.30, "IGLN.L": 0.20}
UCITS_ACTIVE_START: str = "2019-06-03"

PRE_ETF_ACTIVE_START: str = "1962-04-02"
PRE_ETF_ACTIVE_END: str = "2007-12-31"

SIGMA_GRID: tuple[float, ...] = (0.07, 0.08, 0.09)
WINDOW_GRID: tuple[int, ...] = (20, 40, 60)
CENTRE_SIGMA: float = 0.08
CENTRE_WINDOW: int = 40
BASELINE_COST_RATE: float = 0.0003
BASELINE_BUFFER: float = 0.05


def _json_sanitize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_sanitize(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        if not math.isfinite(val):
            return None
        return val
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    return obj


def _verify_manifest_file(file_path: Path, manifest_path: Path) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_meta = manifest.get("files", {})
    fname = file_path.name
    if fname not in files_meta:
        raise ValueError(f"File '{fname}' is missing from {manifest_path}")
    actual_sha = sha256_file(file_path)
    expected_sha = files_meta[fname]["sha256"]
    if actual_sha != expected_sha:
        raise ValueError(f"SHA-256 mismatch for '{fname}': expected {expected_sha}, got {actual_sha}")


def _load_pre_etf_inputs(data_dir: Path, manifest_path: Path) -> tuple[pd.Series, pd.Series, pd.Series]:
    kf_path = data_dir / "kf_daily_factors.csv"
    dgs10_path = data_dir / "fred_dgs10.csv"
    dtb3_path = data_dir / "fred_dtb3.csv"
    for p in (kf_path, dgs10_path, dtb3_path):
        _verify_manifest_file(p, manifest_path)

    kf_df = pd.read_csv(kf_path)
    if "eq_total_return" in kf_df.columns:
        eq_ret = pd.Series(
            kf_df["eq_total_return"].astype(float).to_numpy(dtype=float),
            index=pd.Index([str(d) for d in kf_df["date"]], name="date"),
            name="EQ",
        )
    else:
        eq_vals = (kf_df["Mkt-RF"].astype(float) + kf_df["RF"].astype(float)) / 100.0
        eq_ret = pd.Series(
            eq_vals.to_numpy(dtype=float),
            index=pd.Index([str(d) for d in kf_df["date"]], name="date"),
            name="EQ",
        )

    dgs10_df = pd.read_csv(dgs10_path)
    dgs10_col = "dgs10_pct" if "dgs10_pct" in dgs10_df.columns else "DGS10"
    dgs10_s = pd.Series(
        dgs10_df[dgs10_col].astype(float).to_numpy(dtype=float),
        index=pd.Index([str(d) for d in dgs10_df["date"]], name="date"),
        name="DGS10",
    )
    bond_ret = compute_synthetic_10y_treasury_returns(dgs10_s)

    dtb3_df = pd.read_csv(dtb3_path)
    dtb3_col = "dtb3_pct" if "dtb3_pct" in dtb3_df.columns else "DTB3"
    dtb3_s = pd.Series(
        dtb3_df[dtb3_col].astype(float).to_numpy(dtype=float),
        index=pd.Index([str(d) for d in dtb3_df["date"]], name="date"),
        name="DTB3",
    )
    return eq_ret, bond_ret, dtb3_s


def _slice_series_metrics(daily_returns: pd.Series, cash_returns: pd.Series) -> dict[str, float]:
    n = len(daily_returns)
    if n < 2:
        raise ValueError("Need at least 2 observations for slice metrics")
    r_sub = daily_returns.astype(float).to_numpy(dtype=float)
    ex_r = r_sub - cash_returns.loc[daily_returns.index].astype(float).to_numpy(dtype=float)
    nav = np.cumprod(1.0 + r_sub)
    peaks = np.maximum(1.0, np.maximum.accumulate(nav))
    max_dd = float(np.max((peaks - nav) / peaks))
    cagr = float(nav[-1] ** (252.0 / float(n)) - 1.0)
    return {
        "trading_days": n,
        "cagr": cagr,
        "max_dd": max_dd,
        "calmar": 0.0 if max_dd <= 0.0 else float(cagr / max_dd),
        "ann_vol": compute_annualized_vol(r_sub),
        "excess_sr": compute_sharpe(ex_r),
        "sortino": compute_sortino(ex_r),
    }


def _evaluate_main_variant(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    sigma: float,
    vol_window: int,
) -> dict[str, Any]:
    sig = compute_stage2_weights(
        risky_frames=risky_frames,
        base_weights=MAIN_BASE_WEIGHTS,
        target_vol=sigma,
        vol_window=vol_window,
        cash_ticker=MAIN_CASH_TICKER,
    )
    strat = run_engine(
        risky_frames=risky_frames,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=MAIN_ACTIVE_START,
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
    )
    bench = solve_benchmark(
        risky_frames=risky_frames,
        cash_df=cash_df,
        base_weights=MAIN_BASE_WEIGHTS,
        target_max_dd=strat["max_dd"],
        start_date=MAIN_ACTIVE_START,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
        rebalance_mode="daily_ntz_edge",
    )

    strat_ledger = strat["ledger"]
    bench_ledger = bench["ledger"]
    strat_raw = compute_daily_returns(strat_ledger)
    bench_raw = compute_daily_returns(bench_ledger)
    strat_ex = compute_excess_returns_over_cash(strat_ledger, cash_df)
    bench_ex = compute_excess_returns_over_cash(bench_ledger, cash_df)
    active_r = compute_active_returns(strat_ledger, bench_ledger)

    gap_pp = cagr_gap_pp(bench["bench_cagr"], strat["cagr"])
    exposure = compute_multi_asset_exposure_stats(strat_ledger, MAIN_RISKY_TICKERS, cash_ticker=MAIN_CASH_TICKER)
    tail = compute_tail_and_vol_stability(strat_ledger)
    is_centre = (abs(sigma - CENTRE_SIGMA) < 1e-12) and (vol_window == CENTRE_WINDOW)

    return {
        "variant_id": f"v{int(round(sigma * 100))}_w{vol_window}",
        "target_vol": sigma,
        "vol_window": vol_window,
        "is_center": is_centre,
        "trading_days": strat["trading_days"],
        "first_trading_date": strat["first_trading_date"],
        "last_trading_date": strat["last_trading_date"],
        "cagr": strat["cagr"],
        "max_dd": strat["max_dd"],
        "ann_vol": compute_annualized_vol(strat_raw),
        "excess_sr": compute_sharpe(strat_ex),
        "sortino": compute_sortino(strat_ex),
        "calmar": compute_calmar(strat_ledger),
        "max_dd_duration": compute_max_dd_duration(strat_ledger),
        "annualized_turnover": strat["annualized_turnover"],
        "alpha_star": bench["alpha_star"],
        "bracket_ok": bench["bracket_ok"],
        "bracket_status": bench["bracket_status"],
        "bench_cagr": bench["bench_cagr"],
        "bench_max_dd": bench["bench_max_dd"],
        "bench_turnover": bench["bench_turnover"],
        "bench_excess_sr": compute_sharpe(bench_ex),
        "cagr_gap_pp": gap_pp,
        "active_ir": compute_sharpe(active_r),
        "exposure": exposure,
        "tail": tail,
        "_strat_ledger": strat_ledger,
        "_bench_ledger": bench_ledger,
        "_strat_raw": strat_raw,
        "_bench_raw": bench_raw,
        "_strat_ex": strat_ex,
        "_bench_ex": bench_ex,
        "_active_r": active_r,
    }


def append_trial_ledger(
    ledger_path: Path | str,
    manifest_sha256: str,
    metrics_sha256: str,
    report_sha256: str,
    verdict: str,
    sample_window: str,
    breakdown: dict[str, int] | None = None,
    informational_runs: dict[str, int] | None = None,
) -> int:
    """Append v5's 9 grid trials to TRIAL_LEDGER.json and return cumulative M."""
    p = Path(ledger_path)
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8"))
    else:
        data = {
            "schema_version": "1.0",
            "policy": "Append-only cumulative trial ledger per Bailey & Lopez de Prado (2014) Endnote 1.",
            "entries": [],
        }

    entries = data.get("entries", [])
    if any(e.get("generation") == "v5" for e in entries):
        raise RuntimeError(f"TRIAL_LEDGER.json ({p}) already contains a 'v5' entry; refusing duplicate write.")

    prior_m = sum(int(e.get("trial_count_added_to_M", 0)) for e in entries)
    new_entry = {
        "generation": "v5",
        "strategy": "two_stage_multi_asset_vol_target_50_30_20_daily_ntz_edge",
        "date": datetime.now(timezone.utc).isoformat(),
        "markets": {
            "main": ["SPY", "IEF", "GLD", "BIL"],
            "pre_etf_oos": ["EQ", "BD10Y", "TBILL3M"],
            "ucits_mirror": ["CSPX.L", "IDTM.L", "IGLN.L", "IB01.L"],
            "parity_substitutes": ["SGOV", "SHY"],
        },
        "sample_window": sample_window,
        "trial_count_added_to_M": 9,
        "breakdown": breakdown or {"main_grid": 9},
        "informational_stress_and_ablation_runs": informational_runs or {},
        "verdict": verdict,
        "manifest_sha256": manifest_sha256,
        "metrics_json_sha256": metrics_sha256,
        "report_md_sha256": report_sha256,
    }
    entries.append(new_entry)
    data["entries"] = entries
    atomic_write_text(p, json.dumps(data, indent=2) + "\n")
    return prior_m + 9


def _build_markdown_report(summary: dict[str, Any]) -> str:
    scorer = summary["scorer"]
    gates = scorer["gates"]
    grid = summary["main_grid"]
    centre = next(r for r in grid if r["is_center"])
    pre_etf = summary["pre_etf_oos"]
    ucits = summary["diagnostics"]["V5_D6_ucits_mirror"]
    ablation = summary["diagnostics"]["V5_D4_rebalance_ablation"]
    timing = summary["diagnostics"]["V5_D4_periodic_21d_sweep"]
    v3_cmp = summary["diagnostics"]["V5_D5_v3_and_substitutes"]
    track_f = summary["diagnostics"]["V5_D7_track_f_cost_table"]
    dsr_ex = summary["diagnostics"]["V5_D1_dsr_excess"]

    lines = [
        "# Genesis v5 — Baseline & Gate 2 Verification Report",
        "",
        f"> **Global Gate 2 Verdict:** `{scorer['global_verdict']}`",
        f"> **Sample (`MAIN`):** `{centre['first_trading_date']}..{centre['last_trading_date']}` (`{centre['trading_days']}` trading days) | **Cumulative Trials `M`:** `{summary['cumulative_M']}`",
        f"> **Data Manifest SHA-256:** `{summary['manifest_sha256']}`",
        "",
        "## 1. Binding Gate 2 Scorecard (`SPEC_v5.0.md` Section 4)",
        "",
        "| Gate | Description | Measured | Threshold | Result |",
        "|---|---|---|---|---|",
        f"| **C1** | Centre `(8%/40d)` Max DD | `{gates['C1_max_dd']['value'] * 100:.2f}%` | `<= 15.00%` | `{'PASS' if gates['C1_max_dd']['passed'] else 'FAIL'}` |",
        f"| **C2a** | Centre CAGR gap vs DD-matched Static `50/30/20` (`α*={centre['alpha_star']:.4f}`) | `{gates['C2a_centre_gap']['value_pp']:+.2f} pp` | `<= 0.00 pp` | `{'PASS' if gates['C2a_centre_gap']['passed'] else 'FAIL'}` |",
        f"| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `{gates['C2b_plateau']['n_passed']} / 9` | `>= 7 / 9` | `{'PASS' if gates['C2b_plateau']['passed'] else 'FAIL'}` |",
        f"| **C3** | Centre Annualized Two-Way Turnover | `{gates['C3_turnover']['value'] * 100:.2f}%/yr` | `<= 150.00%/yr` | `{'PASS' if gates['C3_turnover']['passed'] else 'FAIL'}` |",
        f"| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `{gates['C4a_late_fill']['max_dd'] * 100:.2f}%`, gap `{gates['C4a_late_fill']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4a_late_fill']['passed'] else 'FAIL'}` |",
        f"| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `{gates['C4b_doubled_cost']['max_dd'] * 100:.2f}%`, gap `{gates['C4b_doubled_cost']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4b_doubled_cost']['passed'] else 'FAIL'}` |",
        f"| **C5** | 45-Yr Pre-ETF OOS (`1962-04-02..2007-12-31`, `62.5% EQ / 37.5% BD10Y`) | v5 DD `{pre_etf['v5_max_dd'] * 100:.2f}%` vs Static `{pre_etf['static_max_dd'] * 100:.2f}%`, Excess SR `{pre_etf['v5_excess_sr']:.3f}` | `v5 DD < Static DD`, `SR > 0` | `{'PASS' if gates['C5_pre_etf_oos']['passed'] else 'FAIL'}` |",
        f"| **Tripwire** | Episode Depth Tie Tripwire (`> 1e-9`) | Own `{gates['tie_tripwire']['strategy_own']}`, Static `{gates['tie_tripwire']['static_basket']}` | `CLEAR` | `{'PASS' if gates['tie_tripwire']['passed'] else 'FAIL'}` |",
        "",
        "## 2. `3×3` Grid Performance Summary (`MAIN`, `3 bps`/side)",
        "",
        "| Variant | `σ_tgt` | `N` | CAGR | Max DD | Excess SR | Calmar | Turnover | `α*` | Bench CAGR | CAGR Gap | Plateau |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in grid:
        plat_ok = r["bracket_ok"] and (r["max_dd"] <= 0.18 + 1e-12) and (r["cagr_gap_pp"] <= 1.0 + 1e-12)
        tag = f"**{r['variant_id']}**" if r["is_center"] else r["variant_id"]
        lines.append(
            f"| {tag} | {r['target_vol'] * 100:.0f}% | {r['vol_window']}d | "
            f"{r['cagr'] * 100:.2f}% | {r['max_dd'] * 100:.2f}% | {r['excess_sr']:.3f} | "
            f"{r['calmar']:.3f} | {r['annualized_turnover'] * 100:.2f}% | {r['alpha_star']:.4f} | "
            f"{r['bench_cagr'] * 100:.2f}% | {r['cagr_gap_pp']:+.2f} pp | {'PASS' if plat_ok else 'FAIL'} |"
        )

    lines.extend(
        [
            "",
            "## 3. Rebalancing, Timing Luck & Stress Diagnostics (`V5-D4`, `10 bps` Crash)",
            "",
            f"- **NTZ Edge vs Center Ablation:** Edge CAGR `{ablation['edge']['cagr'] * 100:.2f}%`, Max DD `{ablation['edge']['max_dd'] * 100:.2f}%`, Turnover `{ablation['edge']['annualized_turnover'] * 100:.2f}%/yr`, Rebalances `{ablation['edge']['rebalance_count']}` vs Center CAGR `{ablation['center']['cagr'] * 100:.2f}%`, Max DD `{ablation['center']['max_dd'] * 100:.2f}%`, Turnover `{ablation['center']['annualized_turnover'] * 100:.2f}%/yr`, Rebalances `{ablation['center']['rebalance_count']}` (Turnover saved: `{ablation['turnover_saved_pct_pts']:.2f} pp/yr`).",
            f"- **21-Offset `periodic_21d` Timing-Luck Range:** CAGR `{timing['cagr_min'] * 100:.2f}%..{timing['cagr_max'] * 100:.2f}%` (IQR `{timing['cagr_iqr_pp']:.2f} pp`, Spread `{timing['cagr_spread_pp']:.2f} pp`), Max DD `{timing['max_dd_min'] * 100:.2f}%..{timing['max_dd_max'] * 100:.2f}%`.",
            f"- **Crash Spread (`10 bps`):** CAGR `{summary['stresses']['crash_10bps']['cagr'] * 100:.2f}%`, Max DD `{summary['stresses']['crash_10bps']['max_dd'] * 100:.2f}%`, Gap vs Base Static `{summary['stresses']['crash_10bps']['cagr_gap_pp']:+.2f} pp`.",
            "",
            "## 4. `v3` Overlap (`2007-09-04..2026-11-05`) & Ireland UCITS Mirror (`2019-06-03..2026-11-27`)",
            "",
            f"- **`v5` vs `v3 SPY (8%/40d)` Overlap (`{v3_cmp['v3_overlap']['trading_days']}` days):** `v5` CAGR `{v3_cmp['v5_overlap']['cagr'] * 100:.2f}%` / DD `{v3_cmp['v5_overlap']['max_dd'] * 100:.2f}%` / Excess SR `{v3_cmp['v5_overlap']['excess_sr']:.3f}` vs `v3` CAGR `{v3_cmp['v3_overlap']['cagr'] * 100:.2f}%` / DD `{v3_cmp['v3_overlap']['max_dd'] * 100:.2f}%` / Excess SR `{v3_cmp['v3_overlap']['excess_sr']:.3f}`.",
            f"- **Ireland USD UCITS (`CSPX.L/IDTM.L/IGLN.L+IB01.L`, `{ucits['ucits']['trading_days']}` days):** UCITS CAGR `{ucits['ucits']['cagr'] * 100:.2f}%` / DD `{ucits['ucits']['max_dd'] * 100:.2f}%` / Turnover `{ucits['ucits']['annualized_turnover'] * 100:.2f}%/yr` vs US ETF Same-Window CAGR `{ucits['us_same_window']['cagr'] * 100:.2f}%` / DD `{ucits['us_same_window']['max_dd'] * 100:.2f}%`.",
            f"- **DSR Excess (`M={9}, {122}`):** Ann SR `{dsr_ex['ann_sr']:.3f}`, `N_hat={dsr_ex['n_hat']:.2f}` (`fallback_psr0={dsr_ex['n_hat_le_2_fallback_psr0']}`), Sampling-Floor DSR `(M=122)={dsr_ex['tiers']['sampling_floor_1_over_Tm1']['M=122']:.4f}`.",
            "",
            "## 5. Track F Empirical Broker & PH-Resident WHT Drag (`V5-D7`)",
            "",
            "| NAV (USD) | Events/yr | Alpaca US (QII=0%) | Alpaca US (No-QII 25%) | IBKR US (QII=0%) | IBKR LSE UCITS Comm | IBKR LSE UCITS Total |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in track_f:
        lines.append(
            f"| \\${row['nav_usd']:,} | {row['non0_rebalance_events_per_yr']:.2f} | "
            f"{row['alpaca_us_total_drag_qii0_pct']:.3f}% | {row['alpaca_us_total_drag_no_qii_pct']:.3f}% | "
            f"{row['ibkr_us_total_drag_qii0_pct']:.3f}% | {row['ibkr_lse_ucits_comm_pct']:.3f}% | "
            f"{row['ibkr_lse_ucits_total_drag_pct']:.3f}% |"
        )
    lines.append("")
    return "\n".join(lines)


def run_all(
    data_dir: Path,
    results_dir: Path,
    integrity_path: Path,
    ledger_path: Path,
    allow_repeat: bool = False,
) -> dict[str, Any]:
    metrics_out = results_dir / "v5_grid_metrics.json"
    report_out = results_dir / "v5_baseline_report.md"
    if not allow_repeat and (metrics_out.exists() or report_out.exists()):
        raise FileExistsError(
            f"Gate 2 results already exist in {results_dir}. Re-running violates one-shot governance; "
            "pass --allow-repeat only for verified audit reproduction."
        )

    manifest_path = data_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json missing: {manifest_path}")
    manifest_sha = sha256_file(manifest_path)

    if not integrity_path.is_file():
        raise FileNotFoundError(f"Gate 1B integrity report missing: {integrity_path}")
    integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
    if not integrity.get("all_checks_passed", False):
        raise RuntimeError(f"Gate 1B integrity checks have not passed in {integrity_path}")
    if integrity.get("manifest_sha256") != manifest_sha:
        raise RuntimeError(
            f"Stale Gate 1B integrity report: integrity manifest_sha256={integrity.get('manifest_sha256')} "
            f"!= current {manifest_sha}"
        )

    if not allow_repeat and ledger_path.is_file():
        existing = json.loads(ledger_path.read_text(encoding="utf-8")).get("entries", [])
        if any(e.get("generation") == "v5" for e in existing):
            raise RuntimeError(f"TRIAL_LEDGER.json ({ledger_path}) already contains 'v5'; refusing repeat.")

    # 1. Load verified MAIN universe
    main_all = load_basket(
        data_dir,
        MAIN_RISKY_TICKERS + (MAIN_CASH_TICKER,),
        manifest_path=manifest_path,
    )
    main_risky = {t: main_all[t] for t in MAIN_RISKY_TICKERS}
    main_cash = main_all[MAIN_CASH_TICKER]

    # 2. Run 3x3 MAIN grid + matched static bisections
    grid_full: list[dict[str, Any]] = []
    for sigma in SIGMA_GRID:
        for win in WINDOW_GRID:
            grid_full.append(_evaluate_main_variant(main_risky, main_cash, sigma, win))

    centre = next(r for r in grid_full if r["is_center"])
    centre_alpha = float(centre["alpha_star"])

    # Unmasked 100% static 50/30/20 + BIL and 100% SPY reference benchmarks
    static_100 = evaluate_fixed_benchmark(
        risky_frames=main_risky,
        cash_df=main_cash,
        base_weights=MAIN_BASE_WEIGHTS,
        alpha=1.0,
        start_date=MAIN_ACTIVE_START,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
        rebalance_mode="daily_ntz_edge",
    )
    spy_100 = evaluate_fixed_benchmark(
        risky_frames={"SPY": main_all["SPY"]},
        cash_df=main_cash,
        base_weights={"SPY": 1.0},
        alpha=1.0,
        start_date=MAIN_ACTIVE_START,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
        rebalance_mode="daily_ntz_edge",
    )

    static_100_ledger = static_100["ledger"]
    spy_100_ledger = spy_100["ledger"]
    static_100_ex = compute_excess_returns_over_cash(static_100_ledger, main_cash)
    spy_100_ex = compute_excess_returns_over_cash(spy_100_ledger, main_cash)
    static_100_raw = compute_daily_returns(static_100_ledger)
    spy_100_raw = compute_daily_returns(spy_100_ledger)

    # 3. Binding Stress Runs on Centre (DEC-4: fixed base alpha* and base 3 bps benchmark)
    centre_sig = compute_stage2_weights(
        risky_frames=main_risky,
        base_weights=MAIN_BASE_WEIGHTS,
        target_vol=CENTRE_SIGMA,
        vol_window=CENTRE_WINDOW,
        cash_ticker=MAIN_CASH_TICKER,
    )
    fixed_alpha_bench = evaluate_fixed_benchmark(
        risky_frames=main_risky,
        cash_df=main_cash,
        base_weights=MAIN_BASE_WEIGHTS,
        alpha=centre_alpha,
        start_date=MAIN_ACTIVE_START,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
        rebalance_mode="daily_ntz_edge",
    )

    def _run_stress(fill_delay: int, cost_rate: float) -> dict[str, Any]:
        s_res = run_engine(
            risky_frames=main_risky,
            cash_df=main_cash,
            target_weights=centre_sig["target_weights"],
            start_date=MAIN_ACTIVE_START,
            rebalance_mode="daily_ntz_edge",
            rebalance_buffer=BASELINE_BUFFER,
            cost_rate=cost_rate,
            fill_delay=fill_delay,
            cash_ticker=MAIN_CASH_TICKER,
        )
        ex_r = compute_excess_returns_over_cash(s_res["ledger"], main_cash)
        return {
            "fill_delay": fill_delay,
            "cost_rate": cost_rate,
            "cagr": s_res["cagr"],
            "max_dd": s_res["max_dd"],
            "excess_sr": compute_sharpe(ex_r),
            "calmar": compute_calmar(s_res["ledger"]),
            "annualized_turnover": s_res["annualized_turnover"],
            "alpha_star_fixed": centre_alpha,
            "bracket_ok": bool(centre["bracket_ok"]),
            "bench_cagr": fixed_alpha_bench["cagr"],
            "cagr_gap_pp": cagr_gap_pp(fixed_alpha_bench["cagr"], s_res["cagr"]),
        }

    late_fill_res = _run_stress(fill_delay=2, cost_rate=BASELINE_COST_RATE)
    doubled_cost_res = _run_stress(fill_delay=1, cost_rate=0.0006)
    crash_10bps_res = _run_stress(fill_delay=1, cost_rate=0.0010)

    # 4. Binding Criterion 5: 45-year Pre-ETF OOS (1962-04-02..2007-12-31)
    eq_ret, bond_ret, dtb3_pct = _load_pre_etf_inputs(data_dir, manifest_path)
    pre_etf_res = run_pre_etf_backtest(
        eq_ret=eq_ret,
        bond_ret=bond_ret,
        dtb3_pct=dtb3_pct,
        active_start_date=PRE_ETF_ACTIVE_START,
        active_end_date=PRE_ETF_ACTIVE_END,
        target_vol=CENTRE_SIGMA,
        vol_window=CENTRE_WINDOW,
        cost_rate=BASELINE_COST_RATE,
        rebalance_buffer=BASELINE_BUFFER,
        fill_delay=1,
    )

    # 5. Episode Finder & Tie Tripwire
    ep_own = compute_episodes_and_tripwire(centre["_strat_ledger"]["close_equity"], start_date=MAIN_ACTIVE_START, initial_peak=1.0)
    ep_static = compute_episodes_and_tripwire(static_100_ledger["close_equity"], start_date=MAIN_ACTIVE_START, initial_peak=1.0)
    tripwires = {
        "strategy_own": ep_own["tripwire_status"],
        "static_basket": ep_static["tripwire_status"],
    }

    # 6. Binding Scorer
    grid_for_scorer = [{k: v for k, v in r.items() if not k.startswith("_")} for r in grid_full]
    scorer_res = score_v5_gate2(
        grid_results=grid_for_scorer,
        late_fill_result=late_fill_res,
        doubled_cost_result=doubled_cost_res,
        pre_etf_oos_result=pre_etf_res,
        tripwires=tripwires,
    )

    # 7. Diagnostics V5-D1 .. V5-D7
    ex_mat = np.column_stack([r["_strat_ex"].to_numpy(dtype=float) for r in grid_full])
    act_mat = np.column_stack([r["_active_r"].to_numpy(dtype=float) for r in grid_full])
    d1_dsr_excess = compute_dsr_table(centre["_strat_ex"], ex_mat, m_values=(9, 122))
    d1_dsr_active = compute_dsr_table(centre["_active_r"], act_mat, m_values=(9, 122))

    d2_tests = {
        "vs_matched_bench_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], centre["_bench_ex"]),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], centre["_bench_raw"]),
        },
        "vs_static_100_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], static_100_ex),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], static_100_raw),
        },
        "vs_spy_100_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], spy_100_ex),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], spy_100_raw),
        },
    }

    d3_vs_static = compute_subperiod_and_loco_stats(
        centre["_strat_ledger"], static_100_ledger, main_cash, centre["_strat_ex"], static_100_ex
    )
    d3_vs_matched = compute_subperiod_and_loco_stats(
        centre["_strat_ledger"], centre["_bench_ledger"], main_cash, centre["_strat_ex"], centre["_bench_ex"]
    )
    d3_bundle = {
        "vs_static_100": d3_vs_static,
        "vs_matched_bench": d3_vs_matched,
        "episodes_strategy_own": ep_own,
        "episodes_static_100": ep_static,
    }

    # V5-D4: Center ablation & 21-offset periodic sweep + monthly check
    center_rebal_res = run_engine(
        risky_frames=main_risky,
        cash_df=main_cash,
        target_weights=centre_sig["target_weights"],
        start_date=MAIN_ACTIVE_START,
        rebalance_mode="daily_center_buffer",
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
    )
    center_rebal_ex = compute_excess_returns_over_cash(center_rebal_res["ledger"], main_cash)
    d4_ablation = {
        "edge": {
            "cagr": centre["cagr"],
            "max_dd": centre["max_dd"],
            "excess_sr": centre["excess_sr"],
            "annualized_turnover": centre["annualized_turnover"],
            "rebalance_count": int(centre["_strat_ledger"]["traded"].sum()),
        },
        "center": {
            "cagr": center_rebal_res["cagr"],
            "max_dd": center_rebal_res["max_dd"],
            "excess_sr": compute_sharpe(center_rebal_ex),
            "annualized_turnover": center_rebal_res["annualized_turnover"],
            "rebalance_count": int(center_rebal_res["ledger"]["traded"].sum()),
        },
        "turnover_saved_pct_pts": (center_rebal_res["annualized_turnover"] - centre["annualized_turnover"]) * 100.0,
        "cagr_edge_minus_center_pp": (centre["cagr"] - center_rebal_res["cagr"]) * 100.0,
    }

    offset_rows: list[dict[str, Any]] = []
    for off in range(21):
        p_res = run_engine(
            risky_frames=main_risky,
            cash_df=main_cash,
            target_weights=centre_sig["target_weights"],
            start_date=MAIN_ACTIVE_START,
            rebalance_mode="periodic_21d",
            rebalance_offset=off,
            cost_rate=BASELINE_COST_RATE,
            fill_delay=1,
            cash_ticker=MAIN_CASH_TICKER,
        )
        p_ex = compute_excess_returns_over_cash(p_res["ledger"], main_cash)
        offset_rows.append(
            {
                "offset": off,
                "cagr": p_res["cagr"],
                "max_dd": p_res["max_dd"],
                "excess_sr": compute_sharpe(p_ex),
                "annualized_turnover": p_res["annualized_turnover"],
            }
        )
    p_cagrs = np.array([r["cagr"] for r in offset_rows], dtype=float)
    p_dds = np.array([r["max_dd"] for r in offset_rows], dtype=float)
    p_tos = np.array([r["annualized_turnover"] for r in offset_rows], dtype=float)

    eom_res = run_engine(
        risky_frames=main_risky,
        cash_df=main_cash,
        target_weights=centre_sig["target_weights"],
        start_date=MAIN_ACTIVE_START,
        rebalance_mode="monthly_eom_check",
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
    )
    eom_ex = compute_excess_returns_over_cash(eom_res["ledger"], main_cash)
    d4_timing = {
        "offsets": offset_rows,
        "cagr_min": float(np.min(p_cagrs)),
        "cagr_median": float(np.median(p_cagrs)),
        "cagr_max": float(np.max(p_cagrs)),
        "cagr_iqr_pp": float((np.quantile(p_cagrs, 0.75) - np.quantile(p_cagrs, 0.25)) * 100.0),
        "cagr_spread_pp": float((np.max(p_cagrs) - np.min(p_cagrs)) * 100.0),
        "max_dd_min": float(np.min(p_dds)),
        "max_dd_median": float(np.median(p_dds)),
        "max_dd_max": float(np.max(p_dds)),
        "turnover_median": float(np.median(p_tos)),
        "monthly_eom_check": {
            "cagr": eom_res["cagr"],
            "max_dd": eom_res["max_dd"],
            "excess_sr": compute_sharpe(eom_ex),
            "annualized_turnover": eom_res["annualized_turnover"],
        },
    }

    # V5-D5: v3 Overlap (2007-09-04..2026-11-05) + BIL/SGOV + BIL/SHY
    ref_spy_path = data_dir / "ref_spy_daily_adj.csv"
    ref_shy_path = data_dir / "ref_shy_daily_adj.csv"
    v3_full = run_v3_spy_reference(ref_spy_path, ref_shy_path)
    overlap_dates = sorted(
        set(str(d) for d in v3_full["close_equity"].index if MAIN_ACTIVE_START <= str(d) <= "2026-11-05")
        & set(str(d) for d in centre["_strat_ledger"].index)
    )
    v3_ov_ret = v3_full["daily_returns"].loc[overlap_dates]
    v3_ov_cash = v3_full["cash_returns"].loc[overlap_dates]
    v5_ov_ret = compute_daily_returns(centre["_strat_ledger"]).loc[overlap_dates]
    v5_ov_cash = v5_ov_ret - centre["_strat_ex"].loc[overlap_dates]
    v3_2022 = [d for d in overlap_dates if "2022-01-03" <= d <= "2022-12-30"]
    v3_2022_stats = _slice_series_metrics(v3_ov_ret.loc[v3_2022], v3_ov_cash.loc[v3_2022])
    v5_2022_stats = _slice_series_metrics(v5_ov_ret.loc[v3_2022], v5_ov_cash.loc[v3_2022])

    # SGOV parity substitute check (common intersection after SGOV start + >= 62 sessions warm-up)
    sgov_df = load_ticker_csv(data_dir / "sgov_daily_adj.csv", manifest_path=manifest_path)
    sgov_common = sorted(
        set(str(d) for d in sgov_df.index)
        & set(str(d) for d in main_all["SPY"].index)
        & set(str(d) for d in main_all["IEF"].index)
        & set(str(d) for d in main_all["GLD"].index)
        & set(str(d) for d in main_all["BIL"].index)
    )
    sgov_risky = {t: main_all[t].loc[sgov_common] for t in MAIN_RISKY_TICKERS}
    sgov_cash = sgov_df.loc[sgov_common]
    bil_sub_cash = main_all["BIL"].loc[sgov_common]
    sgov_active_start = sgov_common[65]
    sgov_sig = compute_stage2_weights(sgov_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_WINDOW, cash_ticker="SGOV")
    bil_sub_sig = compute_stage2_weights(sgov_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_WINDOW, cash_ticker="BIL")
    res_sgov = run_engine(sgov_risky, sgov_cash, sgov_sig["target_weights"], sgov_active_start, "daily_ntz_edge", BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "SGOV")
    res_bil_sub = run_engine(sgov_risky, bil_sub_cash, bil_sub_sig["target_weights"], sgov_active_start, "daily_ntz_edge", BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "BIL")

    # SHY cash substitute check over full MAIN window
    shy_df = load_ticker_csv(data_dir / "shy_daily_adj.csv", manifest_path=manifest_path)
    assert_exact_date_alignment({**main_risky, "SHY": shy_df})
    shy_sig = compute_stage2_weights(main_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_WINDOW, cash_ticker="SHY")
    res_shy = run_engine(main_risky, shy_df, shy_sig["target_weights"], MAIN_ACTIVE_START, "daily_ntz_edge", BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "SHY")

    d5_bundle = {
        "v3_full_2002_2026": {
            "cagr": v3_full["cagr"],
            "max_dd": v3_full["max_dd"],
            "annualized_turnover": v3_full["annualized_turnover"],
        },
        "v3_overlap": _slice_series_metrics(v3_ov_ret, v3_ov_cash),
        "v5_overlap": _slice_series_metrics(v5_ov_ret, v5_ov_cash),
        "v3_2022_dd": v3_2022_stats["max_dd"],
        "v5_2022_dd": v5_2022_stats["max_dd"],
        "sgov_vs_bil_window": f"{sgov_active_start}..{sgov_common[-1]}",
        "sgov": {
            "cagr": res_sgov["cagr"],
            "max_dd": res_sgov["max_dd"],
            "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_sgov["ledger"], sgov_cash)),
            "annualized_turnover": res_sgov["annualized_turnover"],
        },
        "bil_same_sgov_window": {
            "cagr": res_bil_sub["cagr"],
            "max_dd": res_bil_sub["max_dd"],
            "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_bil_sub["ledger"], bil_sub_cash)),
            "annualized_turnover": res_bil_sub["annualized_turnover"],
        },
        "shy_full_main_window": {
            "cagr": res_shy["cagr"],
            "max_dd": res_shy["max_dd"],
            "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_shy["ledger"], shy_df)),
            "annualized_turnover": res_shy["annualized_turnover"],
        },
    }

    # V5-D6: USD Ireland UCITS Mirror vs exact US same window
    ucits_all = load_basket(
        data_dir,
        UCITS_RISKY_TICKERS + (UCITS_CASH_TICKER,),
        manifest_path=manifest_path,
    )
    ucits_risky = {t: ucits_all[t] for t in UCITS_RISKY_TICKERS}
    ucits_cash = ucits_all[UCITS_CASH_TICKER]
    ucits_sig = compute_stage2_weights(
        risky_frames=ucits_risky,
        base_weights=UCITS_BASE_WEIGHTS,
        target_vol=CENTRE_SIGMA,
        vol_window=CENTRE_WINDOW,
        cash_ticker=UCITS_CASH_TICKER,
    )
    ucits_res = run_engine(
        risky_frames=ucits_risky,
        cash_df=ucits_cash,
        target_weights=ucits_sig["target_weights"],
        start_date=UCITS_ACTIVE_START,
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=UCITS_CASH_TICKER,
    )
    ucits_ex = compute_excess_returns_over_cash(ucits_res["ledger"], ucits_cash)
    ucits_static = evaluate_fixed_benchmark(
        risky_frames=ucits_risky,
        cash_df=ucits_cash,
        base_weights=UCITS_BASE_WEIGHTS,
        alpha=1.0,
        start_date=UCITS_ACTIVE_START,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=UCITS_CASH_TICKER,
        rebalance_mode="daily_ntz_edge",
    )
    # Run US basket over XNYS dates starting 2019-06-03
    us_ucits_risky = {t: main_all[t] for t in MAIN_RISKY_TICKERS}
    us_same_res = run_engine(
        risky_frames=us_ucits_risky,
        cash_df=main_cash,
        target_weights=centre_sig["target_weights"],
        start_date=UCITS_ACTIVE_START,
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=MAIN_CASH_TICKER,
    )
    us_same_ex = compute_excess_returns_over_cash(us_same_res["ledger"], main_cash)
    d6_bundle = {
        "ucits": {
            "first_trading_date": ucits_res["first_trading_date"],
            "last_trading_date": ucits_res["last_trading_date"],
            "trading_days": ucits_res["trading_days"],
            "cagr": ucits_res["cagr"],
            "max_dd": ucits_res["max_dd"],
            "excess_sr": compute_sharpe(ucits_ex),
            "calmar": compute_calmar(ucits_res["ledger"]),
            "annualized_turnover": ucits_res["annualized_turnover"],
            "exposure": compute_multi_asset_exposure_stats(ucits_res["ledger"], UCITS_RISKY_TICKERS, cash_ticker=UCITS_CASH_TICKER),
        },
        "ucits_static_100": {
            "cagr": ucits_static["cagr"],
            "max_dd": ucits_static["max_dd"],
            "excess_sr": compute_sharpe(compute_excess_returns_over_cash(ucits_static["ledger"], ucits_cash)),
            "annualized_turnover": ucits_static["annualized_turnover"],
        },
        "us_same_window": {
            "first_trading_date": us_same_res["first_trading_date"],
            "last_trading_date": us_same_res["last_trading_date"],
            "trading_days": us_same_res["trading_days"],
            "cagr": us_same_res["cagr"],
            "max_dd": us_same_res["max_dd"],
            "excess_sr": compute_sharpe(us_same_ex),
            "calmar": compute_calmar(us_same_res["ledger"]),
            "annualized_turnover": us_same_res["annualized_turnover"],
        },
    }

    # V5-D7: Track F cost audit on actual v5 edge-rebalance trade ledger vs center-rebalance
    d7_track_f = compute_track_f_cost_table(
        centre["_strat_ledger"], risky_tickers=MAIN_RISKY_TICKERS, cash_ticker=MAIN_CASH_TICKER
    )
    d7_track_f_center = compute_track_f_cost_table(
        center_rebal_res["ledger"], risky_tickers=MAIN_RISKY_TICKERS, cash_ticker=MAIN_CASH_TICKER
    )

    summary = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v5.0.md",
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_sha256": manifest_sha,
        "integrity_all_checks_passed": bool(integrity.get("all_checks_passed", False)),
        "scorer": scorer_res,
        "main_grid": grid_for_scorer,
        "benchmarks_unmasked": {
            "static_50_30_20_100pct": {
                "cagr": static_100["cagr"],
                "max_dd": static_100["max_dd"],
                "excess_sr": compute_sharpe(static_100_ex),
                "sortino": compute_sortino(static_100_ex),
                "calmar": compute_calmar(static_100_ledger),
                "annualized_turnover": static_100["annualized_turnover"],
            },
            "spy_100pct": {
                "cagr": spy_100["cagr"],
                "max_dd": spy_100["max_dd"],
                "excess_sr": compute_sharpe(spy_100_ex),
                "sortino": compute_sortino(spy_100_ex),
                "calmar": compute_calmar(spy_100_ledger),
                "annualized_turnover": spy_100["annualized_turnover"],
            },
        },
        "stresses": {
            "late_fill_t2_3bps": late_fill_res,
            "doubled_cost_t1_6bps": doubled_cost_res,
            "crash_10bps": crash_10bps_res,
        },
        "pre_etf_oos": pre_etf_res,
        "diagnostics": {
            "V5_D1_dsr_excess": d1_dsr_excess,
            "V5_D1_dsr_active": d1_dsr_active,
            "V5_D2_statistical_tests": d2_tests,
            "V5_D3_subperiods_and_loco": d3_bundle,
            "V5_D4_rebalance_ablation": d4_ablation,
            "V5_D4_periodic_21d_sweep": d4_timing,
            "V5_D5_v3_and_substitutes": d5_bundle,
            "V5_D6_ucits_mirror": d6_bundle,
            "V5_D7_track_f_cost_table": d7_track_f,
            "V5_D7_track_f_center_ablation": d7_track_f_center,
        },
        "cumulative_M": 122,
    }

    sanitized_json = json.dumps(_json_sanitize(summary), indent=2) + "\n"
    atomic_write_text(metrics_out, sanitized_json)
    metrics_sha = sha256_file(metrics_out)

    report_md = _build_markdown_report(summary)
    atomic_write_text(report_out, report_md)
    report_sha = sha256_file(report_out)

    existing_v5 = False
    if ledger_path.is_file():
        existing_entries = json.loads(ledger_path.read_text(encoding="utf-8")).get("entries", [])
        existing_v5 = any(e.get("generation") == "v5" for e in existing_entries)

    if allow_repeat and existing_v5:
        m_total = sum(int(e.get("trial_count_added_to_M", 0)) for e in existing_entries)
    else:
        m_total = append_trial_ledger(
            ledger_path=ledger_path,
            manifest_sha256=manifest_sha,
            metrics_sha256=metrics_sha,
            report_sha256=report_sha,
            verdict=scorer_res["global_verdict"],
            sample_window=f"{centre['first_trading_date']}..{centre['last_trading_date']}",
            breakdown={"main_grid": 9},
            informational_runs={
                "centre_stress_t2_6bps_10bps": 3,
                "pre_etf_oos_c5": 2,
                "rebalance_center_and_21offset_and_eom": 23,
                "v3_overlap_and_sgov_shy_substitutes": 4,
                "ucits_mirror": 2,
                "static_and_spy_benchmarks": 2,
            },
        )
    if m_total != 122:
        raise RuntimeError(f"Expected cumulative M == 122, got {m_total}")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Genesis v5 single-shot frozen Gate 2 runner")
    parser.add_argument("--data-dir", type=Path, default=Path("v5/data"))
    parser.add_argument("--results-dir", type=Path, default=Path("v5/results"))
    parser.add_argument("--integrity-path", type=Path, default=Path("v5/integrity_metrics.json"))
    parser.add_argument("--ledger-path", type=Path, default=Path("v5/TRIAL_LEDGER.json"))
    parser.add_argument("--allow-repeat", action="store_true")
    args = parser.parse_args()

    out = run_all(
        data_dir=args.data_dir,
        results_dir=args.results_dir,
        integrity_path=args.integrity_path,
        ledger_path=args.ledger_path,
        allow_repeat=args.allow_repeat,
    )
    print(f"Genesis v5 Gate 2 Verdict: {out['scorer']['global_verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
