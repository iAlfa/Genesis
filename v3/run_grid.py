"""Genesis v3 single-shot frozen Gate 2 grid runner & report generator (SPEC Sections 4-5).

Accepts optional in-memory synthetic DataFrames (`in_memory_data`) so synthetic tests
never read real CSVs from disk. When run against disk data, verifies MANIFEST.json
SHA-256 hashes once, writes strict RFC-8259 JSON (`allow_nan=False`) to
`v3/results/v3_grid_metrics.json` and `v3/results/v3_baseline_report.md`, and appends
a guarded run record to `v3/TRIAL_LEDGER.json`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v3.benchmark import run_benchmark, solve_benchmark
from v3.data_loader import DEFAULT_DATA_DIR, compute_sha256, load_aligned_pair, verify_manifest_hashes
from v3.diagnostics import (
    DEFAULT_CRISIS_WINDOWS,
    DEFAULT_SUBPERIOD_SLICES,
    compute_diagnostic_d1_series_suite,
    compute_diagnostic_d2_direct_tests,
    compute_diagnostic_d3_subperiods_and_loco,
    compute_diagnostic_d5_ablations,
)
from v3.episodes import check_episode_tie_tripwire, compute_episode_drawdowns, find_equity_episodes
from v3.metrics import (
    cagr_gap_pp,
    compute_active_returns,
    compute_cagr,
    compute_excess_returns_over_shy,
    compute_ledger_metrics,
    compute_max_drawdown,
)
from v3.portfolio_engine import run_portfolio_engine
from v3.scorer import (
    CENTER_N,
    CENTER_TARGET_VOL,
    GRID_NS,
    GRID_TARGET_VOLS,
    REQUIRED_ETFS,
    score_etf_grid,
    score_v3_all_etfs,
)
from v3.validation import normalize_price_df
from v3.vol_signal import compute_vol_target_weights

DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_LEDGER_PATH = Path(__file__).resolve().parent / "TRIAL_LEDGER.json"


def _run_single_etf(
    ticker: str,
    eq_adj: pd.DataFrame,
    shy_adj: pd.DataFrame,
    shy_raw: pd.DataFrame | None,
    start_date: str,
    initial_equity: float,
    subperiod_slices: tuple[tuple[str, str], ...],
    crisis_windows: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    close_series = normalize_price_df(eq_adj, f"{ticker}_adj", required_cols=("close",))["close"]
    episodes = find_equity_episodes(eq_adj, start_date=start_date, top_k=3)
    tripwire = check_episode_tie_tripwire(eq_adj, start_date=start_date, top_k=3)

    bh_ledger = run_benchmark(
        eq_adj, shy_adj, eq_weight=1.0, start_date=start_date, cost_rate=0.0003, initial_equity=initial_equity
    )
    bh_metrics = compute_ledger_metrics(
        bh_ledger, shy_adj, initial_equity=initial_equity, initial_peak=initial_equity
    )

    variant_rows: list[dict[str, Any]] = []
    excess_ret_series: list[pd.Series] = []
    active_ret_series: list[pd.Series] = []
    center_bundle: dict[str, Any] = {}

    for variant_id, (tv, n_val) in enumerate(
        [(tv, n) for tv in GRID_TARGET_VOLS for n in GRID_NS], start=1
    ):
        weights = compute_vol_target_weights(close_series, target_vol=tv, window=n_val, demean=False)[
            "target_eq_weight"
        ]
        ledger = run_portfolio_engine(
            eq_adj,
            shy_adj,
            weights,
            start_date=start_date,
            rebalance_buffer=0.05,
            cost_rate=0.0003,
            initial_equity=initial_equity,
            fill_delay=1,
            rebalance_mode="daily_buffer",
        )
        m = compute_ledger_metrics(
            ledger, shy_adj, initial_equity=initial_equity, initial_peak=initial_equity, target_vol=tv
        )
        bench = solve_benchmark(
            eq_adj,
            shy_adj,
            start_date=start_date,
            target_max_dd=float(m["max_dd"]),
            cost_rate=0.0003,
            tol=0.0001,
            initial_equity=initial_equity,
        )
        gap = cagr_gap_pp(float(bench["cagr"]), float(m["cagr"]))
        ep_dds = compute_episode_drawdowns(ledger, episodes, initial_peak=initial_equity)

        ex_r = compute_excess_returns_over_shy(ledger, shy_adj, initial_equity=initial_equity)
        act_r = compute_active_returns(ledger, bench["ledger"], initial_equity=initial_equity)
        excess_ret_series.append(ex_r)
        active_ret_series.append(act_r)

        is_center = bool(np.isclose(tv, CENTER_TARGET_VOL, atol=1e-9) and n_val == CENTER_N)
        lf_max_dd: float | None = None
        lf_gap: float | None = None
        dc_max_dd: float | None = None
        dc_gap: float | None = None

        if is_center:
            lf_ledger = run_portfolio_engine(
                eq_adj,
                shy_adj,
                weights,
                start_date=start_date,
                rebalance_buffer=0.05,
                cost_rate=0.0003,
                initial_equity=initial_equity,
                fill_delay=2,
                rebalance_mode="daily_buffer",
            )
            lf_max_dd = compute_max_drawdown(lf_ledger, initial_peak=initial_equity)
            lf_gap = cagr_gap_pp(float(bench["cagr"]), compute_cagr(lf_ledger, initial_equity=initial_equity))

            dc_ledger = run_portfolio_engine(
                eq_adj,
                shy_adj,
                weights,
                start_date=start_date,
                rebalance_buffer=0.05,
                cost_rate=0.0006,
                initial_equity=initial_equity,
                fill_delay=1,
                rebalance_mode="daily_buffer",
            )
            dc_max_dd = compute_max_drawdown(dc_ledger, initial_peak=initial_equity)
            dc_gap = cagr_gap_pp(float(bench["cagr"]), compute_cagr(dc_ledger, initial_equity=initial_equity))

            bench_metrics = compute_ledger_metrics(
                bench["ledger"], shy_adj, initial_equity=initial_equity, initial_peak=initial_equity
            )
            center_bundle = {
                "ledger": ledger,
                "benchmark_ledger": bench["ledger"],
                "benchmark_metrics": bench_metrics,
                "benchmark_cagr": float(bench["cagr"]),
                "benchmark_weight": float(bench["eq_weight"]),
                "weights": weights,
                "base_cagr": float(m["cagr"]),
                "excess_returns": ex_r,
                "active_returns": act_r,
                "metrics": m,
                "episode_drawdowns": ep_dds,
            }

        variant_rows.append(
            {
                "id": variant_id,
                "target_vol": float(tv),
                "N": int(n_val),
                "is_center": is_center,
                **m,
                "bench_weight": float(bench["eq_weight"]),
                "bench_cagr": float(bench["cagr"]),
                "bench_max_dd": float(bench["max_dd"]),
                "cagr_gap_pp": float(gap),
                "late_fill_max_dd": lf_max_dd,
                "late_fill_cagr_gap_pp": lf_gap,
                "doubled_cost_max_dd": dc_max_dd,
                "doubled_cost_cagr_gap_pp": dc_gap,
                "episode_drawdowns": [
                    {
                        "start_date": ep["start_date"],
                        "end_date": ep["end_date"],
                        "window_local_dd": ep["window_local_dd"],
                        "global_dd": ep["global_dd"],
                    }
                    for ep in ep_dds
                ],
            }
        )

    variants_df = pd.DataFrame(variant_rows)
    score = score_etf_grid(ticker, variants_df, tripwire_status=str(tripwire["status"]))

    d1_dsr = compute_diagnostic_d1_series_suite(
        center_bundle["excess_returns"], excess_ret_series
    )
    d1_dir = compute_diagnostic_d1_series_suite(
        center_bundle["active_returns"], active_ret_series
    )
    d2_direct = compute_diagnostic_d2_direct_tests(
        center_bundle["ledger"],
        center_bundle["benchmark_ledger"],
        bh_ledger,
        shy_adj,
        initial_equity=initial_equity,
    )
    d3_sub_loco = compute_diagnostic_d3_subperiods_and_loco(
        center_bundle["ledger"],
        center_bundle["benchmark_ledger"],
        bh_ledger,
        shy_adj,
        initial_equity=initial_equity,
        slices=subperiod_slices,
        crisis_windows=crisis_windows,
    )
    d5_ablations = compute_diagnostic_d5_ablations(
        ticker=ticker,
        eq_adj=eq_adj,
        shy_adj=shy_adj,
        shy_raw=shy_raw,
        center_weights_rms=center_bundle["weights"],
        center_base_cagr=center_bundle["base_cagr"],
        fixed_bench_cagr=center_bundle["benchmark_cagr"],
        start_date=start_date,
        target_vol=CENTER_TARGET_VOL,
        window=CENTER_N,
        initial_equity=initial_equity,
    )

    return {
        "ticker": ticker,
        "trading_days": int(len(center_bundle["ledger"])),
        "first_trading_date": str(center_bundle["ledger"].index[0]),
        "last_trading_date": str(center_bundle["ledger"].index[-1]),
        "score": score,
        "center_metrics": center_bundle["metrics"],
        "matched_benchmark": center_bundle["benchmark_metrics"],
        "buy_and_hold": bh_metrics,
        "episodes": episodes,
        "center_episode_drawdowns": center_bundle["episode_drawdowns"],
        "tripwire": tripwire,
        "variants": variant_rows,
        "diagnostics": {
            "d1_dsr_excess_over_shy": d1_dsr,
            "d1_dir_active_over_bench": d1_dir,
            "d2_direct_jkm_and_cer": d2_direct,
            "d3_subperiods_and_loco": d3_sub_loco,
            "d5_ablations": d5_ablations,
        },
        "_center_excess": center_bundle["excess_returns"],
        "_center_active": center_bundle["active_returns"],
        "_excess_ret_series": excess_ret_series,
        "_active_ret_series": active_ret_series,
    }


def _fmt_pct(val: float | None) -> str:
    if val is None or not np.isfinite(val):
        return "N/A"
    return f"{val * 100.0:.2f}%"


def _fmt_num(val: float | None, digits: int = 2) -> str:
    if val is None or not np.isfinite(val):
        return "N/A"
    return f"{val:.{digits}f}"


def _render_d1_table_rows(s_label: str, suite: dict[str, Any]) -> list[str]:
    rows: list[str] = []
    tier_order = (
        "empirical_grid",
        "sampling_floor_1_over_Tm1",
        "prior_v_ann_0.10",
        "prior_v_ann_0.25",
        "prior_v_ann_0.50",
    )
    for t_key in tier_order:
        t_obj = suite["tiers"][t_key]
        if t_obj["skipped_zero_variance"]:
            rows.append(f"| {s_label} | `{t_key}` | 0.0000 | SKIP (V=0) | SKIP | SKIP | SKIP | SKIP |")
            continue
        bt = t_obj["by_trials"]
        n_cell = f"{bt['N_hat_implied']['dsr']:.4f}"
        if bt["N_hat_implied"]["small_n_fallback"]:
            n_cell += " (PSR0*)"
        rows.append(
            f"| {s_label} | `{t_key}` | {t_obj['v_ann']:.4f} | {n_cell} | "
            f"{bt['M_9']['dsr']:.4f} | {bt['M_27']['dsr']:.4f} | "
            f"{bt['M_77']['dsr']:.4f} | {bt['M_95']['dsr']:.4f} |"
        )
    return rows


def render_markdown_report(payload: dict[str, Any]) -> str:
    """Render concise, auditable Markdown Gate 2 report matching SPEC_v3.0.md."""
    g = payload["global_verdict"]
    lines: list[str] = [
        "# Genesis v3 — Frozen Gate 2 Multi-ETF Backtest Report",
        "",
        "> Educational analysis only, not financial advice. A backtest is evidence, not proof.",
        "",
        f"## Global Verdict (`V3-C7`): **{g['outcome']} — {g['verdict']}**",
        "",
        f"- **Start Date:** `{payload['start_date']}`",
        f"- **Per-ETF Outcomes:** `SPY={g['per_etf_outcomes']['SPY']}`, "
        f"`EFA={g['per_etf_outcomes']['EFA']}`, `IWM={g['per_etf_outcomes']['IWM']}`",
    ]
    if payload.get("manifest_sha256"):
        lines.append(f"- **Manifest SHA-256:** `{payload['manifest_sha256']}`")
    if g["reasons"]:
        lines.extend(["", "### Binding Failure Reasons"])
        for reason in g["reasons"]:
            lines.append(f"- {reason}")

    # Pooled 27-variant cross-ETF V3-D1 summary (Finding 5)
    pooled = payload.get("pooled_27_variant_d1")
    if pooled is not None:
        lines.extend(
            [
                "",
                "### Pooled 27-Variant Cross-ETF Correlation & Variance Summary (Diagnostic V3-D1)",
                f"- **Excess-over-SHY (27 variants across SPY/EFA/IWM):** `rho_hat={_fmt_num(pooled['excess_over_shy']['implied_trials']['rho_hat'], 4)}`, "
                f"`N_hat(27)={_fmt_num(pooled['excess_over_shy']['implied_trials']['n_hat'], 2)}`, "
                f"`v_emp_ann={_fmt_num(pooled['excess_over_shy']['v_emp_ann'], 4)}` (collapsed below `1/(T-1)` floor: `{pooled['excess_over_shy']['empirical_variance_collapsed_below_floor']}`)",
                f"- **Active-over-Benchmark (27 variants across SPY/EFA/IWM):** `rho_hat={_fmt_num(pooled['active_over_bench']['implied_trials']['rho_hat'], 4)}`, "
                f"`N_hat(27)={_fmt_num(pooled['active_over_bench']['implied_trials']['n_hat'], 2)}`, "
                f"`v_emp_ann={_fmt_num(pooled['active_over_bench']['v_emp_ann'], 4)}` (collapsed below `1/(T-1)` floor: `{pooled['active_over_bench']['empirical_variance_collapsed_below_floor']}`)",
            ]
        )

    for etf in REQUIRED_ETFS:
        res = payload["etfs"][etf]
        sc = res["score"]
        cm = res["center_metrics"]
        bm = res["matched_benchmark"]
        bh = res["buy_and_hold"]
        d1_dsr = res["diagnostics"]["d1_dsr_excess_over_shy"]
        d1_dir = res["diagnostics"]["d1_dir_active_over_bench"]
        d2 = res["diagnostics"]["d2_direct_jkm_and_cer"]
        d3 = res["diagnostics"]["d3_subperiods_and_loco"]
        d5 = res["diagnostics"]["d5_ablations"]

        lines.extend(
            [
                "",
                "---",
                f"## {etf} — Outcome: **{sc['outcome']}** (`{res['first_trading_date']}..{res['last_trading_date']}`, `{res['trading_days']}` trading days)",
                "",
                f"- **Criterion 1 (Centre Max DD <= {sc['max_dd_limit']*100:.0f}%):** `{_fmt_pct(sc['center_max_dd'])}` (`{sc['center_c1_pass']}`)",
                f"- **Criterion 2 (Centre Gap <= 1.00 pp & Plateau >= 7/9):** `{_fmt_num(sc['center_cagr_gap_pp'])} pp` (`{sc['center_c2_pass']}`), Plateau `{sc['n_c2_pass']}/9` (`{sc['c2_plateau_pass']}`)",
                f"- **Criterion 5 (Late Fill & 6 bps Stress):** Late-Fill=`{sc['late_fill_pass']}`, Doubled-Cost=`{sc['doubled_cost_pass']}`",
                f"- **Episode Tie Tripwire:** `{res['tripwire']['status']}` (min adjacent diff: `{res['tripwire']['min_adjacent_depth_diff']}`)",
                "",
                "### Table 1: 3×3 Grid Summary (Zero-Mean RMS Vol Targeting, No Kill Switch)",
                "",
                "| ID | Target Vol | N | CAGR | Ann Vol | Ex SR | Raw SR | Max DD | Dur | Turnover | Avg W | % Cap=1 | 21d CVaR 1% | Bench W | Bench CAGR | Gap (pp) | LF DD | LF Gap | DC DD | DC Gap |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for v in res["variants"]:
            lines.append(
                f"| {v['id']} | {v['target_vol']*100:.0f}% | {v['N']} | {_fmt_pct(v['cagr'])} | "
                f"{_fmt_pct(v['annualized_vol'])} | {_fmt_num(v['excess_sharpe_ratio'])} | "
                f"{_fmt_num(v['raw_sharpe_ratio'])} | {_fmt_pct(v['max_dd'])} | {v['max_dd_duration']} | "
                f"{_fmt_pct(v['annualized_turnover'])} | {_fmt_pct(v['avg_eq_exposure'])} | "
                f"{_fmt_pct(v['pct_days_capped_at_one'])} | {_fmt_pct(v['cvar_1pct_21d'])} | "
                f"{_fmt_pct(v['bench_weight'])} | {_fmt_pct(v['bench_cagr'])} | {_fmt_num(v['cagr_gap_pp'])} | "
                f"{_fmt_pct(v['late_fill_max_dd'])} | {_fmt_num(v['late_fill_cagr_gap_pp'])} | "
                f"{_fmt_pct(v['doubled_cost_max_dd'])} | {_fmt_num(v['doubled_cost_cagr_gap_pp'])} |"
            )

        # V3-D1 DSR & DIR (including Tier 1 empirical + N_hat fallback warning)
        dsr_fb = d1_dsr["implied_trials"]["n_hat"] <= 2.0
        dir_fb = d1_dir["implied_trials"]["n_hat"] <= 2.0
        lines.extend(
            [
                "",
                "### Diagnostic V3-D1 (Informational): Excess-over-SHY DSR & Active DIR",
                f"- Excess SR (ann): `{_fmt_num(d1_dsr['moments']['sr_ann'], 4)}` | `gamma_3={_fmt_num(d1_dsr['moments']['gamma_3'], 3)}`, `gamma_4={_fmt_num(d1_dsr['moments']['gamma_4'], 3)}` | Implied `N_hat={_fmt_num(d1_dsr['implied_trials']['n_hat'], 2)}` (`rho_hat={_fmt_num(d1_dsr['implied_trials']['rho_hat'], 4)}`) | `v_emp_ann={_fmt_num(d1_dsr['v_emp_ann'], 4)}` (below floor: `{d1_dsr['empirical_variance_collapsed_below_floor']}`)",
                f"- Active IR (ann): `{_fmt_num(d1_dir['moments']['sr_ann'], 4)}` | `gamma_3={_fmt_num(d1_dir['moments']['gamma_3'], 3)}`, `gamma_4={_fmt_num(d1_dir['moments']['gamma_4'], 3)}` | Implied `N_hat={_fmt_num(d1_dir['implied_trials']['n_hat'], 2)}` (`rho_hat={_fmt_num(d1_dir['implied_trials']['rho_hat'], 4)}`) | `v_emp_ann={_fmt_num(d1_dir['v_emp_ann'], 4)}` (below floor: `{d1_dir['empirical_variance_collapsed_below_floor']}`)",
            ]
        )
        if dsr_fb or dir_fb:
            lines.append(
                "- **`*` Warning `[single-trial PSR(0) fallback: N_hat <= 2.0]`:** Implied independent trials `N_hat <= 2.0`; the `N_hat` column reports unadjusted single-trial `PSR(0)` rather than deflated `DSR` (Bailey & Lopez de Prado Appendix B)."
            )
        lines.extend(
            [
                "",
                "| Series | Variance Tier | V_ann | N_hat | M=9 | M=27 | M=77 | M=95 |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        lines.extend(_render_d1_table_rows("Excess DSR", d1_dsr))
        lines.extend(_render_d1_table_rows("Active DIR", d1_dir))

        # V3-D2 Direct JKM & CER
        jkm_bh = d2["vs_buy_and_hold"]["jkm_delta_sr"]
        jkm_bm = d2["vs_matched_benchmark"]["jkm_delta_sr"]
        cer_bh = d2["vs_buy_and_hold"]["cer"]
        cer_bm = d2["vs_matched_benchmark"]["cer"]
        lines.extend(
            [
                "",
                "### Diagnostic V3-D2 (Informational): Direct JKM Delta-SR & DeMiguel Delta-CER",
                f"- **vs. 100% {etf} Buy-and-Hold:** ΔSR=`{_fmt_num(jkm_bh['delta_sr_ann'], 4)}` (`z={_fmt_num(jkm_bh['z_stat'])}`, `p={_fmt_num(jkm_bh['p_value'], 4)}`) | ΔCER (pp): γ=2 `{_fmt_num(cer_bh['gamma_2']['delta_cer_pp'])}`, γ=5 `{_fmt_num(cer_bh['gamma_5']['delta_cer_pp'])}`, γ=10 `{_fmt_num(cer_bh['gamma_10']['delta_cer_pp'])}`",
                f"- **vs. Matched Static Benchmark:** ΔSR=`{_fmt_num(jkm_bm['delta_sr_ann'], 4)}` (`z={_fmt_num(jkm_bm['z_stat'])}`, `p={_fmt_num(jkm_bm['p_value'], 4)}`) | ΔCER (pp): γ=2 `{_fmt_num(cer_bm['gamma_2']['delta_cer_pp'])}`, γ=5 `{_fmt_num(cer_bm['gamma_5']['delta_cer_pp'])}`, γ=10 `{_fmt_num(cer_bm['gamma_10']['delta_cer_pp'])}`",
            ]
        )

        # V3-D3 Sub-periods, LOCO (with ΔCER vs bench & B&H), and Top-3 Episodes
        lines.extend(
            [
                "",
                "### Diagnostic V3-D3 (Informational): Sub-Periods, Leave-One-Crisis-Out & Top-3 Episodes",
                "",
                "| Slice | Strat CAGR | Bench CAGR | Gap (pp) | Strat Ex SR | Bench Ex SR | Strat Max DD | Bench Max DD |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for sp in d3["subperiods"]:
            lines.append(
                f"| `{sp['first_date']}..{sp['last_date']}` | {_fmt_pct(sp['strategy_cagr'])} | "
                f"{_fmt_pct(sp['benchmark_cagr'])} | {_fmt_num(sp['cagr_gap_pp'])} | "
                f"{_fmt_num(sp['strategy_excess_sharpe'])} | {_fmt_num(sp['benchmark_excess_sharpe'])} | "
                f"{_fmt_pct(sp['strategy_max_dd'])} | {_fmt_pct(sp['benchmark_max_dd'])} |"
            )

        for loco_name, lr in d3["leave_one_crisis_out"].items():
            lbm = lr["vs_matched_benchmark_cer"]
            lbh = lr["vs_bh_cer"]
            lines.append(
                f"- **LOCO `{loco_name}`** (removed `{lr['days_removed']}` days): Strat CAGR `{_fmt_pct(lr['strategy_cagr'])}` vs Bench `{_fmt_pct(lr['benchmark_cagr'])}` (gap `{_fmt_num(lr['cagr_gap_pp'])} pp`), Ex SR `{_fmt_num(lr['strategy_excess_sharpe'])}` vs Bench `{_fmt_num(lr['benchmark_excess_sharpe'])}` (JKM `p={_fmt_num(lr['vs_matched_benchmark_jkm']['p_value'], 4)}`, ΔCER γ=5 `{_fmt_num(lbm['gamma_5']['delta_cer_pp'])} pp`) | vs B&H Ex SR `{_fmt_num(lr['bh_excess_sharpe'])}` (JKM `p={_fmt_num(lr['vs_bh_jkm']['p_value'], 4)}`, ΔCER γ=5 `{_fmt_num(lbh['gamma_5']['delta_cer_pp'])} pp`)"
            )

        lines.extend(
            [
                "",
                "| Rank | Start | Trough | End | Status | Truncated | Equity Depth | Centre Local DD | Centre Global DD |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for rank, ep in enumerate(res["center_episode_drawdowns"], start=1):
            lines.append(
                f"| {rank} | `{ep['start_date']}` | `{ep['trough_date']}` | `{ep['end_date']}` | "
                f"{ep['status']} | {ep['truncated']} | {_fmt_pct(ep['depth'])} | "
                f"{_fmt_pct(ep['window_local_dd'])} | {_fmt_pct(ep['global_dd'])} |"
            )

        # V3-D4 Exposure, Cap Binding, Tail Risk & Vol Stability (Finding 4)
        lines.extend(
            [
                "",
                "### Diagnostic V3-D4 (Informational): Exposure, Cap Binding, Tail Risk & Vol Stability",
                "",
                "| Portfolio | Avg W | P10 / P50 / P90 W | % Cap=1 | Ann Vol | Real/Tgt Vol | Vol-of-Vol | 21d CVaR 1% | 21d CVaR 5% | 21d Exc 95% | 21d Exc 99% |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
                f"| Centre (`8%/40`) | {_fmt_pct(cm['avg_eq_exposure'])} | {_fmt_pct(cm['p10_eq_weight'])} / {_fmt_pct(cm['p50_eq_weight'])} / {_fmt_pct(cm['p90_eq_weight'])} | {_fmt_pct(cm['pct_days_capped_at_one'])} | {_fmt_pct(cm['annualized_vol'])} | {_fmt_num(cm.get('realized_to_target_vol_ratio'))} | {_fmt_pct(cm['vol_of_vol'])} | {_fmt_pct(cm['cvar_1pct_21d'])} | {_fmt_pct(cm['cvar_5pct_21d'])} | {_fmt_pct(cm['exceed_95pct_21d'])} | {_fmt_pct(cm['exceed_99pct_21d'])} |",
                f"| Matched Benchmark | {_fmt_pct(bm['avg_eq_exposure'])} | {_fmt_pct(bm['p10_eq_weight'])} / {_fmt_pct(bm['p50_eq_weight'])} / {_fmt_pct(bm['p90_eq_weight'])} | {_fmt_pct(bm['pct_days_capped_at_one'])} | {_fmt_pct(bm['annualized_vol'])} | N/A | {_fmt_pct(bm['vol_of_vol'])} | {_fmt_pct(bm['cvar_1pct_21d'])} | {_fmt_pct(bm['cvar_5pct_21d'])} | {_fmt_pct(bm['exceed_95pct_21d'])} | {_fmt_pct(bm['exceed_99pct_21d'])} |",
                f"| 100% {etf} B&H | {_fmt_pct(bh['avg_eq_exposure'])} | {_fmt_pct(bh['p10_eq_weight'])} / {_fmt_pct(bh['p50_eq_weight'])} / {_fmt_pct(bh['p90_eq_weight'])} | {_fmt_pct(bh['pct_days_capped_at_one'])} | {_fmt_pct(bh['annualized_vol'])} | N/A | {_fmt_pct(bh['vol_of_vol'])} | {_fmt_pct(bh['cvar_1pct_21d'])} | {_fmt_pct(bh['cvar_5pct_21d'])} | {_fmt_pct(bh['exceed_95pct_21d'])} | {_fmt_pct(bh['exceed_99pct_21d'])} |",
            ]
        )

        # V3-D5 Ablations
        mon = d5["monthly_rebalance_ablation"]
        s10 = d5["crash_spread_10bps"]
        lines.extend(
            [
                "",
                "### Diagnostic V3-D5 (Informational): Ablations & Cost Realism",
                f"- **Monthly Rebalance Ablation (0 buffer, 3 bps):** CAGR `{_fmt_pct(mon['cagr'])}`, Max DD `{_fmt_pct(mon['max_dd'])}`, Ex SR `{_fmt_num(mon['excess_sharpe_ratio'])}`, Turnover `{_fmt_pct(mon['annualized_turnover'])}`, % Cap=1 `{_fmt_pct(mon['pct_days_capped_at_one'])}`, Gap `{_fmt_num(mon['cagr_gap_pp'])} pp`",
                f"- **10 bps/side Crash-Spread Stress:** CAGR `{_fmt_pct(s10['cagr'])}`, Max DD `{_fmt_pct(s10['max_dd'])}`, Ex SR `{_fmt_num(s10['excess_sharpe_ratio'])}`, Gap `{_fmt_num(s10['cagr_gap_pp'])} pp`",
            ]
        )
        if d5["raw_shy_bound"] is not None:
            rb = d5["raw_shy_bound"]
            lines.append(
                f"- **Raw-SHY Cash Bound:** Adj `{_fmt_pct(rb['adj_cagr'])}` vs Raw `{_fmt_pct(rb['raw_shy_cagr'])}` (diff `{_fmt_num(rb['adj_minus_raw_pp'], 4)} pp`, Raw Max DD `{_fmt_pct(rb['raw_shy_max_dd'])}`)"
            )
        if d5["spy_v2_demeaned_std_bridge"] is not None:
            br = d5["spy_v2_demeaned_std_bridge"]
            lines.append(
                f"- **SPY v2 Demeaned-std Bridge (`8%/40`):** Demeaned-std CAGR `{_fmt_pct(br['demeaned_std_cagr'])}`, Max DD `{_fmt_pct(br['demeaned_std_max_dd'])}`, Raw SR `{_fmt_num(br['demeaned_std_raw_sharpe'])}`; RMS minus std CAGR = `{_fmt_num(br['rms_minus_std_cagr_pp'], 4)} pp`"
            )

    lines.append("")
    return "\n".join(lines)


def _strip_internal_fields(etf_payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in etf_payload.items() if not k.startswith("_")}


def run_v3_grid(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    results_dir: Path | str | None = DEFAULT_RESULTS_DIR,
    ledger_path: Path | str | None = DEFAULT_LEDGER_PATH,
    start_date: str = "2002-08",
    initial_equity: float = 1.0,
    verify_hashes: bool = True,
    in_memory_data: dict[str, Any] | None = None,
    subperiod_slices: tuple[tuple[str, str], ...] = DEFAULT_SUBPERIOD_SLICES,
    crisis_windows: dict[str, tuple[str, str]] = DEFAULT_CRISIS_WINDOWS,
    allow_repeat: bool = False,
) -> dict[str, Any]:
    """Run full Genesis v3 multi-ETF grid (in-memory synthetic or frozen disk manifest)."""
    etf_outputs: dict[str, dict[str, Any]] = {}
    etf_scores: dict[str, dict[str, Any]] = {}
    pooled_excess: list[pd.Series] = []
    pooled_active: list[pd.Series] = []
    spy_center_excess: pd.Series | None = None
    spy_center_active: pd.Series | None = None
    manifest_sha: str | None = None

    base_dir = Path(data_dir)
    verified_manifest: dict[str, Any] | None = None
    if in_memory_data is None:
        if verify_hashes:
            verified_manifest = verify_manifest_hashes(base_dir)
        manifest_path = base_dir / "MANIFEST.json"
        if manifest_path.exists():
            manifest_sha = compute_sha256(manifest_path)

        # Enforce repeat-run guard BEFORE running the grid or overwriting any frozen files.
        if results_dir is not None and ledger_path is not None and not allow_repeat:
            lpath_check = Path(ledger_path)
            if lpath_check.exists():
                with open(lpath_check, "r", encoding="utf-8") as fh:
                    existing_ledger = json.load(fh)
                if any(
                    e.get("generation") == "v3" and e.get("manifest_sha256") == manifest_sha
                    for e in existing_ledger.get("entries", [])
                ):
                    raise ValueError(
                        f"TRIAL_LEDGER.json already contains a v3 entry for manifest_sha256={manifest_sha}. "
                        "Refusing duplicate Gate 2 run before touching results_dir "
                        "(pass allow_repeat=True / --allow-repeat to override)."
                    )

        shy_raw_path = base_dir / "shy_daily_raw.csv"
        if shy_raw_path.exists():
            shy_raw = pd.read_csv(shy_raw_path)
            if verified_manifest is not None:
                if "shy_daily_raw.csv" not in verified_manifest["files"]:
                    raise ValueError("File 'shy_daily_raw.csv' is missing from MANIFEST.json")
                expected_raw_rows = verified_manifest["files"]["shy_daily_raw.csv"]["row_count"]
                if len(shy_raw) != expected_raw_rows:
                    raise ValueError(
                        f"shy_daily_raw.csv row count {len(shy_raw)} != manifest {expected_raw_rows}"
                    )
        else:
            shy_raw = None
    else:
        shy_raw = in_memory_data.get("SHY_RAW")

    for etf in REQUIRED_ETFS:
        if in_memory_data is not None:
            aligned = load_aligned_pair(
                ticker=etf,
                start_month=start_date,
                min_warmup_returns=60,
                max_fill_delay=2,
                verify_hashes=False,
                eq_adj_df=in_memory_data[etf],
                shy_adj_df=in_memory_data["SHY"],
            )
        else:
            aligned = load_aligned_pair(
                ticker=etf,
                data_dir=base_dir,
                start_month=start_date,
                min_warmup_returns=60,
                max_fill_delay=2,
                verify_hashes=False,
                verified_manifest=verified_manifest,
            )
        res = _run_single_etf(
            ticker=etf,
            eq_adj=aligned["eq_adj"],
            shy_adj=aligned["shy_adj"],
            shy_raw=shy_raw,
            start_date=start_date,
            initial_equity=initial_equity,
            subperiod_slices=subperiod_slices,
            crisis_windows=crisis_windows,
        )
        pooled_excess.extend(res["_excess_ret_series"])
        pooled_active.extend(res["_active_ret_series"])
        if etf == "SPY":
            spy_center_excess = res["_center_excess"]
            spy_center_active = res["_center_active"]
        etf_outputs[etf] = _strip_internal_fields(res)
        etf_scores[etf] = res["score"]

    assert spy_center_excess is not None and spy_center_active is not None
    pooled_27_d1 = {
        "excess_over_shy": compute_diagnostic_d1_series_suite(spy_center_excess, pooled_excess),
        "active_over_bench": compute_diagnostic_d1_series_suite(spy_center_active, pooled_active),
    }

    global_verdict = score_v3_all_etfs(etf_scores)
    payload: dict[str, Any] = {
        "schema_version": "3.0",
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "start_date": start_date,
        "manifest_sha256": manifest_sha,
        "global_verdict": global_verdict,
        "pooled_27_variant_d1": pooled_27_d1,
        "etfs": etf_outputs,
    }
    report_md = render_markdown_report(payload)
    payload["report_markdown"] = report_md

    if results_dir is not None:
        out_dir = Path(results_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        metrics_to_write = {k: v for k, v in payload.items() if k != "report_markdown"}
        json_path = out_dir / "v3_grid_metrics.json"
        md_path = out_dir / "v3_baseline_report.md"
        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(metrics_to_write, fh, indent=2, allow_nan=False)
            fh.write("\n")
        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(report_md)

        if ledger_path is not None and in_memory_data is None:
            lpath = Path(ledger_path)
            if lpath.exists():
                with open(lpath, "r", encoding="utf-8") as fh:
                    ledger_doc = json.load(fh)
            else:
                ledger_doc = {"schema_version": "1.0", "entries": []}

            n_raw_shy = 3 if shy_raw is not None else 0
            ledger_doc["entries"].append(
                {
                    "generation": "v3",
                    "strategy": "pure_zero_mean_rms_vol_targeting_no_kill_switch",
                    "date": payload["run_timestamp_utc"],
                    "markets": list(REQUIRED_ETFS),
                    "sample_window": f"{etf_outputs['SPY']['first_trading_date']}..{etf_outputs['SPY']['last_trading_date']}",
                    "trial_count_added_to_M": 27,
                    "breakdown": {"spy_grid": 9, "efa_grid": 9, "iwm_grid": 9},
                    "informational_stress_and_ablation_runs": {
                        "centre_stress_late_fill_and_6bps": 6,
                        "monthly_rebalance_ablation": 3,
                        "crash_spread_10bps": 3,
                        "raw_shy_bound": n_raw_shy,
                        "spy_v2_demeaned_std_bridge": 1,
                    },
                    "verdict": f"{global_verdict['outcome']} / {global_verdict['verdict']}",
                    "per_etf_outcomes": global_verdict["per_etf_outcomes"],
                    "manifest_sha256": manifest_sha,
                    "metrics_json_sha256": compute_sha256(json_path),
                    "report_md_sha256": compute_sha256(md_path),
                }
            )
            with open(lpath, "w", encoding="utf-8") as fh:
                json.dump(ledger_doc, fh, indent=2, allow_nan=False)
                fh.write("\n")

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute single frozen Genesis v3 Gate 2 grid run")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--ledger-path", type=Path, default=DEFAULT_LEDGER_PATH)
    parser.add_argument("--start-date", type=str, default="2002-08")
    parser.add_argument("--allow-repeat", action="store_true")
    args = parser.parse_args()
    res = run_v3_grid(
        data_dir=args.data_dir,
        results_dir=args.results_dir,
        ledger_path=args.ledger_path,
        start_date=args.start_date,
        verify_hashes=True,
        allow_repeat=args.allow_repeat,
    )
    print(f"Genesis v3 Gate 2 Verdict: {res['global_verdict']['outcome']} ({res['global_verdict']['verdict']})")


if __name__ == "__main__":
    main()
