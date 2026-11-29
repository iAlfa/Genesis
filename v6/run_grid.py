"""Single-shot frozen Gate 2 runner for Genesis v6 (SPEC_v6.0.md).

Computes:
- Binding 3x3 MAIN dual-horizon grid (SPY/IEF/GLD + BIL, 2007-09-04..2026-11-27, daily_center_buffer)
- Binding Centre stresses (T+2 late fill, 6 bps doubled cost) + informational 10 bps spread
- Binding Criterion 5: 45-year Pre-ETF OOS (1962-04-02..2007-12-31)
- Binding Criterion 6: Untouched Intl OOS (VEA/TIP/IAU + BIL, 2007-11-01..2026-11-27, Centre only)
- Binding Episode Finders & 1e-9 Tie Tripwires (MAIN & OOS_INTL)
- Informational V6-D1..V6-D7 diagnostics (DSR/DIR M=10/132, JKM/CER, sub-periods/LOCO,
  center vs edge ablation, 21-offset periodic sweep, v3 overlap + SGOV/SHY parity,
  100% USD Acc Ireland UCITS mirror CSPX.L/CBU0.L/IGLN.L/IB01.L, and Track F $200..$60k audit)
- Append-only update to v6/TRIAL_LEDGER.json (cumulative M = 122 + 10 = 132)
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v6.benchmark import evaluate_fixed_benchmark, solve_benchmark
from v6.data_loader import load_basket, load_ticker_csv
from v6.diagnostics import (
    compute_demiguel_delta_cer_pp,
    compute_dsr_table,
    compute_jkm_delta_sr,
    compute_subperiod_and_loco_stats,
    compute_track_f_cost_table,
)
from v6.episodes import compute_episodes_and_tripwire
from v6.metrics import (
    cagr_gap_pp,
    compute_active_returns,
    compute_annualized_vol,
    compute_calmar,
    compute_daily_returns,
    compute_excess_returns_over_cash,
    compute_max_dd_duration,
    compute_multi_asset_exposure_stats,
    compute_sharpe,
    compute_sortino,
    compute_tail_and_vol_stability,
)
from v6.portfolio_engine import run_engine
from v6.portfolio_signal import compute_stage2_dual_weights
from v6.pre_etf_oos import compute_synthetic_10y_treasury_returns, run_pre_etf_backtest
from v6.scorer import score_v6_gate2
from v6.v3_reference import run_v3_spy_reference
from v6.validation import assert_exact_date_alignment, atomic_write_text, sha256_file

MAIN_RISKY_TICKERS: tuple[str, ...] = ("SPY", "IEF", "GLD")
MAIN_CASH_TICKER: str = "BIL"
MAIN_BASE_WEIGHTS: dict[str, float] = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
MAIN_ACTIVE_START: str = "2007-09-04"

OOS_INTL_RISKY_TICKERS: tuple[str, ...] = ("VEA", "TIP", "IAU")
OOS_INTL_BASE_WEIGHTS: dict[str, float] = {"VEA": 0.50, "TIP": 0.30, "IAU": 0.20}
OOS_INTL_ACTIVE_START: str = "2007-11-01"

UCITS_RISKY_TICKERS: tuple[str, ...] = ("CSPX.L", "CBU0.L", "IGLN.L")
UCITS_CASH_TICKER: str = "IB01.L"
UCITS_BASE_WEIGHTS: dict[str, float] = {"CSPX.L": 0.50, "CBU0.L": 0.30, "IGLN.L": 0.20}
UCITS_ACTIVE_START: str = "2019-06-03"

PRE_ETF_ACTIVE_START: str = "1962-04-02"
PRE_ETF_ACTIVE_END: str = "2007-12-31"

SIGMA_GRID: tuple[float, ...] = (0.07, 0.08, 0.09)
WINDOW_PAIR_GRID: tuple[tuple[int, int], ...] = ((10, 30), (15, 45), (20, 60))
CENTRE_SIGMA: float = 0.08
CENTRE_SHORT: int = 15
CENTRE_LONG: int = 45
BASELINE_COST_RATE: float = 0.0003
BASELINE_BUFFER: float = 0.05
BINDING_REBALANCE_MODE: str = "daily_center_buffer"


def _json_sanitize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_sanitize(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        return None if not math.isfinite(val) else val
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
    if actual_sha != files_meta[fname]["sha256"]:
        raise ValueError(f"SHA-256 mismatch for '{fname}': expected {files_meta[fname]['sha256']}, got {actual_sha}")


def _load_pre_etf_inputs(data_dir: Path, manifest_path: Path) -> tuple[pd.Series, pd.Series, pd.Series]:
    kf_path = data_dir / "kf_daily_factors.csv"
    dgs10_path = data_dir / "fred_dgs10.csv"
    dtb3_path = data_dir / "fred_dtb3.csv"
    for p in (kf_path, dgs10_path, dtb3_path):
        _verify_manifest_file(p, manifest_path)

    kf_df = pd.read_csv(kf_path)
    eq_ret = pd.Series(
        kf_df["eq_total_return"].astype(float).to_numpy(dtype=float),
        index=pd.Index([str(d) for d in kf_df["date"]], name="date"),
        name="EQ",
    )
    dgs10_df = pd.read_csv(dgs10_path)
    dgs10_s = pd.Series(
        dgs10_df["dgs10_pct"].astype(float).to_numpy(dtype=float),
        index=pd.Index([str(d) for d in dgs10_df["date"]], name="date"),
        name="DGS10",
    )
    bond_ret = compute_synthetic_10y_treasury_returns(dgs10_s)
    dtb3_df = pd.read_csv(dtb3_path)
    dtb3_s = pd.Series(
        dtb3_df["dtb3_pct"].astype(float).to_numpy(dtype=float),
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


def _evaluate_variant(
    risky_frames: dict[str, pd.DataFrame],
    cash_df: pd.DataFrame,
    base_weights: dict[str, float],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    active_start: str,
    sigma: float,
    win_short: int,
    win_long: int,
) -> dict[str, Any]:
    sig = compute_stage2_dual_weights(
        risky_frames=risky_frames,
        base_weights=base_weights,
        target_vol=sigma,
        vol_window_short=win_short,
        vol_window_long=win_long,
        cash_ticker=cash_ticker,
    )
    strat = run_engine(
        risky_frames=risky_frames,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=active_start,
        rebalance_mode=BINDING_REBALANCE_MODE,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=cash_ticker,
    )
    bench = solve_benchmark(
        risky_frames=risky_frames,
        cash_df=cash_df,
        base_weights=base_weights,
        target_max_dd=strat["max_dd"],
        start_date=active_start,
        rebalance_buffer=BASELINE_BUFFER,
        cost_rate=BASELINE_COST_RATE,
        fill_delay=1,
        cash_ticker=cash_ticker,
        rebalance_mode=BINDING_REBALANCE_MODE,
    )

    strat_ledger = strat["ledger"]
    bench_ledger = bench["ledger"]
    strat_raw = compute_daily_returns(strat_ledger)
    bench_raw = compute_daily_returns(bench_ledger)
    strat_ex = compute_excess_returns_over_cash(strat_ledger, cash_df)
    bench_ex = compute_excess_returns_over_cash(bench_ledger, cash_df)
    active_r = compute_active_returns(strat_ledger, bench_ledger)

    is_centre = (abs(sigma - CENTRE_SIGMA) < 1e-12) and (win_short == CENTRE_SHORT) and (win_long == CENTRE_LONG)
    return {
        "variant_id": f"v{round(sigma * 100)}_w{win_short}_{win_long}",
        "target_vol": sigma,
        "vol_window_short": win_short,
        "vol_window_long": win_long,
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
        "rebalance_count": strat["rebalance_count"],
        "non0_rebalance_count": strat["non0_rebalance_count"],
        "rebalances_per_yr": strat["rebalances_per_yr"],
        "alpha_star": bench["alpha_star"],
        "bracket_ok": bench["bracket_ok"],
        "bracket_status": bench["bracket_status"],
        "bench_cagr": bench["bench_cagr"],
        "bench_max_dd": bench["bench_max_dd"],
        "bench_turnover": bench["bench_turnover"],
        "bench_excess_sr": compute_sharpe(bench_ex),
        "cagr_gap_pp": cagr_gap_pp(bench["bench_cagr"], strat["cagr"]),
        "active_ir": compute_sharpe(active_r),
        "exposure": compute_multi_asset_exposure_stats(strat_ledger, risky_tickers, cash_ticker=cash_ticker),
        "tail": compute_tail_and_vol_stability(strat_ledger),
        "_sig": sig,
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
    """Append v6's 10 trials (9 MAIN + 1 OOS_INTL) to TRIAL_LEDGER.json and return cumulative M."""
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
    if any(e.get("generation") == "v6" for e in entries):
        raise RuntimeError(f"TRIAL_LEDGER.json ({p}) already contains a 'v6' entry; refusing duplicate write.")

    prior_m = sum(int(e.get("trial_count_added_to_M", 0)) for e in entries)
    new_entry = {
        "generation": "v6",
        "strategy": "dual_horizon_max_rms_50_30_20_daily_center_buffer",
        "date": datetime.now(UTC).isoformat(),
        "markets": {
            "main": ["SPY", "IEF", "GLD", "BIL"],
            "oos_intl": ["VEA", "TIP", "IAU", "BIL"],
            "pre_etf_oos": ["EQ", "BD10Y", "TBILL3M"],
            "ucits_mirror_acc": ["CSPX.L", "CBU0.L", "IGLN.L", "IB01.L"],
            "parity_substitutes": ["SGOV", "SHY"],
        },
        "sample_window": sample_window,
        "trial_count_added_to_M": 10,
        "breakdown": breakdown or {"main_grid": 9, "oos_intl_centre": 1},
        "informational_stress_and_ablation_runs": informational_runs or {},
        "verdict": verdict,
        "manifest_sha256": manifest_sha256,
        "metrics_json_sha256": metrics_sha256,
        "report_md_sha256": report_sha256,
    }
    entries.append(new_entry)
    data["entries"] = entries
    atomic_write_text(p, json.dumps(data, indent=2) + "\n")
    return prior_m + 10


def _build_markdown_report(summary: dict[str, Any]) -> str:
    scorer = summary["scorer"]
    gates = scorer["gates"]
    grid = summary["main_grid"]
    centre = next(r for r in grid if r["is_center"])
    pre_etf = summary["pre_etf_oos"]
    oos = summary["oos_intl_centre"]
    ucits = summary["diagnostics"]["V6_D6_ucits_mirror"]
    ablation = summary["diagnostics"]["V6_D4_rebalance_ablation"]
    timing = summary["diagnostics"]["V6_D4_periodic_21d_sweep"]
    v3_cmp = summary["diagnostics"]["V6_D5_v3_and_substitutes"]
    track_f = summary["diagnostics"]["V6_D7_track_f_cost_table"]
    dsr_ex = summary["diagnostics"]["V6_D1_dsr_excess"]

    lines = [
        "# Genesis v6 — Baseline & Gate 2 Verification Report",
        "",
        f"> **Global Gate 2 Verdict:** `{scorer['global_verdict']}`",
        f"> **Sample (`MAIN`):** `{centre['first_trading_date']}..{centre['last_trading_date']}` (`{centre['trading_days']}` trading days) | **Cumulative Trials `M`:** `{summary['cumulative_M']}`",
        f"> **Data Manifest SHA-256:** `{summary['manifest_sha256']}`",
        "",
        "## 1. Binding Gate 2 Scorecard (`SPEC_v6.0.md` Section 3)",
        "",
        "| Gate | Description | Measured | Threshold | Result |",
        "|---|---|---|---|---|",
        f"| **C1** | Centre `(8% / max(15d,45d))` Max DD | `{gates['C1_max_dd']['value'] * 100:.2f}%` | `<= 15.00%` | `{'PASS' if gates['C1_max_dd']['passed'] else 'FAIL'}` |",
        f"| **C2a** | Centre CAGR gap vs DD-matched Static `50/30/20` (`α*={centre['alpha_star']:.4f}`) | `{gates['C2a_centre_gap']['value_pp']:+.2f} pp` | `<= 0.00 pp` | `{'PASS' if gates['C2a_centre_gap']['passed'] else 'FAIL'}` |",
        f"| **C2b** | `3×3` Plateau (`Max DD <= 18%` & `gap <= 1.00 pp`) | `{gates['C2b_plateau']['n_passed']} / 9` | `>= 7 / 9` | `{'PASS' if gates['C2b_plateau']['passed'] else 'FAIL'}` |",
        f"| **C3** | Dual-Broker Efficiency (Events/yr & Two-Way Turnover) | `{gates['C3_dual_broker_efficiency']['rebalances_per_yr']:.2f}/yr`, `{gates['C3_dual_broker_efficiency']['annualized_turnover'] * 100:.2f}%/yr` | `<= 15.0/yr`, `<= 200.0%/yr` | `{'PASS' if gates['C3_dual_broker_efficiency']['passed'] else 'FAIL'}` |",
        f"| **C4a** | Late-Fill Stress (`fill_delay=2`, `3 bps`, fixed `α*`) | DD `{gates['C4a_late_fill']['max_dd'] * 100:.2f}%`, gap `{gates['C4a_late_fill']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4a_late_fill']['passed'] else 'FAIL'}` |",
        f"| **C4b** | Doubled-Cost Stress (`fill_delay=1`, `6 bps`, fixed `α*`) | DD `{gates['C4b_doubled_cost']['max_dd'] * 100:.2f}%`, gap `{gates['C4b_doubled_cost']['cagr_gap_pp']:+.2f} pp` | `<= 16.00%`, `<= +0.50 pp` | `{'PASS' if gates['C4b_doubled_cost']['passed'] else 'FAIL'}` |",
        f"| **C5** | 45-Yr Pre-ETF OOS (`1962-04-02..2007-12-31`) | v6 DD `{pre_etf['v6_max_dd'] * 100:.2f}%` vs Static `{pre_etf['static_max_dd'] * 100:.2f}%`, SR `{pre_etf['v6_excess_sr']:.3f}` | `v6 DD < Static DD`, `SR > 0` | `{'PASS' if gates['C5_pre_etf_oos']['passed'] else 'FAIL'}` |",
        f"| **C6** | Untouched `OOS_INTL` (`VEA/TIP/IAU+BIL`, `2007-11..2026-11`) | DD `{oos['max_dd'] * 100:.2f}%`, gap `{oos['cagr_gap_pp']:+.2f} pp`, SR `{oos['excess_sr']:.3f}` | `<= 18.00%`, `<= 0.00 pp`, `SR > 0` | `{'PASS' if gates['C6_oos_intl']['passed'] else 'FAIL'}` |",
        f"| **Tripwire** | Top-3 (+#4) Episode Depth Ties (`> 1e-9`) | MAIN `{gates['tie_tripwire']['main_own']}`/`{gates['tie_tripwire']['main_static']}`, OOS `{gates['tie_tripwire']['oos_own']}`/`{gates['tie_tripwire']['oos_static']}` | All `CLEAR` | `{'PASS' if gates['tie_tripwire']['passed'] else 'FAIL'}` |",
        "",
        "## 2. `3×3` Dual-Horizon Grid (`MAIN`, `daily_center_buffer`, `3 bps`/side)",
        "",
        "| Variant | `σ_tgt` | `(N_s, N_l)` | CAGR | Max DD | Excess SR | Calmar | Events/yr | Turnover | `α*` | Bench CAGR | CAGR Gap | Plateau |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in grid:
        plat_ok = r["bracket_ok"] and (r["max_dd"] <= 0.18 + 1e-12) and (r["cagr_gap_pp"] <= 1.0 + 1e-12)
        tag = f"**{r['variant_id']}**" if r["is_center"] else r["variant_id"]
        lines.append(
            f"| {tag} | {r['target_vol'] * 100:.0f}% | ({r['vol_window_short']}d,{r['vol_window_long']}d) | "
            f"{r['cagr'] * 100:.2f}% | {r['max_dd'] * 100:.2f}% | {r['excess_sr']:.3f} | "
            f"{r['calmar']:.3f} | {r['rebalances_per_yr']:.2f} | {r['annualized_turnover'] * 100:.2f}% | "
            f"{r['alpha_star']:.4f} | {r['bench_cagr'] * 100:.2f}% | {r['cagr_gap_pp']:+.2f} pp | {'PASS' if plat_ok else 'FAIL'} |"
        )

    lines.extend(
        [
            "",
            "## 3. Untouched `OOS_INTL`, Rebalancing Ablation & Diagnostics",
            "",
            f"- **Untouched `OOS_INTL` (`50% VEA / 30% TIP / 20% IAU + BIL`, `{oos['trading_days']}` days):** CAGR `{oos['cagr'] * 100:.2f}%` vs Matched Bench `{oos['bench_cagr'] * 100:.2f}%` (`{oos['cagr_gap_pp']:+.2f} pp`, `α*={oos['alpha_star']:.4f}`), Max DD `{oos['max_dd'] * 100:.2f}%` vs `100%` Static `{summary['benchmarks_unmasked']['oos_intl_static_100pct']['max_dd'] * 100:.2f}%`, Excess SR `{oos['excess_sr']:.3f}`, Events `{oos['rebalances_per_yr']:.2f}/yr`.",
            f"- **Center vs NTZ-Edge Ablation (`MAIN` Centre):** Center CAGR `{ablation['center']['cagr'] * 100:.2f}%`, DD `{ablation['center']['max_dd'] * 100:.2f}%`, Events `{ablation['center']['rebalances_per_yr']:.2f}/yr`, Turnover `{ablation['center']['annualized_turnover'] * 100:.2f}%/yr` vs Edge CAGR `{ablation['edge']['cagr'] * 100:.2f}%`, DD `{ablation['edge']['max_dd'] * 100:.2f}%`, Events `{ablation['edge']['rebalances_per_yr']:.2f}/yr`, Turnover `{ablation['edge']['annualized_turnover'] * 100:.2f}%/yr`.",
            f"- **21-Offset `periodic_21d` Sweep:** CAGR `{timing['cagr_min'] * 100:.2f}%..{timing['cagr_max'] * 100:.2f}%` (IQR `{timing['cagr_iqr_pp']:.2f} pp`), Max DD `{timing['max_dd_min'] * 100:.2f}%..{timing['max_dd_max'] * 100:.2f}%`.",
            f"- **`v6` vs `v3 SPY (8%/40d)` Overlap (`{v3_cmp['v3_overlap']['trading_days']}` days):** `v6` CAGR `{v3_cmp['v6_overlap']['cagr'] * 100:.2f}%` / DD `{v3_cmp['v6_overlap']['max_dd'] * 100:.2f}%` / Excess SR `{v3_cmp['v6_overlap']['excess_sr']:.3f}` vs `v3` CAGR `{v3_cmp['v3_overlap']['cagr'] * 100:.2f}%` / DD `{v3_cmp['v3_overlap']['max_dd'] * 100:.2f}%` / Excess SR `{v3_cmp['v3_overlap']['excess_sr']:.3f}`.",
            f"- **100% Accumulating USD UCITS (`CSPX.L/CBU0.L/IGLN.L+IB01.L`, `{ucits['ucits']['trading_days']}` days):** UCITS CAGR `{ucits['ucits']['cagr'] * 100:.2f}%` / DD `{ucits['ucits']['max_dd'] * 100:.2f}%` / Events `{ucits['ucits']['rebalances_per_yr']:.2f}/yr` vs US Same-Window CAGR `{ucits['us_same_window']['cagr'] * 100:.2f}%` / DD `{ucits['us_same_window']['max_dd'] * 100:.2f}%`.",
            f"- **DSR Excess (`M=10, 132`):** Ann SR `{dsr_ex['ann_sr']:.3f}`, `N_hat={dsr_ex['n_hat']:.2f}`, Sampling-Floor DSR `(M=132)={dsr_ex['tiers']['sampling_floor_1_over_Tm1']['M=132']:.4f}`.",
            "",
            "## 4. Track F Empirical Broker & PH-Resident WHT Drag (`V6-D7`)",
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
    metrics_out = results_dir / "v6_grid_metrics.json"
    report_out = results_dir / "v6_baseline_report.md"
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

    if not ledger_path.is_file():
        raise FileNotFoundError(f"Append-only TRIAL_LEDGER.json missing: {ledger_path}")
    existing_entries = json.loads(ledger_path.read_text(encoding="utf-8")).get("entries", [])
    has_v6_entry = any(e.get("generation") == "v6" for e in existing_entries)
    if not allow_repeat and has_v6_entry:
        raise RuntimeError(f"TRIAL_LEDGER.json ({ledger_path}) already contains 'v6'; refusing repeat.")
    prior_m = sum(int(e.get("trial_count_added_to_M", 0)) for e in existing_entries if e.get("generation") != "v6")
    if prior_m != 122:
        raise RuntimeError(f"Expected prior cumulative M=122 in {ledger_path}, got {prior_m}")

    # 1. Load verified MAIN & untouched OOS_INTL universes
    main_all = load_basket(data_dir, MAIN_RISKY_TICKERS + (MAIN_CASH_TICKER,), manifest_path=manifest_path)
    main_risky = {t: main_all[t] for t in MAIN_RISKY_TICKERS}
    main_cash = main_all[MAIN_CASH_TICKER]

    oos_risky = load_basket(data_dir, OOS_INTL_RISKY_TICKERS, manifest_path=manifest_path)
    oos_dates = list(oos_risky["VEA"].index.astype(str))
    oos_cash = main_cash.loc[oos_dates]
    assert_exact_date_alignment({**oos_risky, MAIN_CASH_TICKER: oos_cash})

    # 2. Run 3x3 MAIN dual-horizon grid
    grid_full: list[dict[str, Any]] = [
        _evaluate_variant(
            main_risky, main_cash, MAIN_BASE_WEIGHTS, MAIN_RISKY_TICKERS, MAIN_CASH_TICKER, MAIN_ACTIVE_START, sigma, ws, wl
        )
        for sigma in SIGMA_GRID
        for (ws, wl) in WINDOW_PAIR_GRID
    ]
    centre = next(r for r in grid_full if r["is_center"])
    centre_alpha = float(centre["alpha_star"])
    centre_sig = centre["_sig"]

    # 3. Evaluate untouched OOS_INTL ONLY at single locked Centre (zero grid search on OOS!)
    oos_centre = _evaluate_variant(
        oos_risky, oos_cash, OOS_INTL_BASE_WEIGHTS, OOS_INTL_RISKY_TICKERS, MAIN_CASH_TICKER, OOS_INTL_ACTIVE_START,
        CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG,
    )
    oos_static_100 = evaluate_fixed_benchmark(
        oos_risky, oos_cash, OOS_INTL_BASE_WEIGHTS, 1.0, OOS_INTL_ACTIVE_START,
        BASELINE_BUFFER, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER, BINDING_REBALANCE_MODE,
    )

    static_100 = evaluate_fixed_benchmark(
        main_risky, main_cash, MAIN_BASE_WEIGHTS, 1.0, MAIN_ACTIVE_START,
        BASELINE_BUFFER, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER, BINDING_REBALANCE_MODE,
    )
    spy_100 = evaluate_fixed_benchmark(
        {"SPY": main_all["SPY"]}, main_cash, {"SPY": 1.0}, 1.0, MAIN_ACTIVE_START,
        BASELINE_BUFFER, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER, BINDING_REBALANCE_MODE,
    )
    static_100_ex = compute_excess_returns_over_cash(static_100["ledger"], main_cash)
    spy_100_ex = compute_excess_returns_over_cash(spy_100["ledger"], main_cash)
    oos_static_100_ex = compute_excess_returns_over_cash(oos_static_100["ledger"], oos_cash)

    # 4. Binding Stress Runs on Centre (DEC-4 fixed alpha* & base 3 bps benchmark CAGR)
    fixed_alpha_bench_cagr = float(centre["bench_cagr"])

    def _run_stress(fill_delay: int, cost_rate: float) -> dict[str, Any]:
        s_res = run_engine(
            main_risky, main_cash, centre_sig["target_weights"], MAIN_ACTIVE_START,
            BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, cost_rate, 1.0, fill_delay, MAIN_CASH_TICKER,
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
            "rebalances_per_yr": s_res["rebalances_per_yr"],
            "alpha_star_fixed": centre_alpha,
            "bracket_ok": bool(centre["bracket_ok"]),
            "bench_cagr": fixed_alpha_bench_cagr,
            "cagr_gap_pp": cagr_gap_pp(fixed_alpha_bench_cagr, s_res["cagr"]),
        }

    late_fill_res = _run_stress(fill_delay=2, cost_rate=BASELINE_COST_RATE)
    doubled_cost_res = _run_stress(fill_delay=1, cost_rate=0.0006)
    crash_10bps_res = _run_stress(fill_delay=1, cost_rate=0.0010)

    # 5. Binding Criterion 5: 45-year Pre-ETF OOS (1962-04-02..2007-12-31)
    eq_ret, bond_ret, dtb3_pct = _load_pre_etf_inputs(data_dir, manifest_path)
    pre_etf_res = run_pre_etf_backtest(
        eq_ret, bond_ret, dtb3_pct, PRE_ETF_ACTIVE_START, PRE_ETF_ACTIVE_END,
        CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG, BASELINE_COST_RATE, BASELINE_BUFFER, 1,
    )

    # 6. Episode Finders & Tie Tripwires (MAIN & OOS_INTL)
    ep_main_own = compute_episodes_and_tripwire(centre["_strat_ledger"]["close_equity"], MAIN_ACTIVE_START, initial_peak=1.0)
    ep_main_static = compute_episodes_and_tripwire(static_100["ledger"]["close_equity"], MAIN_ACTIVE_START, initial_peak=1.0)
    ep_oos_own = compute_episodes_and_tripwire(oos_centre["_strat_ledger"]["close_equity"], OOS_INTL_ACTIVE_START, initial_peak=1.0)
    ep_oos_static = compute_episodes_and_tripwire(oos_static_100["ledger"]["close_equity"], OOS_INTL_ACTIVE_START, initial_peak=1.0)
    tripwires = {
        "main_own": ep_main_own["tripwire_status"],
        "main_static": ep_main_static["tripwire_status"],
        "oos_own": ep_oos_own["tripwire_status"],
        "oos_static": ep_oos_static["tripwire_status"],
    }

    # 7. Binding Gate 2 Scorer
    grid_clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in grid_full]
    oos_clean = {k: v for k, v in oos_centre.items() if not k.startswith("_")}
    scorer_res = score_v6_gate2(grid_clean, late_fill_res, doubled_cost_res, pre_etf_res, oos_clean, tripwires)

    # 8. Diagnostics V6-D1 .. V6-D7
    ex_mat = np.column_stack([r["_strat_ex"].to_numpy(dtype=float) for r in grid_full])
    act_mat = np.column_stack([r["_active_r"].to_numpy(dtype=float) for r in grid_full])
    d1_dsr_excess = compute_dsr_table(centre["_strat_ex"], ex_mat, m_values=(10, 132))
    d1_dsr_active = compute_dsr_table(centre["_active_r"], act_mat, m_values=(10, 132))

    d2_tests = {
        "vs_matched_bench_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], centre["_bench_ex"]),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], centre["_bench_raw"]),
        },
        "vs_static_100_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], static_100_ex),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], compute_daily_returns(static_100["ledger"])),
        },
        "vs_spy_100_excess": {
            "jkm": compute_jkm_delta_sr(centre["_strat_ex"], spy_100_ex),
            "cer_pp": compute_demiguel_delta_cer_pp(centre["_strat_raw"], compute_daily_returns(spy_100["ledger"])),
        },
        "oos_intl_vs_matched_bench_excess": {
            "jkm": compute_jkm_delta_sr(oos_centre["_strat_ex"], oos_centre["_bench_ex"]),
            "cer_pp": compute_demiguel_delta_cer_pp(oos_centre["_strat_raw"], oos_centre["_bench_raw"]),
        },
    }

    d3_bundle = {
        "vs_static_100": compute_subperiod_and_loco_stats(centre["_strat_ledger"], static_100["ledger"], centre["_strat_ex"], static_100_ex),
        "vs_matched_bench": compute_subperiod_and_loco_stats(centre["_strat_ledger"], centre["_bench_ledger"], centre["_strat_ex"], centre["_bench_ex"]),
        "episodes_main_own": ep_main_own,
        "episodes_main_static": ep_main_static,
        "episodes_oos_own": ep_oos_own,
        "episodes_oos_static": ep_oos_static,
    }

    edge_res = run_engine(
        main_risky, main_cash, centre_sig["target_weights"], MAIN_ACTIVE_START,
        "daily_ntz_edge", BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER,
    )
    edge_ex = compute_excess_returns_over_cash(edge_res["ledger"], main_cash)
    d4_ablation = {
        "center": {
            "cagr": centre["cagr"],
            "max_dd": centre["max_dd"],
            "excess_sr": centre["excess_sr"],
            "annualized_turnover": centre["annualized_turnover"],
            "rebalance_count": centre["rebalance_count"],
            "rebalances_per_yr": centre["rebalances_per_yr"],
        },
        "edge": {
            "cagr": edge_res["cagr"],
            "max_dd": edge_res["max_dd"],
            "excess_sr": compute_sharpe(edge_ex),
            "annualized_turnover": edge_res["annualized_turnover"],
            "rebalance_count": edge_res["rebalance_count"],
            "rebalances_per_yr": edge_res["rebalances_per_yr"],
        },
        "events_reduction_factor": round(edge_res["rebalances_per_yr"] / max(1e-9, centre["rebalances_per_yr"]), 2),
    }

    offset_rows = []
    for off in range(21):
        p_res = run_engine(
            main_risky, main_cash, centre_sig["target_weights"], MAIN_ACTIVE_START,
            "periodic_21d", BASELINE_BUFFER, off, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER,
        )
        offset_rows.append(
            {
                "offset": off,
                "cagr": p_res["cagr"],
                "max_dd": p_res["max_dd"],
                "excess_sr": compute_sharpe(compute_excess_returns_over_cash(p_res["ledger"], main_cash)),
                "annualized_turnover": p_res["annualized_turnover"],
            }
        )
    p_cagrs = np.array([r["cagr"] for r in offset_rows], dtype=float)
    p_dds = np.array([r["max_dd"] for r in offset_rows], dtype=float)
    eom_res = run_engine(
        main_risky, main_cash, centre_sig["target_weights"], MAIN_ACTIVE_START,
        "monthly_eom_check", BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER,
    )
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
        "monthly_eom_check": {
            "cagr": eom_res["cagr"],
            "max_dd": eom_res["max_dd"],
            "excess_sr": compute_sharpe(compute_excess_returns_over_cash(eom_res["ledger"], main_cash)),
            "annualized_turnover": eom_res["annualized_turnover"],
        },
    }

    # V6-D5: v3 overlap + SGOV/BIL + SHY
    v3_full = run_v3_spy_reference(data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv")
    ov_dates = sorted(
        {str(d) for d in v3_full["close_equity"].index if MAIN_ACTIVE_START <= str(d) <= "2026-11-05"}
        & {str(d) for d in centre["_strat_ledger"].index}
    )
    v3_ov_ret, v3_ov_cash = v3_full["daily_returns"].loc[ov_dates], v3_full["cash_returns"].loc[ov_dates]
    v6_ov_ret = compute_daily_returns(centre["_strat_ledger"]).loc[ov_dates]
    v6_ov_cash = v6_ov_ret - centre["_strat_ex"].loc[ov_dates]
    ov_2022 = [d for d in ov_dates if "2022-01-03" <= d <= "2022-12-30"]

    sgov_df = load_ticker_csv(data_dir / "sgov_daily_adj.csv", manifest_path=manifest_path)
    sgov_common = sorted({str(d) for d in sgov_df.index} & {str(d) for d in main_all["SPY"].index})
    sgov_risky = {t: main_all[t].loc[sgov_common] for t in MAIN_RISKY_TICKERS}
    sgov_cash, bil_sub_cash = sgov_df.loc[sgov_common], main_all["BIL"].loc[sgov_common]
    sgov_active_start = sgov_common[65]
    sgov_sig = compute_stage2_dual_weights(sgov_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG, cash_ticker="SGOV")
    bil_sub_sig = compute_stage2_dual_weights(sgov_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG, cash_ticker="BIL")
    res_sgov = run_engine(sgov_risky, sgov_cash, sgov_sig["target_weights"], sgov_active_start, BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "SGOV")
    res_bil_sub = run_engine(sgov_risky, bil_sub_cash, bil_sub_sig["target_weights"], sgov_active_start, BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "BIL")

    shy_df = load_ticker_csv(data_dir / "shy_daily_adj.csv", manifest_path=manifest_path)
    assert_exact_date_alignment({**main_risky, "SHY": shy_df})
    shy_sig = compute_stage2_dual_weights(main_risky, MAIN_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG, cash_ticker="SHY")
    res_shy = run_engine(main_risky, shy_df, shy_sig["target_weights"], MAIN_ACTIVE_START, BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, "SHY")

    d5_bundle = {
        "v3_full_2002_2026": {"cagr": v3_full["cagr"], "max_dd": v3_full["max_dd"], "annualized_turnover": v3_full["annualized_turnover"]},
        "v3_overlap": _slice_series_metrics(v3_ov_ret, v3_ov_cash),
        "v6_overlap": _slice_series_metrics(v6_ov_ret, v6_ov_cash),
        "v3_2022_dd": _slice_series_metrics(v3_ov_ret.loc[ov_2022], v3_ov_cash.loc[ov_2022])["max_dd"],
        "v6_2022_dd": _slice_series_metrics(v6_ov_ret.loc[ov_2022], v6_ov_cash.loc[ov_2022])["max_dd"],
        "sgov_vs_bil_window": f"{sgov_active_start}..{sgov_common[-1]}",
        "sgov": {"cagr": res_sgov["cagr"], "max_dd": res_sgov["max_dd"], "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_sgov["ledger"], sgov_cash)), "annualized_turnover": res_sgov["annualized_turnover"]},
        "bil_same_sgov_window": {"cagr": res_bil_sub["cagr"], "max_dd": res_bil_sub["max_dd"], "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_bil_sub["ledger"], bil_sub_cash)), "annualized_turnover": res_bil_sub["annualized_turnover"]},
        "shy_full_main_window": {"cagr": res_shy["cagr"], "max_dd": res_shy["max_dd"], "excess_sr": compute_sharpe(compute_excess_returns_over_cash(res_shy["ledger"], shy_df)), "annualized_turnover": res_shy["annualized_turnover"]},
    }

    # V6-D6: 100% USD Accumulating LSE UCITS Mirror (CSPX.L / CBU0.L / IGLN.L + IB01.L)
    ucits_all = load_basket(data_dir, UCITS_RISKY_TICKERS + (UCITS_CASH_TICKER,), manifest_path=manifest_path)
    ucits_risky = {t: ucits_all[t] for t in UCITS_RISKY_TICKERS}
    ucits_cash = ucits_all[UCITS_CASH_TICKER]
    ucits_sig = compute_stage2_dual_weights(ucits_risky, UCITS_BASE_WEIGHTS, CENTRE_SIGMA, CENTRE_SHORT, CENTRE_LONG, cash_ticker=UCITS_CASH_TICKER)
    ucits_res = run_engine(ucits_risky, ucits_cash, ucits_sig["target_weights"], UCITS_ACTIVE_START, BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, UCITS_CASH_TICKER)
    ucits_ex = compute_excess_returns_over_cash(ucits_res["ledger"], ucits_cash)
    ucits_static = evaluate_fixed_benchmark(ucits_risky, ucits_cash, UCITS_BASE_WEIGHTS, 1.0, UCITS_ACTIVE_START, BASELINE_BUFFER, BASELINE_COST_RATE, 1.0, 1, UCITS_CASH_TICKER, BINDING_REBALANCE_MODE)
    us_same_res = run_engine(main_risky, main_cash, centre_sig["target_weights"], UCITS_ACTIVE_START, BINDING_REBALANCE_MODE, BASELINE_BUFFER, 0, BASELINE_COST_RATE, 1.0, 1, MAIN_CASH_TICKER)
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
            "rebalances_per_yr": ucits_res["rebalances_per_yr"],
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
            "rebalances_per_yr": us_same_res["rebalances_per_yr"],
        },
    }

    # V6-D7: Track F empirical fee & WHT drag audit
    d7_track_f = compute_track_f_cost_table(centre["_strat_ledger"], MAIN_RISKY_TICKERS, MAIN_CASH_TICKER)
    d7_track_f_edge = compute_track_f_cost_table(edge_res["ledger"], MAIN_RISKY_TICKERS, MAIN_CASH_TICKER)

    summary = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v6.0.md",
        "run_timestamp_utc": datetime.now(UTC).isoformat(),
        "manifest_sha256": manifest_sha,
        "integrity_all_checks_passed": True,
        "scorer": scorer_res,
        "main_grid": grid_clean,
        "oos_intl_centre": oos_clean,
        "benchmarks_unmasked": {
            "static_50_30_20_100pct": {
                "cagr": static_100["cagr"],
                "max_dd": static_100["max_dd"],
                "excess_sr": compute_sharpe(static_100_ex),
                "sortino": compute_sortino(static_100_ex),
                "calmar": compute_calmar(static_100["ledger"]),
                "annualized_turnover": static_100["annualized_turnover"],
            },
            "spy_100pct": {
                "cagr": spy_100["cagr"],
                "max_dd": spy_100["max_dd"],
                "excess_sr": compute_sharpe(spy_100_ex),
                "sortino": compute_sortino(spy_100_ex),
                "calmar": compute_calmar(spy_100["ledger"]),
                "annualized_turnover": spy_100["annualized_turnover"],
            },
            "oos_intl_static_100pct": {
                "cagr": oos_static_100["cagr"],
                "max_dd": oos_static_100["max_dd"],
                "excess_sr": compute_sharpe(oos_static_100_ex),
                "sortino": compute_sortino(oos_static_100_ex),
                "calmar": compute_calmar(oos_static_100["ledger"]),
                "annualized_turnover": oos_static_100["annualized_turnover"],
            },
        },
        "stresses": {
            "late_fill_t2_3bps": late_fill_res,
            "doubled_cost_t1_6bps": doubled_cost_res,
            "crash_10bps": crash_10bps_res,
        },
        "pre_etf_oos": pre_etf_res,
        "diagnostics": {
            "V6_D1_dsr_excess": d1_dsr_excess,
            "V6_D1_dsr_active": d1_dsr_active,
            "V6_D2_statistical_tests": d2_tests,
            "V6_D3_subperiods_and_loco": d3_bundle,
            "V6_D4_rebalance_ablation": d4_ablation,
            "V6_D4_periodic_21d_sweep": d4_timing,
            "V6_D5_v3_and_substitutes": d5_bundle,
            "V6_D6_ucits_mirror": d6_bundle,
            "V6_D7_track_f_cost_table": d7_track_f,
            "V6_D7_track_f_edge_ablation": d7_track_f_edge,
        },
        "cumulative_M": 132,
    }

    atomic_write_text(metrics_out, json.dumps(_json_sanitize(summary), indent=2) + "\n")
    metrics_sha = sha256_file(metrics_out)

    atomic_write_text(report_out, _build_markdown_report(summary))
    report_sha = sha256_file(report_out)

    existing_v6 = False
    existing_entries: list[dict[str, Any]] = []
    if ledger_path.is_file():
        existing_entries = json.loads(ledger_path.read_text(encoding="utf-8")).get("entries", [])
        existing_v6 = any(e.get("generation") == "v6" for e in existing_entries)

    if allow_repeat and existing_v6:
        m_total = sum(int(e.get("trial_count_added_to_M", 0)) for e in existing_entries)
    else:
        m_total = append_trial_ledger(
            ledger_path=ledger_path,
            manifest_sha256=manifest_sha,
            metrics_sha256=metrics_sha,
            report_sha256=report_sha,
            verdict=scorer_res["global_verdict"],
            sample_window=f"{centre['first_trading_date']}..{centre['last_trading_date']}",
            breakdown={"main_grid": 9, "oos_intl_centre": 1},
            informational_runs={
                "centre_stress_t2_6bps_10bps": 3,
                "pre_etf_oos_c5": 2,
                "rebalance_edge_and_21offset_and_eom": 23,
                "v3_overlap_and_sgov_shy_substitutes": 4,
                "ucits_mirror_acc": 2,
                "static_and_spy_benchmarks": 3,
            },
        )
    if m_total != 132:
        raise RuntimeError(f"Expected cumulative M == 132, got {m_total}")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Genesis v6 single-shot frozen Gate 2 runner")
    parser.add_argument("--data-dir", type=Path, default=Path("v6/data"))
    parser.add_argument("--results-dir", type=Path, default=Path("v6/results"))
    parser.add_argument("--integrity-path", type=Path, default=Path("v6/integrity_metrics.json"))
    parser.add_argument("--ledger-path", type=Path, default=Path("v6/TRIAL_LEDGER.json"))
    parser.add_argument("--allow-repeat", action="store_true")
    args = parser.parse_args()

    out = run_all(args.data_dir, args.results_dir, args.integrity_path, args.ledger_path, args.allow_repeat)
    print(f"Genesis v6 Gate 2 Verdict: {out['scorer']['global_verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
