"""Session 4 runner for the 27-variant Genesis v2 grid, stress tests, probes, and reports.

Implements Phase 4B orchestration (to be executed on frozen data only after Gate 1 PASS
and owner approval). Supports in-memory DataFrame injection so Phase 4A synthetic tests
never touch v2/data/*.csv.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v2.benchmark import solve_benchmark
from v2.data_loader import DEFAULT_DATA_DIR, load_aligned_data
from v2.diagnostics import (
    DEFAULT_C4_SLICES,
    compute_diagnostic_c2,
    compute_diagnostic_c4,
    compute_diagnostic_c5,
    make_kill_switch_policy,
    run_diagnostic_c1a,
    run_diagnostic_c1b,
    run_diagnostic_c3,
)
from v2.episodes import compute_episode_drawdowns, find_spy_episodes
from v2.metrics import cagr_gap_pp, compute_cagr, compute_ledger_metrics, compute_max_drawdown, whipsaw_pp
from v2.portfolio_engine import run_portfolio_engine
from v2.scorer import (
    CENTER_K,
    CENTER_N,
    CENTER_TARGET_VOL,
    GAP_LIMIT_PP,
    GRID_KS,
    GRID_NS,
    GRID_TARGET_VOLS,
    MAX_DD_LIMIT,
    SCORER_EPS,
    WHIPSAW_LIMIT_PP,
    is_incomplete_episode,
    score_grid,
)
from v2.vol_signal import compute_vol_target_weights

MANIFEST_PATH = DEFAULT_DATA_DIR / "MANIFEST.json"
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _extract_spy_close_series(spy_adj: pd.DataFrame) -> pd.Series:
    """Return SPY adjusted close Series indexed by string date."""
    if "date" in spy_adj.columns:
        out = spy_adj.set_index("date")["close"].astype(float)
    else:
        out = spy_adj["close"].astype(float)
    out.index = out.index.astype(str)
    return out


def _extract_date_list(df: pd.DataFrame) -> list[str]:
    """Return sorted string date list from a price DataFrame."""
    if "date" in df.columns:
        return [str(d) for d in df["date"].tolist()]
    return [str(d) for d in df.index.tolist()]


def _sanitize_json(obj: Any) -> Any:
    """Recursively convert numpy/pandas/NaN values into strict RFC-8259 JSON types."""
    if isinstance(obj, dict):
        return {str(k): _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json(v) for v in obj]
    if isinstance(obj, pd.DataFrame):
        return _sanitize_json(obj.to_dict(orient="records"))
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        fval = float(obj)
        return None if not math.isfinite(fval) else fval
    if obj is None or isinstance(obj, str):
        return obj
    return str(obj)


def _format_pct(val: float | None, decimals: int = 2) -> str:
    if val is None or (isinstance(val, float) and not math.isfinite(val)):
        return "N/A"
    return f"{val * 100.0:.{decimals}f}%"


def _format_num(val: float | None, decimals: int = 2) -> str:
    if val is None or (isinstance(val, float) and not math.isfinite(val)):
        return "N/A"
    return f"{val:.{decimals}f}"


def _render_markdown_report(payload: dict[str, Any]) -> str:
    """Render Table 1, Table 2 (Diagnostics C1-C5 & Probes), and C7 outcome banner."""
    verdict_info = payload["verdict"]
    verdict_str = verdict_info["verdict"]
    variants = payload["variants"]
    top3_eps = payload["top3_episodes"]
    probes = payload["probes"]
    diag = payload["diagnostics"]

    lines: list[str] = [
        "# Genesis v2 — Phase 2 Baseline Backtest Report",
        "",
        f"## Diagnostic C7 Outcome: **{verdict_str}**",
        "",
        f"- **Start Date**: `{payload['start_date']}`",
        f"- **First Trading Date**: `{payload['first_trading_date']}`",
        f"- **Trading Days**: `{payload['trading_days']}`",
        f"- **Criterion 1 (All 27 Max DD <= 10.00%)**: `{verdict_info['c1_grid']['n_pass']}/27` "
        f"(Pass: `{verdict_info['c1_grid']['passed']}`)",
        f"- **Criterion 2 (Plateau >= 21/27 CAGR Gap <= 1.00 pp)**: `{verdict_info['c2_plateau']['n_pass']}/27` "
        f"(Pass: `{verdict_info['c2_plateau']['passed']}`)",
        f"- **Centre (10% / 40 / 8%) Pass C1/C2/C3/C5**: "
        f"C1=`{verdict_info['center_c1']['passed']}`, "
        f"C2=`{verdict_info['center_c2']['passed']}`, "
        f"C3=`{verdict_info['center_c3']['passed']}`, "
        f"C5=`{verdict_info['center_c5']['passed']}`",
        "",
    ]
    if verdict_info["reasons"]:
        lines.append("### Failure Reasons")
        for reason in verdict_info["reasons"]:
            lines.append(f"- {reason}")
        lines.append("")

    # Top-3 SPY Episodes Header
    lines.append("## Top-3 SPY Drawdown Episodes (DEC-2 / DEC-6)")
    lines.append("")
    lines.append("| Rank | Start | Trough | End | Status | Truncated | SPY Depth |")
    lines.append("|---|---|---|---|---|---|---|")
    for rank, ep in enumerate(top3_eps, start=1):
        lines.append(
            f"| {rank} | {ep['start_date']} | {ep['trough_date']} | {ep['end_date']} | "
            f"{ep['status']} | {ep['truncated']} | {_format_pct(ep['depth'])} |"
        )
    lines.append("")

    # Table 1: Full 27-Variant Grid Log
    lines.append("## Table 1: Full 27-Variant Grid Log (Base Run + Centre Stress Summary)")
    lines.append("")
    lines.append(
        "| ID | Target Vol | N | K | CAGR | Vol | Sharpe | Sortino | Calmar | Max DD | "
        "Max DD Dur | Turnover | Avg SPY | Triggers | Incomplete | Whipsaw (pp) | "
        "Ep1 (Loc/Glob) | Ep2 (Loc/Glob) | Ep3 (Loc/Glob) | Bench W | Bench CAGR | "
        "CAGR Gap (pp) | LF Max DD | LF Gap (pp) | DC Max DD | DC Gap (pp) | "
        "Pass C1 | Pass C2 | Pass C3 | Pass C5 |"
    )
    lines.append("|" + "|".join(["---"] * 30) + "|")
    for row in variants:
        ep_strs = []
        for idx in range(3):
            if idx < len(row["episode_drawdowns"]):
                epd = row["episode_drawdowns"][idx]
                ep_strs.append(
                    f"{_format_pct(epd['window_local_dd'])} / {_format_pct(epd['global_dd'])}"
                )
            else:
                ep_strs.append("N/A")
        p_c3 = "N/A" if row["pass_c3"] is None else str(row["pass_c3"])
        p_c5 = "N/A" if row["pass_c5"] is None else str(row["pass_c5"])
        lines.append(
            f"| {row['variant_id']} | {_format_pct(row['target_vol'], 0)} | {row['N']} | "
            f"{_format_pct(row['K'], 0)} | {_format_pct(row['cagr'])} | "
            f"{_format_pct(row['annualized_vol'])} | {_format_num(row['sharpe_ratio'])} | "
            f"{_format_num(row['sortino_ratio'])} | {_format_num(row['calmar_ratio'])} | "
            f"{_format_pct(row['max_dd'])} | {row['max_dd_duration']} | "
            f"{_format_pct(row['annualized_turnover'])} | {_format_pct(row['avg_spy_exposure'])} | "
            f"{row['trigger_count']} | {row['is_incomplete']} | {_format_num(row['whipsaw_pp'])} | "
            f"{ep_strs[0]} | {ep_strs[1]} | {ep_strs[2]} | "
            f"{_format_pct(row['bench_spy_weight'])} | {_format_pct(row['bench_cagr'])} | "
            f"{_format_num(row['cagr_gap_pp'])} | {_format_pct(row['late_fill_max_dd'])} | "
            f"{_format_num(row['late_fill_cagr_gap_pp'])} | {_format_pct(row['doubled_cost_max_dd'])} | "
            f"{_format_num(row['doubled_cost_cagr_gap_pp'])} | {row['pass_c1']} | "
            f"{row['pass_c2']} | {p_c3} | {p_c5} |"
        )
    lines.append("")

    # Table 2: Pre-Registered Diagnostics (Informational Only)
    lines.append("## Table 2: Pre-Registered Diagnostics Log (Informational Only — Cannot Rescue or Ship)")
    lines.append("")

    # Diagnostic C1a
    lines.append("### Diagnostic C1a: Vol Rule Only (No Kill Switch)")
    lines.append("")
    lines.append("| Target Vol | N | CAGR | Vol | Sharpe | Max DD | Turnover | Avg SPY |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in diag["c1a"]["summary"]:
        lines.append(
            f"| {_format_pct(r['target_vol'], 0)} | {r['N']} | {_format_pct(r['cagr'])} | "
            f"{_format_pct(r['annualized_vol'])} | {_format_num(r['sharpe_ratio'])} | "
            f"{_format_pct(r['max_dd'])} | {_format_pct(r['annualized_turnover'])} | "
            f"{_format_pct(r['avg_spy_exposure'])} |"
        )
    lines.append("")

    # Diagnostic C1b
    lines.append("### Diagnostic C1b: Kill Switch Only on 100% SPY")
    lines.append("")
    lines.append("| K | CAGR | Vol | Sharpe | Max DD | Triggers | Avg SPY | Incomplete |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in diag["c1b"]["summary"]:
        lines.append(
            f"| {_format_pct(r['K'], 0)} | {_format_pct(r['cagr'])} | "
            f"{_format_pct(r['annualized_vol'])} | {_format_num(r['sharpe_ratio'])} | "
            f"{_format_pct(r['max_dd'])} | {r['trigger_count']} | "
            f"{_format_pct(r['avg_spy_exposure'])} | {r['is_incomplete']} |"
        )
    lines.append("")

    # Diagnostic C2
    c2 = diag["c2"]
    lines.append("### Diagnostic C2: Overshoot, Reset-Chain Trough & Calendar-Year Vol (Centre Variant)")
    lines.append("")
    lines.append(
        f"- **Largest Single-Event Overshoot**: `{_format_pct(c2['largest_single_event_overshoot_dd'], 4)}`"
    )
    lines.append(
        f"- **Worst Reset-Chain Trough DD**: `{_format_pct(c2['worst_reset_chain_dd'], 4)}`"
    )
    lines.append(f"- **Trigger Event Count**: `{c2['trigger_event_count']}`")
    lines.append("")
    lines.append("| Trigger Date | Entry Date | Status | Trigger Close Op DD | Post-Entry Open DD | Overshoot DD | Reset-Chain Trough DD | Recovered | Recovery Date |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for ev in c2["events"]:
        lines.append(
            f"| {ev['trigger_date']} | {ev['entry_date'] or 'N/A'} | {ev['status']} | "
            f"{_format_pct(ev['trigger_close_op_dd'])} | {_format_pct(ev['post_entry_open_dd'])} | "
            f"{_format_pct(ev['single_event_overshoot_dd'], 4)} | {_format_pct(ev['chain_trough_dd'])} | "
            f"{ev['recovered']} | {ev['recovery_date'] or 'N/A'} |"
        )
    lines.append("")
    lines.append("| Year | Trading Days | Realized Vol | Target Vol | Diff |")
    lines.append("|---|---|---|---|---|")
    for yrow in c2["annual_realized_vol"]:
        lines.append(
            f"| {yrow['year']} | {yrow['trading_days']} | {_format_pct(yrow['realized_vol'])} | "
            f"{_format_pct(yrow['target_vol'])} | {_format_pct(yrow['vol_diff'])} |"
        )
    lines.append("")

    # Diagnostic C3
    lines.append("### Diagnostic C3: Cash-Leg Bound (SHY Raw Prices Across 27 Variants)")
    lines.append("")
    lines.append("| Target Vol | N | K | Raw-SHY CAGR | Raw-SHY Max DD | Adj minus Raw CAGR (pp) | Triggers | Incomplete |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in diag["c3"]["summary"]:
        lines.append(
            f"| {_format_pct(r['target_vol'], 0)} | {r['N']} | {_format_pct(r['K'], 0)} | "
            f"{_format_pct(r['cagr_raw_shy'])} | {_format_pct(r['max_dd_raw_shy'])} | "
            f"{_format_num(r['cagr_diff_pp'], 4)} | {r['trigger_count']} | {r['is_incomplete']} |"
        )
    lines.append("")

    # Diagnostic C4
    lines.append("### Diagnostic C4: Sub-Period Descriptive Table (Centre Strategy & Base Benchmark, Method A)")
    lines.append("")
    lines.append("| Slice | Days | Strat CAGR | Strat Vol | Strat Sharpe | Strat Max DD | Bench CAGR | Bench Vol | Bench Sharpe | Bench Max DD |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for srow in diag["c4"]["slices"]:
        lines.append(
            f"| {srow['slice_start']}..{srow['slice_end']} | {srow['trading_days']} | "
            f"{_format_pct(srow['strategy_cagr'])} | {_format_pct(srow['strategy_vol'])} | "
            f"{_format_num(srow['strategy_sharpe'])} | {_format_pct(srow['strategy_max_dd'])} | "
            f"{_format_pct(srow['benchmark_cagr'])} | {_format_pct(srow['benchmark_vol'])} | "
            f"{_format_num(srow['benchmark_sharpe'])} | {_format_pct(srow['benchmark_max_dd'])} |"
        )
    lines.append("")

    # Diagnostic C5
    c5 = diag["c5"]
    lines.append("### Diagnostic C5: Overfitting Log & Deflated Sharpe Ratio (Bailey & Lopez de Prado 2014)")
    lines.append("")
    lines.append(f"- **Cross-Sectional Daily Sharpe Variance (V_SR, 27 variants)**: `{c5['v_sr']:.8e}`")
    lines.append(f"- **Excluded Caveat**: {c5['trial_breakdown']['excluded_caveat']}")
    lines.append("")
    lines.append("| Target | Variant | T | Daily SR | Skew (gamma_3) | Non-Excess Kurt (gamma_4) | M | SR_0(M) | DSR(M) |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for label, block in (("Best SR (27)", c5["best_variant"]), ("Centre (10/40/8)", c5["center_variant"])):
        v = block["variant"]
        v_str = f"{_format_pct(v['target_vol'], 0)}/{v['N']}/{_format_pct(v['K'], 0)}"
        for m_val in c5["trial_counts"]:
            dsr_entry = block["dsr_by_m"][m_val]
            lines.append(
                f"| {label} | {v_str} | {block['T']} | {block['sr_daily']:.6f} | "
                f"{block['gamma_3']:.4f} | {block['gamma_4']:.4f} | {m_val} | "
                f"{dsr_entry['sr_0']:.6f} | {dsr_entry['dsr']:.4f} |"
            )
    lines.append("")

    # Read-Only Probes & Tripwire
    lines.append("### Read-Only Probes & Episode-Depth Tie Tripwire")
    lines.append("")
    lines.append(f"- **Tripwire Status**: `{probes['tie_tripwire']['status']}` (min adjacent depth gap: `{probes['tie_tripwire']['min_adjacent_depth_diff']}`)")
    lines.append(f"- **Probe (a) — C4 Slice Same-Day Pre-Slice Drawdown Recovery**: `any={probes['probe_a']['any_same_day_recovery']}`")
    for ps in probes["probe_a"]["slices"]:
        lines.append(
            f"  - `{ps['slice_start']}..{ps['slice_end']}` (first_td=`{ps['first_trading_date']}`): "
            f"`has_same_day_recovery={ps['has_same_day_recovery']}`"
        )
    lines.append(f"- **Probe (b) — Truncated SPY Episodes (`truncated=True`)**: count=`{len(probes['probe_b'])}`")
    for pe in probes["probe_b"]:
        lines.append(
            f"  - `{pe['start_date']}..{pe['end_date']}` (depth=`{_format_pct(pe['depth'])}`, "
            f"active_trading_days=`{pe['active_trading_days']}`, "
            f"full_episode_trading_days=`{pe['full_episode_trading_days']}`)"
        )
    lines.append("")
    lines.append("---")
    lines.append(f"## Final Outcome Box (Diagnostic C7): **{verdict_str}**")
    lines.append("")
    return "\n".join(lines)


def run_phase2_grid(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_date: str = "2002-08",
    c4_slices: tuple[tuple[str, str], ...] = DEFAULT_C4_SLICES,
    spy_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
    shy_raw_df: pd.DataFrame | None = None,
    verify_hashes: bool = True,
    output_dir: Path | str | None = None,
    min_warmup_returns: int = 60,
) -> dict[str, Any]:
    """Execute the 27-variant base grid, centre whipsaw & stress runs, C1-C5, probes, and scorer."""
    in_memory_mode = any(x is not None for x in (spy_adj_df, shy_adj_df, shy_raw_df))
    if in_memory_mode:
        if spy_adj_df is None or shy_adj_df is None or shy_raw_df is None:
            raise ValueError(
                "In-memory mode requires spy_adj_df, shy_adj_df, and shy_raw_df to all be provided"
            )
        aligned = load_aligned_data(
            start_month=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=False,
            spy_adj_df=spy_adj_df,
            shy_adj_df=shy_adj_df,
        )
    else:
        aligned = load_aligned_data(
            data_dir=data_dir,
            start_month=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=verify_hashes,
        )

    spy_adj = aligned["spy_adj"]
    shy_adj = aligned["shy_adj"]
    spy_dates_all = _extract_date_list(spy_adj)
    sample_start_date = str(aligned["first_trading_date"])

    # 2. Full episode extraction (before slicing top 3).
    all_episodes = find_spy_episodes(spy_adj, start_date=start_date, top_k=len(spy_adj))

    # 3. Episode-Depth Tie Tripwire (1e-9 on adjacent ranked episodes).
    min_adj_diff: float | None = None
    for idx in range(len(all_episodes) - 1):
        diff = abs(float(all_episodes[idx]["depth"]) - float(all_episodes[idx + 1]["depth"]))
        if min_adj_diff is None or diff < min_adj_diff:
            min_adj_diff = diff
        if diff <= 1e-9:
            raise RuntimeError("TRIPWIRE_EPISODE_DEPTH_TIE")

    # 4. Top-3 episodes.
    top3_episodes = all_episodes[:3]

    # 5. Read-only Probes (a) and (b).
    probe_a_slices: list[dict[str, Any]] = []
    for slice_start, slice_end in c4_slices:
        candidates = [d for d in spy_dates_all if d >= slice_start]
        if candidates:
            first_td = candidates[0]
            slice_eps = find_spy_episodes(
                spy_adj, start_date=slice_start, top_k=len(spy_adj)
            )
            matches = [
                ep
                for ep in slice_eps
                if ep["truncated"] is True and str(ep["end_date"]) == first_td
            ]
            probe_a_slices.append(
                {
                    "slice_start": slice_start,
                    "slice_end": slice_end,
                    "first_trading_date": first_td,
                    "has_same_day_recovery": bool(matches),
                    "matching_episodes": matches,
                }
            )
        else:
            probe_a_slices.append(
                {
                    "slice_start": slice_start,
                    "slice_end": slice_end,
                    "first_trading_date": None,
                    "has_same_day_recovery": False,
                    "matching_episodes": [],
                }
            )

    probe_b_list: list[dict[str, Any]] = []
    for ep in all_episodes:
        if ep["truncated"] is True:
            ep_start = str(ep["start_date"])
            ep_end = str(ep["end_date"])
            active_start = max(ep_start, sample_start_date)
            active_days = sum(1 for d in spy_dates_all if active_start <= d <= ep_end)
            full_days = sum(1 for d in spy_dates_all if ep_start <= d <= ep_end)
            probe_b_list.append(
                {
                    "start_date": ep_start,
                    "trough_date": str(ep["trough_date"]),
                    "end_date": ep_end,
                    "depth": float(ep["depth"]),
                    "status": str(ep["status"]),
                    "active_start_date": active_start,
                    "active_trading_days": int(active_days),
                    "full_episode_trading_days": int(full_days),
                }
            )

    # 6. Run Diagnostic C1a first (retaining (0.10, 40) no-KS ledger for Criterion 3 whipsaw).
    c1a_res = run_diagnostic_c1a(
        start_date=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=False,
        spy_adj_df=spy_adj,
        shy_adj_df=shy_adj,
    )
    center_no_ks_ledger = c1a_res["ledgers"][(CENTER_TARGET_VOL, CENTER_N)]
    cagr_center_no_ks = compute_cagr(center_no_ks_ledger, initial_equity=1.0)

    # 7. Run all 27 base variants.
    spy_close_series = _extract_spy_close_series(spy_adj)
    target_weights_by_vol_n: dict[tuple[float, int], pd.Series] = {}
    for tv in GRID_TARGET_VOLS:
        for n_val in GRID_NS:
            target_weights_by_vol_n[(float(tv), int(n_val))] = compute_vol_target_weights(
                spy_close_series, float(tv), int(n_val)
            )["target_spy_weight"]

    variant_rows: list[dict[str, Any]] = []
    base_ledgers: dict[tuple[float, int, float], pd.DataFrame] = {}
    base_cagrs: dict[tuple[float, int, float], float] = {}
    center_bench: dict[str, Any] | None = None
    center_ledger: pd.DataFrame | None = None
    center_cagr: float | None = None

    variant_id = 0
    for tv in GRID_TARGET_VOLS:
        for n_val in GRID_NS:
            target_w = target_weights_by_vol_n[(float(tv), int(n_val))]
            for k_val in GRID_KS:
                variant_id += 1
                kf = float(k_val)
                key = (float(tv), int(n_val), kf)

                ledger = run_portfolio_engine(
                    spy_adj,
                    shy_adj,
                    target_w,
                    start_date=start_date,
                    rebalance_buffer=0.05,
                    cost_rate=0.0003,
                    initial_equity=1.0,
                    fill_delay=1,
                    kill_switch_policy=make_kill_switch_policy(
                        kf, pause_days=21, initial_peak=1.0
                    ),
                )
                metrics = compute_ledger_metrics(ledger, initial_equity=1.0, initial_peak=1.0)
                incomplete = is_incomplete_episode(
                    ledger, K=kf, fill_delay=1, pause_days=21, initial_peak=1.0
                )
                bench = solve_benchmark(
                    spy_adj,
                    shy_adj,
                    start_date=start_date,
                    target_max_dd=float(metrics["max_dd"]),
                    cost_rate=0.0003,
                    tol=0.0001,
                    initial_equity=1.0,
                )
                gap_pp = cagr_gap_pp(float(bench["cagr"]), float(metrics["cagr"]))
                ep_dds = compute_episode_drawdowns(ledger, top3_episodes, initial_peak=1.0)

                base_ledgers[key] = ledger
                base_cagrs[key] = float(metrics["cagr"])

                is_center = (
                    abs(float(tv) - CENTER_TARGET_VOL) <= 1e-9
                    and int(n_val) == CENTER_N
                    and abs(kf - CENTER_K) <= 1e-9
                )
                if is_center:
                    center_bench = bench
                    center_ledger = ledger
                    center_cagr = float(metrics["cagr"])

                variant_rows.append(
                    {
                        "variant_id": variant_id,
                        "target_vol": float(tv),
                        "N": int(n_val),
                        "K": kf,
                        "is_center": is_center,
                        "cagr": float(metrics["cagr"]),
                        "annualized_vol": float(metrics["annualized_vol"]),
                        "sharpe_ratio": float(metrics["sharpe_ratio"]),
                        "sortino_ratio": float(metrics["sortino_ratio"]),
                        "calmar_ratio": float(metrics["calmar_ratio"]),
                        "max_dd": float(metrics["max_dd"]),
                        "max_dd_duration": int(metrics["max_dd_duration"]),
                        "annualized_turnover": float(metrics["annualized_turnover"]),
                        "avg_spy_exposure": float(metrics["avg_spy_exposure"]),
                        "trigger_count": int(metrics["trigger_count"]),
                        "is_incomplete": bool(incomplete),
                        "bench_spy_weight": float(bench["spy_weight"]),
                        "bench_max_dd": float(bench["max_dd"]),
                        "bench_cagr": float(bench["cagr"]),
                        "cagr_gap_pp": float(gap_pp),
                        "episode_drawdowns": ep_dds,
                        "whipsaw_pp": float("nan"),
                        "late_fill_max_dd": float("nan"),
                        "late_fill_cagr_gap_pp": float("nan"),
                        "late_fill_is_incomplete": None,
                        "doubled_cost_max_dd": float("nan"),
                        "doubled_cost_cagr_gap_pp": float("nan"),
                        "doubled_cost_is_incomplete": None,
                        "pass_c1": bool(float(metrics["max_dd"]) <= MAX_DD_LIMIT + SCORER_EPS),
                        "pass_c2": bool(float(gap_pp) <= GAP_LIMIT_PP + SCORER_EPS),
                        "pass_c3": None,
                        "pass_c5": None,
                    }
                )

    assert center_bench is not None and center_ledger is not None and center_cagr is not None

    # 8. Centre-only Criterion 3 whipsaw & Criterion 5 stress runs (fixed base-run benchmark, DEC-4).
    center_target_w = target_weights_by_vol_n[(CENTER_TARGET_VOL, CENTER_N)]
    center_whipsaw_val = whipsaw_pp(cagr_center_no_ks, center_cagr)

    ledger_lf = run_portfolio_engine(
        spy_adj,
        shy_adj,
        center_target_w,
        start_date=start_date,
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        initial_equity=1.0,
        fill_delay=2,
        kill_switch_policy=make_kill_switch_policy(CENTER_K, pause_days=21, initial_peak=1.0),
    )
    lf_max_dd = compute_max_drawdown(ledger_lf, initial_peak=1.0)
    lf_cagr = compute_cagr(ledger_lf, initial_equity=1.0)
    lf_gap_pp = cagr_gap_pp(float(center_bench["cagr"]), lf_cagr)
    lf_incomplete = is_incomplete_episode(
        ledger_lf, K=CENTER_K, fill_delay=2, pause_days=21, initial_peak=1.0
    )

    ledger_dc = run_portfolio_engine(
        spy_adj,
        shy_adj,
        center_target_w,
        start_date=start_date,
        rebalance_buffer=0.05,
        cost_rate=0.0006,
        initial_equity=1.0,
        fill_delay=1,
        kill_switch_policy=make_kill_switch_policy(CENTER_K, pause_days=21, initial_peak=1.0),
    )
    dc_max_dd = compute_max_drawdown(ledger_dc, initial_peak=1.0)
    dc_cagr = compute_cagr(ledger_dc, initial_equity=1.0)
    dc_gap_pp = cagr_gap_pp(float(center_bench["cagr"]), dc_cagr)
    dc_incomplete = is_incomplete_episode(
        ledger_dc, K=CENTER_K, fill_delay=1, pause_days=21, initial_peak=1.0
    )

    for row in variant_rows:
        if row["is_center"]:
            row["whipsaw_pp"] = float(center_whipsaw_val)
            row["late_fill_max_dd"] = float(lf_max_dd)
            row["late_fill_cagr_gap_pp"] = float(lf_gap_pp)
            row["late_fill_is_incomplete"] = bool(lf_incomplete)
            row["doubled_cost_max_dd"] = float(dc_max_dd)
            row["doubled_cost_cagr_gap_pp"] = float(dc_gap_pp)
            row["doubled_cost_is_incomplete"] = bool(dc_incomplete)
            row["pass_c3"] = bool(float(center_whipsaw_val) <= WHIPSAW_LIMIT_PP + SCORER_EPS)
            row["pass_c5"] = bool(
                (lf_max_dd <= MAX_DD_LIMIT + SCORER_EPS)
                and (lf_gap_pp <= GAP_LIMIT_PP + SCORER_EPS)
                and (dc_max_dd <= MAX_DD_LIMIT + SCORER_EPS)
                and (dc_gap_pp <= GAP_LIMIT_PP + SCORER_EPS)
            )

    variants_df = pd.DataFrame(variant_rows)

    # 9. Score via score_grid (Diagnostic C7).
    verdict = score_grid(variants_df)

    # 10. Run remaining pre-registered diagnostics (C1b, C2, C3, C4, C5).
    c1b_res = run_diagnostic_c1b(
        start_date=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=False,
        spy_adj_df=spy_adj,
        shy_adj_df=shy_adj,
    )
    c2_res = compute_diagnostic_c2(
        center_ledger,
        K=CENTER_K,
        target_vol=CENTER_TARGET_VOL,
        fill_delay=1,
        pause_days=21,
        initial_peak=1.0,
    )
    if in_memory_mode:
        c3_res = run_diagnostic_c3(
            start_date=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=False,
            spy_adj_df=spy_adj,
            shy_raw_df=shy_raw_df,
            base_cagrs=base_cagrs,
        )
    else:
        c3_res = run_diagnostic_c3(
            data_dir=data_dir,
            start_date=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=verify_hashes,
            base_cagrs=base_cagrs,
        )
    c4_res = compute_diagnostic_c4(
        center_ledger,
        center_bench["ledger"],
        slices=c4_slices,
        initial_equity=1.0,
    )
    c5_res = compute_diagnostic_c5(
        base_ledgers,
        trial_counts=(27, 39, 68),
        initial_equity=1.0,
        center_key=(CENTER_TARGET_VOL, CENTER_N, CENTER_K),
    )

    payload: dict[str, Any] = {
        "start_date": start_date,
        "first_trading_date": sample_start_date,
        "trading_days": int(len(center_ledger)),
        "verdict": verdict,
        "top3_episodes": top3_episodes,
        "variants": variant_rows,
        "probes": {
            "tie_tripwire": {
                "status": "CLEAR",
                "threshold": 1e-9,
                "episode_count": len(all_episodes),
                "min_adjacent_depth_diff": min_adj_diff,
            },
            "probe_a": {
                "any_same_day_recovery": any(
                    s["has_same_day_recovery"] for s in probe_a_slices
                ),
                "slices": probe_a_slices,
            },
            "probe_b": probe_b_list,
        },
        "diagnostics": {
            "c1a": {"summary": c1a_res["summary"]},
            "c1b": {"summary": c1b_res["summary"]},
            "c2": c2_res,
            "c3": {"summary": c3_res["summary"]},
            "c4": {"slices": c4_res["slices"]},
            "c5": c5_res,
        },
    }

    # 11. Persist outputs only when output_dir is explicitly provided.
    if output_dir is not None:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        json_path = out_path / "phase2_grid_metrics.json"
        md_path = out_path / "phase2_baseline_report.md"

        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(_sanitize_json(payload), fh, indent=2, allow_nan=False)

        md_text = _render_markdown_report(payload)
        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(md_text)

    return {
        **payload,
        "variants_df": variants_df,
        "center_ledger": center_ledger,
        "center_no_ks_ledger": center_no_ks_ledger,
        "center_late_fill_ledger": ledger_lf,
        "center_doubled_cost_ledger": ledger_dc,
        "center_bench": center_bench,
    }


if __name__ == "__main__":
    run_phase2_grid(output_dir=DEFAULT_RESULTS_DIR)
