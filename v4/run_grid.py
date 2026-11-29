"""Genesis v4 single-shot frozen Gate 2 grid runner & report generator (SPEC_v4.0.md).

Executes ONCE on frozen v4/data/MANIFEST.json after Gate 1A & Gate 1B pass:
- Runs 3x3 grid (L in {126, 189, 252} x N in {20, 40, 60}) on PRIMARY (TLT/GLD/DBC | BIL)
  and sealed OOS (LQD/VNQ/EEM | BIL) over 2008-06-02..2026-11-05 (T = 4,638).
- Solves binding matched-DD unmasked InvVol + BIL benchmarks per variant, runs centre stresses
  (fill_delay=2, 10 bps) against DEC-4 fixed base alpha*, checks top-3 episodes & 1e-9 tripwire.
- Recomputes self-contained zero-import v3 SPY (8%/40) reference leg with <= 1e-6 parity assert
  to score binding Criterion 3 (corr <= 0.30) and compute V4-D7 (50% v3 + 50% v4) analytics.
- Runs V4-D1..V4-D7 informational diagnostics (reusing frozen centre signal weights for raw-cash
  bound per Finding #1), writes strict RFC-8259 JSON, renders v4/results/v4_baseline_report.md,
  and appends +18 trials (cumulative M=113) to append-only v4/TRIAL_LEDGER.json (Finding #5).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import pandas as pd

from v4.benchmark import (
    build_static_equal_weight_frame,
    run_scaled_benchmark,
    solve_benchmark,
)
from v4.data_loader import (
    CASH_TICKER,
    DEFAULT_DATA_DIR,
    OOS_RISKY_TICKERS,
    PRIMARY_RISKY_TICKERS,
    compute_sha256,
    load_aligned_basket,
    load_ticker_csv,
    verify_manifest_hashes,
)
from v4.diagnostics import (
    DEFAULT_CRISIS_WINDOWS,
    DEFAULT_SUBPERIOD_SLICES,
    compute_combined_portfolio_analytics,
    compute_diagnostic_d1_series_suite,
    compute_diagnostic_d2_direct_tests,
    compute_four_offset_diagnostic,
    compute_huang_expanding_mean_ablation,
    compute_leave_one_crisis_out,
    compute_subperiod_table,
)
from v4.episodes import (
    check_episode_tie_tripwire,
    compute_episode_drawdowns,
    find_series_episodes,
)
from v4.metrics import (
    cagr_gap_pp,
    compute_active_returns,
    compute_cagr,
    compute_excess_returns_over_cash,
    compute_ledger_summary,
    compute_max_drawdown,
    compute_sharpe_from_returns,
)
from v4.portfolio_engine import run_multi_asset_engine
from v4.scorer import (
    CENTRE_LOOKBACK,
    CENTRE_VOL_WINDOW,
    LOOKBACK_GRID,
    MAX_DD_LIMITS,
    VOL_WINDOW_GRID,
    score_basket_gate2,
    score_global_gate2,
)
from v4.trend_signal import compute_multi_asset_trend_weights
from v4.v3_reference import V3_FROZEN_SPY_CAGR, V3_FROZEN_SPY_MAX_DD, run_v3_spy_reference

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_V3_TRIAL_LEDGER = REPO_ROOT / "v3" / "TRIAL_LEDGER.json"
DEFAULT_V4_TRIAL_LEDGER = Path(__file__).resolve().parent / "TRIAL_LEDGER.json"

BASE_COST_RATE: float = 0.0005
STRESS_2X_COST_RATE: float = 0.0010
CRASH_COST_RATE: float = 0.0020
MAIN_START_DATE: str = "2008-06-02"
PRE_LEHMAN_START_DATE: str = "2007-03-01"
V3_REF_START_DATE: str = "2002-08-01"


def _build_full_history_eqw_series(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    cost_rate: float = BASE_COST_RATE,
) -> pd.Series:
    """Build 100% static 1/K risky monthly series starting at bar 1 for DEC-2 pre-sample peak episodes."""
    dates = list(price_frames[risky_tickers[0]].index.astype(str))
    eqw_w = build_static_equal_weight_frame(dates, risky_tickers)
    led = run_scaled_benchmark(
        price_frames=price_frames,
        unmasked_risky_weights=eqw_w,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=dates[1],
        alpha=1.0,
        cost_rate=cost_rate,
    )
    return led["close_equity"]


def _run_basket_grid(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    start_date: str,
) -> dict[str, Any]:
    """Run all 9 (L, N) base grid variants and solve binding matched-DD InvVol+cash benchmarks."""
    cash_df = price_frames[cash_ticker]
    variants_out: list[dict[str, Any]] = []
    excess_ret_series: list[pd.Series] = []
    active_ret_series: list[pd.Series] = []
    centre_artifacts: dict[str, Any] = {}

    for lb in LOOKBACK_GRID:
        for n_win in VOL_WINDOW_GRID:
            sig = compute_multi_asset_trend_weights(
                price_frames=price_frames,
                risky_tickers=risky_tickers,
                cash_ticker=cash_ticker,
                lookback=lb,
                vol_window=n_win,
            )
            led = run_multi_asset_engine(
                price_frames=price_frames,
                target_weights=sig["target_weights"],
                risky_tickers=risky_tickers,
                cash_ticker=cash_ticker,
                start_date=start_date,
                cost_rate=BASE_COST_RATE,
                fill_delay=1,
                rebalance_offset=0,
            )
            strat_cagr = compute_cagr(led)
            strat_dd = compute_max_drawdown(led)

            bench = solve_benchmark(
                price_frames=price_frames,
                unmasked_risky_weights=sig["unmasked_weights"],
                risky_tickers=risky_tickers,
                cash_ticker=cash_ticker,
                start_date=start_date,
                target_max_dd=strat_dd,
                cost_rate=BASE_COST_RATE,
            )
            gap_pp = cagr_gap_pp(bench["benchmark_cagr"], strat_cagr)
            ex_r = compute_excess_returns_over_cash(led, cash_df)
            act_r = compute_active_returns(led, bench["ledger"])
            excess_ret_series.append(ex_r)
            active_ret_series.append(act_r)

            variants_out.append(
                {
                    "lookback": lb,
                    "vol_window": n_win,
                    "is_centre": bool(lb == CENTRE_LOOKBACK and n_win == CENTRE_VOL_WINDOW),
                    "cagr": strat_cagr,
                    "max_dd": strat_dd,
                    "excess_sharpe": compute_sharpe_from_returns(ex_r),
                    "active_ir": compute_sharpe_from_returns(act_r),
                    "benchmark_alpha": bench["alpha"],
                    "benchmark_cagr": bench["benchmark_cagr"],
                    "benchmark_max_dd": bench["matched_max_dd"],
                    "bracket_status": bench["bracket_status"],
                    "cagr_gap_pp": gap_pp,
                }
            )
            if lb == CENTRE_LOOKBACK and n_win == CENTRE_VOL_WINDOW:
                centre_artifacts = {
                    "ledger": led,
                    "bench_ledger": bench["ledger"],
                    "bench_solve": bench,
                    "sig": sig,
                    "ex_ret": ex_r,
                    "act_ret": act_r,
                }

    return {
        "variants": variants_out,
        "excess_series": excess_ret_series,
        "active_series": active_ret_series,
        "centre": centre_artifacts,
    }


def _run_basket_stresses_and_benchmarks(
    price_frames: dict[str, pd.DataFrame],
    all_dates: list[str],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    start_date: str,
    centre: dict[str, Any],
) -> dict[str, Any]:
    """Run DEC-4 fixed-benchmark centre stresses and informational benchmark comparisons."""
    cash_df = price_frames[cash_ticker]
    centre_sig = centre["sig"]
    centre_ledger = centre["ledger"]
    fixed_bench_cagr = float(centre["bench_solve"]["benchmark_cagr"])

    lf_led = run_multi_asset_engine(
        price_frames=price_frames,
        target_weights=centre_sig["target_weights"],
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=BASE_COST_RATE,
        fill_delay=2,
        rebalance_offset=0,
    )
    dc_led = run_multi_asset_engine(
        price_frames=price_frames,
        target_weights=centre_sig["target_weights"],
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=STRESS_2X_COST_RATE,
        fill_delay=1,
        rebalance_offset=0,
    )
    crash_led = run_multi_asset_engine(
        price_frames=price_frames,
        target_weights=centre_sig["target_weights"],
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=CRASH_COST_RATE,
        fill_delay=1,
        rebalance_offset=0,
    )

    centre_stresses = {
        "late_fill": {
            "fill_delay": 2,
            "cost_rate": BASE_COST_RATE,
            "cagr": compute_cagr(lf_led),
            "max_dd": compute_max_drawdown(lf_led),
            "cagr_gap_pp": cagr_gap_pp(fixed_bench_cagr, compute_cagr(lf_led)),
        },
        "doubled_cost": {
            "fill_delay": 1,
            "cost_rate": STRESS_2X_COST_RATE,
            "cagr": compute_cagr(dc_led),
            "max_dd": compute_max_drawdown(dc_led),
            "cagr_gap_pp": cagr_gap_pp(fixed_bench_cagr, compute_cagr(dc_led)),
        },
        "crash_spread_20bps_info": {
            "fill_delay": 1,
            "cost_rate": CRASH_COST_RATE,
            "cagr": compute_cagr(crash_led),
            "max_dd": compute_max_drawdown(crash_led),
            "cagr_gap_pp": cagr_gap_pp(fixed_bench_cagr, compute_cagr(crash_led)),
        },
    }

    eqw_weights = build_static_equal_weight_frame(all_dates, risky_tickers)
    bh_invvol_led = run_scaled_benchmark(
        price_frames, centre_sig["unmasked_weights"], risky_tickers, cash_ticker, start_date, 1.0, BASE_COST_RATE
    )
    bh_eqw_led = run_scaled_benchmark(
        price_frames, eqw_weights, risky_tickers, cash_ticker, start_date, 1.0, BASE_COST_RATE
    )
    matched_eqw_solve = solve_benchmark(
        price_frames=price_frames,
        unmasked_risky_weights=eqw_weights,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        target_max_dd=compute_max_drawdown(centre_ledger),
        cost_rate=BASE_COST_RATE,
    )

    centre_cagr = compute_cagr(centre_ledger)
    info_benchmarks = {
        "matched_static_1_over_3": {
            "alpha": matched_eqw_solve["alpha"],
            "bracket_status": matched_eqw_solve["bracket_status"],
            "cagr": matched_eqw_solve["benchmark_cagr"],
            "max_dd": matched_eqw_solve["matched_max_dd"],
            "cagr_gap_pp": cagr_gap_pp(matched_eqw_solve["benchmark_cagr"], centre_cagr),
        },
        "unmasked_100pct_invvol": {
            "cagr": compute_cagr(bh_invvol_led),
            "max_dd": compute_max_drawdown(bh_invvol_led),
            "excess_sharpe": compute_sharpe_from_returns(
                compute_excess_returns_over_cash(bh_invvol_led, cash_df)
            ),
        },
        "static_100pct_1_over_3": {
            "cagr": compute_cagr(bh_eqw_led),
            "max_dd": compute_max_drawdown(bh_eqw_led),
            "excess_sharpe": compute_sharpe_from_returns(
                compute_excess_returns_over_cash(bh_eqw_led, cash_df)
            ),
        },
    }
    return {
        "centre_stresses": centre_stresses,
        "info_benchmarks": info_benchmarks,
        "matched_eqw_ledger": matched_eqw_solve["ledger"],
        "bh_eqw_ledger": bh_eqw_led,
    }


def _run_basket_diagnostics(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    data_dir: Path,
    manifest: dict[str, Any],
    start_date: str,
    grid_res: dict[str, Any],
    bench_res: dict[str, Any],
    subperiod_slices: tuple[tuple[str, str], ...],
    crisis_windows: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    """Run strictly informational V4-D1..V4-D6 diagnostics for one basket."""
    cash_df = price_frames[cash_ticker]
    centre = grid_res["centre"]
    centre_ledger = centre["ledger"]
    centre_bench_ledger = centre["bench_ledger"]
    centre_sig = centre["sig"]

    d1_dsr = compute_diagnostic_d1_series_suite(centre["ex_ret"], grid_res["excess_series"])
    d1_dir = compute_diagnostic_d1_series_suite(centre["act_ret"], grid_res["active_series"])
    d2 = compute_diagnostic_d2_direct_tests(
        strategy_ledger=centre_ledger,
        invvol_bench_ledger=centre_bench_ledger,
        static_eqw_bench_ledger=bench_res["matched_eqw_ledger"],
        bh_eqw_ledger=bench_res["bh_eqw_ledger"],
        cash_df=cash_df,
    )
    d3_subperiods = compute_subperiod_table(
        centre_ledger, centre_bench_ledger, cash_df, slices=subperiod_slices
    )
    d3_loco = compute_leave_one_crisis_out(
        centre_ledger, centre_bench_ledger, cash_df, crisis_windows=crisis_windows
    )
    d5_four_offset = compute_four_offset_diagnostic(
        price_frames=price_frames,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        lookback=CENTRE_LOOKBACK,
        vol_window=CENTRE_VOL_WINDOW,
        cost_rate=BASE_COST_RATE,
    )

    # Finding #1: Zero-dividend cash-leg bound reuses exact centre_sig["target_weights"]
    # (never recomputes the trend filter on raw dividend-stripped cash prices).
    raw_cash_basket = load_aligned_basket(
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        data_dir=data_dir,
        start_date=start_date,
        min_warmup_bars=max(LOOKBACK_GRID),
        max_fill_delay=2,
        series_type="raw",
        verify_hashes=False,
        verified_manifest=manifest,
    )
    raw_cash_led = run_multi_asset_engine(
        price_frames=raw_cash_basket["price_frames"],
        target_weights=centre_sig["target_weights"],
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    adj_cagr = compute_cagr(centre_ledger)
    raw_cash_cagr = compute_cagr(raw_cash_led)
    raw_cash_bound = {
        "adj_cash_cagr": adj_cagr,
        "raw_cash_cagr": raw_cash_cagr,
        "cash_dividend_drag_pp": float((adj_cagr - raw_cash_cagr) * 100.0),
        "raw_cash_max_dd": compute_max_drawdown(raw_cash_led),
    }

    d6_huang = compute_huang_expanding_mean_ablation(
        price_frames=price_frames,
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        start_date=start_date,
        min_periods=CENTRE_LOOKBACK,
        vol_window=CENTRE_VOL_WINDOW,
        cost_rate=BASE_COST_RATE,
    )

    return {
        "v4_d1_dsr_excess_over_cash": d1_dsr,
        "v4_d1_dir_active_over_bench": d1_dir,
        "v4_d2_direct_tests": d2,
        "v4_d3_subperiods": d3_subperiods,
        "v4_d3_leave_one_crisis_out": d3_loco,
        "v4_d5_four_offset_timing": d5_four_offset,
        "v4_d5_raw_cash_bound": raw_cash_bound,
        "v4_d6_huang_expanding_mean": d6_huang["summary"],
    }


def _evaluate_basket(
    basket_name: str,
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    data_dir: Path,
    manifest: dict[str, Any],
    start_date: str,
    subperiod_slices: tuple[tuple[str, str], ...],
    crisis_windows: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    """Coordinate grid, stresses, benchmarks, episodes, Gate 2 scoring, and diagnostics for one basket."""
    basket = load_aligned_basket(
        risky_tickers=risky_tickers,
        cash_ticker=cash_ticker,
        data_dir=data_dir,
        start_date=start_date,
        min_warmup_bars=max(LOOKBACK_GRID),
        max_fill_delay=2,
        verify_hashes=False,
        verified_manifest=manifest,
    )
    price_frames = basket["price_frames"]
    cash_df = price_frames[cash_ticker]

    grid_res = _run_basket_grid(price_frames, risky_tickers, cash_ticker, start_date)
    centre = grid_res["centre"]
    centre_ledger = centre["ledger"]
    centre_bench_solve = centre["bench_solve"]

    bench_res = _run_basket_stresses_and_benchmarks(
        price_frames, basket["all_dates"], risky_tickers, cash_ticker, start_date, centre
    )

    full_eqw_series = _build_full_history_eqw_series(price_frames, risky_tickers, cash_ticker, BASE_COST_RATE)
    basket_episodes = find_series_episodes(full_eqw_series, start_date=start_date, top_k=3)
    tripwire = check_episode_tie_tripwire(full_eqw_series, start_date=start_date, top_k=3)
    centre_ep_dds = compute_episode_drawdowns(centre_ledger, basket_episodes, initial_peak=1.0)
    strategy_own_episodes = find_series_episodes(
        centre_ledger["close_equity"], start_date=start_date, top_k=3, initial_peak=1.0
    )

    score = score_basket_gate2(
        basket_name=basket_name,
        variants=grid_res["variants"],
        centre_stresses=bench_res["centre_stresses"],
        tripwire=tripwire,
        max_dd_limit=MAX_DD_LIMITS[basket_name],
    )
    diagnostics = _run_basket_diagnostics(
        price_frames,
        risky_tickers,
        cash_ticker,
        data_dir,
        manifest,
        start_date,
        grid_res,
        bench_res,
        subperiod_slices,
        crisis_windows,
    )
    centre_summary = compute_ledger_summary(centre_ledger, cash_df, risky_tickers, cash_ticker)

    return {
        "basket_name": basket_name,
        "risky_tickers": list(risky_tickers),
        "cash_ticker": cash_ticker,
        "trading_days": int(len(centre_ledger)),
        "first_trading_date": str(centre_ledger.index[0]),
        "last_trading_date": str(centre_ledger.index[-1]),
        "score": score,
        "centre_metrics": centre_summary,
        "centre_stresses": bench_res["centre_stresses"],
        "binding_matched_benchmark": {
            "type": "scaled_unmasked_inverse_vol_plus_cash",
            "alpha": centre_bench_solve["alpha"],
            "bracket_status": centre_bench_solve["bracket_status"],
            "cagr": centre_bench_solve["benchmark_cagr"],
            "max_dd": centre_bench_solve["matched_max_dd"],
            "dd_0": centre_bench_solve["dd_0"],
            "dd_1": centre_bench_solve["dd_1"],
            "excess_sharpe": compute_sharpe_from_returns(
                compute_excess_returns_over_cash(centre["bench_ledger"], cash_df)
            ),
        },
        "informational_benchmarks": bench_res["info_benchmarks"],
        "episodes": basket_episodes,
        "centre_episode_drawdowns": centre_ep_dds,
        "strategy_own_top3_episodes": strategy_own_episodes,
        "tripwire": tripwire,
        "variants": grid_res["variants"],
        "diagnostics": diagnostics,
        "_centre_ledger": centre_ledger,
        "_cash_df": cash_df,
        "_excess_series": grid_res["excess_series"],
        "_active_series": grid_res["active_series"],
        "_centre_ex_ret": centre["ex_ret"],
        "_centre_act_ret": centre["act_ret"],
    }


def _render_markdown_report(payload: dict[str, Any]) -> str:
    gs = payload["global_score"]
    p = payload["baskets"]["PRIMARY"]
    d7 = payload["v4_d7_v3_diversification"]

    lines: list[str] = [
        "# Genesis v4.0 Gate 2 Frozen Baseline Report",
        "",
        "> Educational analysis and research code only — not financial advice. A backtest is evidence, not proof.",
        "",
        f"- **Run Timestamp (UTC):** `{payload['run_timestamp_utc']}`",
        f"- **Data Manifest SHA-256:** `{payload['manifest_sha256']}`",
        f"- **Main Window:** `{p['first_trading_date']}..{p['last_trading_date']}` (`T = {p['trading_days']}` trading days)",
        f"- **v3 Reference Parity (`SPY 8%/40`):** `CAGR = {payload['v3_reference']['cagr']*100:.2f}%`, "
        f"`Max DD = {payload['v3_reference']['max_dd']*100:.2f}%`, `parity_verified = {payload['v3_reference']['parity_verified']}`",
        f"- **Global Gate 2 Verdict (`V4-C7`):** **`{gs['global_verdict']} — {gs['recommendation']}`**",
        "",
    ]

    if gs["failures"]:
        lines.append("### Binding Failures")
        for f in gs["failures"]:
            lines.append(f"- {f}")
        lines.append("")

    lines.extend([
        "## 1. Binding Gate 2 Summary (`SPEC_v4.0.md` Section 4)",
        "",
        "| Basket | Limit | Centre DD | <=20% Info | Centre CAGR | Bench CAGR (α*) | Gap (pp) | Plateau | Late-Fill DD / Gap | 2× Cost (10 bps) DD / Gap | Tripwire | Verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for name in ("PRIMARY", "OOS"):
        b = payload["baskets"][name]
        sc = b["score"]
        cm = b["centre_metrics"]
        bm = b["binding_matched_benchmark"]
        lf = b["centre_stresses"]["late_fill"]
        dc = b["centre_stresses"]["doubled_cost"]
        alpha_str = f"{bm['alpha']:.3f}" if bm["alpha"] is not None else "N/A"
        lines.append(
            f"| **{name}** ({'/'.join(b['risky_tickers'])}) | `<={sc['max_dd_limit']*100:.0f}%` | "
            f"`{cm['max_dd']*100:.2f}%` | `{sc['centre_cleared_20pct_dd']}` | "
            f"`{cm['cagr']*100:.2f}%` | `{bm['cagr']*100:.2f}%` (`α={alpha_str}`) | "
            f"`{sc['centre_cagr_gap_pp']:+.2f}` | `{sc['c2b_plateau_count']}/9` | "
            f"`{lf['max_dd']*100:.2f}%` / `{lf['cagr_gap_pp']:+.2f}` | "
            f"`{dc['max_dd']*100:.2f}%` / `{dc['cagr_gap_pp']:+.2f}` | "
            f"`{b['tripwire']['status']}` | **{'PASS' if sc['basket_passed'] else 'FAIL'}** |"
        )
    corr_spy_str = f"{d7['corr_v4_vs_spy_full']:.4f}" if d7["corr_v4_vs_spy_full"] is not None else "N/A"
    lines.extend([
        "",
        f"- **Criterion 3 (Diversification vs. `v3 SPY 8%/40`):** `corr = {gs['corr_primary_v3']:.4f}` "
        f"(limit `<= {gs['corr_limit']:.2f}`) → **{'PASS' if gs['c3_diversification_passed'] else 'FAIL'}**",
        "",
        "## 2. Portfolio Diversification & Combined `50% v3 + 50% v4` (`V4-D7`)",
        "",
        f"- Full-sample correlation (`{d7['window']}`): `v4 Primary vs v3 SPY` = **`{d7['corr_v4_vs_v3_full']:.4f}`**, "
        f"`v4 Primary vs 100% SPY` = **`{corr_spy_str}`**",
        "",
        "| Sleeve (Over v4 Window) | CAGR | Max DD | Ann. Vol | Excess SR (over BIL) | Calmar |",
        "|---|---|---|---|---|---|",
    ])
    for label, key in (
        ("Standalone `v3 SPY (8%/40)`", "v3_standalone_over_v4_window"),
        ("Standalone `v4 Primary (189d/40d)`", "v4_standalone"),
        ("Combined `50% v3 + 50% v4` (Monthly)", "combined_50_50"),
    ):
        m = d7[key]
        lines.append(
            f"| {label} | `{m['cagr']*100:.2f}%` | `{m['max_dd']*100:.2f}%` | "
            f"`{m['annualized_vol']*100:.2f}%` | `{m['excess_sharpe_over_bil']:.3f}` | `{m['calmar_ratio']:.3f}` |"
        )

    lines.append("")
    for name in ("PRIMARY", "OOS"):
        b = payload["baskets"][name]
        diag = b["diagnostics"]
        d1s = diag["v4_d1_dsr_excess_over_cash"]
        d1a = diag["v4_d1_dir_active_over_bench"]
        fl_dsr = d1s["tiers"]["sampling_floor_1_over_Tm1"]["by_trials"]
        fl_dir = d1a["tiers"]["sampling_floor_1_over_Tm1"]["by_trials"]
        jkm_inv = diag["v4_d2_direct_tests"]["vs_binding_matched_invvol"]["jkm_delta_sr"]
        huang = diag["v4_d6_huang_expanding_mean"]
        fo = diag["v4_d5_four_offset_timing"]
        rc = diag["v4_d5_raw_cash_bound"]
        lines.extend([
            f"## 3.{1 if name == 'PRIMARY' else 2} {name} Diagnostics (`{'/'.join(b['risky_tickers'])} + {b['cash_ticker']}`)",
            "",
            f"- **Excess Sharpe (over `BIL`):** `{b['centre_metrics']['excess_sharpe_ratio']:.3f}` | "
            f"**JKM ΔSR vs Matched InvVol:** `{jkm_inv['delta_sr_ann']:+.4f}` (`p = {jkm_inv['p_value']:.4f}`)",
            f"- **DSR at `1/(T-1)` floor:** `M=9`: `{fl_dsr['M_9']['dsr']:.3f}`, `M=18`: `{fl_dsr['M_18']['dsr']:.3f}`, "
            f"`M=113`: `{fl_dsr['M_113']['dsr']:.3f}` (implied `N_hat = {d1s['implied_trials']['n_hat']:.2f}`)",
            f"- **DIR at `1/(T-1)` floor:** `M=9`: `{fl_dir['M_9']['dsr']:.3f}`, `M=18`: `{fl_dir['M_18']['dsr']:.3f}`, "
            f"`M=113`: `{fl_dir['M_113']['dsr']:.3f}`",
            f"- **Huang et al. (2020) Expanding-Mean Ablation (`V4-D6`):** CAGR `{huang['cagr']*100:.2f}%`, "
            f"Max DD `{huang['max_dd']*100:.2f}%`, Excess SR `{huang['excess_sharpe_ratio']:.3f}`",
            f"- **4-Offset Timing-Luck Spread (`V4-D5`):** CAGR spread `{fo['cagr_spread_pp']:.2f} pp`, "
            f"Max DD spread `{fo['max_dd_spread_pp']:.2f} pp`",
            f"- **Raw-`BIL` Zero-Dividend Cash Bound (`V4-D5`):** Adj CAGR `{rc['adj_cash_cagr']*100:.2f}%`, "
            f"Raw-`BIL` CAGR `{rc['raw_cash_cagr']*100:.2f}%` (dividend contribution `{rc['cash_dividend_drag_pp']:+.2f} pp`, "
            f"Raw-`BIL` Max DD `{rc['raw_cash_max_dd']*100:.2f}%`)",
            f"- **20 bps Crash Spread (`V4-D5`):** CAGR `{b['centre_stresses']['crash_spread_20bps_info']['cagr']*100:.2f}%`, "
            f"Max DD `{b['centre_stresses']['crash_spread_20bps_info']['max_dd']*100:.2f}%`, "
            f"Gap `{b['centre_stresses']['crash_spread_20bps_info']['cagr_gap_pp']:+.2f} pp`",
            "",
            "### 3×3 Grid Variants",
            "| Lookback (L) | Vol Window (N) | CAGR | Max DD | Excess SR | Matched α* | Bench CAGR | Gap (pp) | Status |",
            "|---|---|---|---|---|---|---|---|---|",
        ])
        for v in b["variants"]:
            a_s = f"{v['benchmark_alpha']:.3f}" if v["benchmark_alpha"] is not None else "N/A"
            c_tag = " *(centre)*" if v["is_centre"] else ""
            lines.append(
                f"| `{v['lookback']}`{c_tag} | `{v['vol_window']}` | `{v['cagr']*100:.2f}%` | "
                f"`{v['max_dd']*100:.2f}%` | `{v['excess_sharpe']:.3f}` | `{a_s}` | "
                f"`{v['benchmark_cagr']*100:.2f}%` | `{v['cagr_gap_pp']:+.2f}` | `{v['bracket_status']}` |"
            )
        lines.append("")

    pl = payload["v4_d5_pre_lehman_shy_diagnostic"]
    lines.extend([
        "## 4. Pre-Lehman `SHY`-Sleeve Diagnostic (`V4-D5(2)`, `TLT/GLD/DBC + SHY`)",
        f"- Window: `{pl['window']}` (`T = {pl['trading_days']}` trading days) — "
        f"CAGR `{pl['cagr']*100:.2f}%`, Max DD `{pl['max_dd']*100:.2f}%`, Excess SR (over `SHY`) `{pl['excess_sharpe']:.3f}`",
        "",
    ])
    return "\n".join(lines)


def _strip_private(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_private(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [_strip_private(v) for v in obj]
    return obj


def run_v4_frozen_grid(
    data_dir: Path = DEFAULT_DATA_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    v3_trial_ledger_path: Path = DEFAULT_V3_TRIAL_LEDGER,
    v4_trial_ledger_out: Path = DEFAULT_V4_TRIAL_LEDGER,
    main_start_date: str = MAIN_START_DATE,
    pre_lehman_start_date: str = PRE_LEHMAN_START_DATE,
    v3_ref_start_date: str = V3_REF_START_DATE,
    verify_v3_parity: bool = True,
    subperiod_slices: tuple[tuple[str, str], ...] = DEFAULT_SUBPERIOD_SLICES,
    crisis_windows: dict[str, tuple[str, str]] = DEFAULT_CRISIS_WINDOWS,
    fixed_timestamp_utc: str | None = None,
    allow_repeat: bool = False,
) -> dict[str, Any]:
    """Execute the single frozen Gate 2 run on verified MANIFEST.json and persist all artifacts."""
    metrics_path = results_dir / "v4_grid_metrics.json"
    if metrics_path.exists() and not allow_repeat:
        raise FileExistsError(
            f"Refusing to overwrite existing frozen Gate 2 output '{metrics_path}'; "
            "pass allow_repeat=True (--allow-repeat) only for explicit audited re-runs."
        )

    manifest = verify_manifest_hashes(data_dir)
    manifest_sha = compute_sha256(data_dir / "MANIFEST.json")
    run_ts = fixed_timestamp_utc or datetime.now(timezone.utc).isoformat()

    primary_res = _evaluate_basket(
        basket_name="PRIMARY",
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker=CASH_TICKER,
        data_dir=data_dir,
        manifest=manifest,
        start_date=main_start_date,
        subperiod_slices=subperiod_slices,
        crisis_windows=crisis_windows,
    )
    oos_res = _evaluate_basket(
        basket_name="OOS",
        risky_tickers=OOS_RISKY_TICKERS,
        cash_ticker=CASH_TICKER,
        data_dir=data_dir,
        manifest=manifest,
        start_date=main_start_date,
        subperiod_slices=subperiod_slices,
        crisis_windows=crisis_windows,
    )

    # Finding #3: Pass verified_manifest when loading SPY/SHY
    spy_df = load_ticker_csv("SPY", data_dir=data_dir, series_type="adj", verified_manifest=manifest)
    shy_df = load_ticker_csv("SHY", data_dir=data_dir, series_type="adj", verified_manifest=manifest)
    v3_ref = run_v3_spy_reference(
        spy_df=spy_df,
        shy_df=shy_df,
        start_date=v3_ref_start_date,
        expected_cagr=V3_FROZEN_SPY_CAGR if verify_v3_parity else None,
        expected_max_dd=V3_FROZEN_SPY_MAX_DD if verify_v3_parity else None,
    )
    spy_close_rets = spy_df["close"].astype(float).pct_change().dropna()

    d7 = compute_combined_portfolio_analytics(
        v4_ledger=primary_res["_centre_ledger"],
        v3_daily_returns=v3_ref["daily_returns"],
        spy_daily_returns=spy_close_rets,
        cash_df=primary_res["_cash_df"],
        crisis_windows=crisis_windows,
    )
    raw_corr = d7["corr_v4_vs_v3_full"]
    if raw_corr is None:
        raise ValueError("Cannot score Criterion 3: full-sample v4-vs-v3 return correlation is undefined (zero variance)")
    corr_primary_v3 = float(raw_corr)

    global_score = score_global_gate2(
        primary_score=primary_res["score"],
        oos_score=oos_res["score"],
        corr_primary_v3=corr_primary_v3,
    )

    pooled_ex = primary_res["_excess_series"] + oos_res["_excess_series"]
    pooled_act = primary_res["_active_series"] + oos_res["_active_series"]
    pooled_d1 = {
        "primary_centre_dsr_pooled_18": compute_diagnostic_d1_series_suite(
            primary_res["_centre_ex_ret"], pooled_ex
        ),
        "primary_centre_dir_pooled_18": compute_diagnostic_d1_series_suite(
            primary_res["_centre_act_ret"], pooled_act
        ),
    }

    pl_basket = load_aligned_basket(
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker="SHY",
        data_dir=data_dir,
        start_date=pre_lehman_start_date,
        min_warmup_bars=max(LOOKBACK_GRID),
        max_fill_delay=2,
        verify_hashes=False,
        verified_manifest=manifest,
    )
    pl_sig = compute_multi_asset_trend_weights(
        price_frames=pl_basket["price_frames"],
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker="SHY",
        lookback=CENTRE_LOOKBACK,
        vol_window=CENTRE_VOL_WINDOW,
    )
    pl_led = run_multi_asset_engine(
        price_frames=pl_basket["price_frames"],
        target_weights=pl_sig["target_weights"],
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker="SHY",
        start_date=pre_lehman_start_date,
        cost_rate=BASE_COST_RATE,
        fill_delay=1,
    )
    pl_ex = compute_excess_returns_over_cash(pl_led, pl_basket["price_frames"]["SHY"])
    pre_lehman_diag = {
        "window": f"{pl_led.index[0]}..{pl_led.index[-1]}",
        "trading_days": int(len(pl_led)),
        "cagr": compute_cagr(pl_led),
        "max_dd": compute_max_drawdown(pl_led),
        "excess_sharpe": compute_sharpe_from_returns(pl_ex),
    }

    payload: dict[str, Any] = _strip_private(
        {
            "schema_version": "4.0",
            "run_timestamp_utc": run_ts,
            "main_start_date": main_start_date,
            "manifest_sha256": manifest_sha,
            "global_score": global_score,
            "v3_reference": {
                "start_date": v3_ref_start_date,
                "cagr": v3_ref["cagr"],
                "max_dd": v3_ref["max_dd"],
                "parity_verified": v3_ref["parity_verified"],
            },
            "v4_d7_v3_diversification": d7,
            "pooled_18_variant_d1": pooled_d1,
            "v4_d5_pre_lehman_shy_diagnostic": pre_lehman_diag,
            "baskets": {
                "PRIMARY": primary_res,
                "OOS": oos_res,
            },
        }
    )

    results_dir.mkdir(parents=True, exist_ok=True)
    report_path = results_dir / "v4_baseline_report.md"

    with open(metrics_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, allow_nan=False)
        fh.write("\n")

    report_path.write_text(_render_markdown_report(payload), encoding="utf-8")

    # Finding #5: True append-only Endnote 1 ledger — read existing v4 ledger if present
    ledger_src = v4_trial_ledger_out if v4_trial_ledger_out.exists() else v3_trial_ledger_path
    with open(ledger_src, "r", encoding="utf-8") as fh:
        ledger_doc = json.load(fh)
    entries = list(ledger_doc["entries"])
    entries.append(
        {
            "generation": "v4",
            "strategy": "multi_asset_excess_trend_unrenormalized_rms_invvol_monthly",
            "date": run_ts,
            "markets": {
                "primary": list(PRIMARY_RISKY_TICKERS) + [CASH_TICKER],
                "oos": list(OOS_RISKY_TICKERS) + [CASH_TICKER],
            },
            "sample_window": f"{primary_res['first_trading_date']}..{primary_res['last_trading_date']}",
            "trial_count_added_to_M": 18,
            "breakdown": {
                "primary_grid": 9,
                "oos_grid": 9,
            },
            "informational_stress_and_ablation_runs": {
                "centre_stress_late_fill_and_10bps": 4,
                "crash_spread_20bps": 2,
                "four_offset_timing_luck": 8,
                "raw_cash_bound": 2,
                "huang_2020_expanding_mean_ablation": 2,
                "pre_lehman_shy_diagnostic": 1,
            },
            "verdict": f"{global_score['global_verdict']} / {global_score['recommendation']}",
            "per_basket_outcomes": {
                "PRIMARY": "PASS" if primary_res["score"]["basket_passed"] else "FAIL",
                "OOS": "PASS" if oos_res["score"]["basket_passed"] else "FAIL",
                "C3_DIVERSIFICATION": "PASS" if global_score["c3_diversification_passed"] else "FAIL",
            },
            "manifest_sha256": manifest_sha,
            "metrics_json_sha256": compute_sha256(metrics_path),
            "report_md_sha256": compute_sha256(report_path),
        }
    )
    v4_ledger_doc = {
        "schema_version": ledger_doc.get("schema_version", "1.0"),
        "policy": ledger_doc.get(
            "policy",
            "Append-only cumulative trial ledger per Bailey & Lopez de Prado (2014) Endnote 1.",
        ),
        "entries": entries,
    }
    v4_trial_ledger_out.parent.mkdir(parents=True, exist_ok=True)
    with open(v4_trial_ledger_out, "w", encoding="utf-8") as fh:
        json.dump(v4_ledger_doc, fh, indent=2, allow_nan=False)
        fh.write("\n")

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Genesis v4 single-shot frozen Gate 2 grid")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    parser.add_argument("--v3-trial-ledger", type=Path, default=DEFAULT_V3_TRIAL_LEDGER)
    parser.add_argument("--v4-trial-ledger-out", type=Path, default=DEFAULT_V4_TRIAL_LEDGER)
    parser.add_argument("--allow-repeat", action="store_true")
    args = parser.parse_args()

    res = run_v4_frozen_grid(
        data_dir=args.data_dir,
        results_dir=args.results_dir,
        v3_trial_ledger_path=args.v3_trial_ledger,
        v4_trial_ledger_out=args.v4_trial_ledger_out,
        allow_repeat=args.allow_repeat,
    )
    gs = res["global_score"]
    print(f"Genesis v4 Gate 2 Verdict: {gs['global_verdict']} ({gs['recommendation']})")


if __name__ == "__main__":
    main()
