"""TDD Layer 3 synthetic tests for v4 diagnostics (V4-D1..V4-D7), integrity check, and run_grid."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from v4.data_loader import compute_sha256
from v4.diagnostics import (
    compute_cer_comparison,
    compute_combined_portfolio_analytics,
    compute_deflated_sharpe_ratio,
    compute_diagnostic_d1_series_suite,
    compute_four_offset_diagnostic,
    compute_huang_expanding_mean_ablation,
    compute_implied_independent_trials,
    compute_jobson_korkie_memmel_test,
    compute_leave_one_crisis_out,
    compute_subperiod_table,
)
from v4.generate_integrity_report import run_integrity_check
from v4.portfolio_engine import run_multi_asset_engine
from v4.run_grid import run_v4_frozen_grid
from v4.trend_signal import compute_multi_asset_trend_weights


def _make_dates(start: str, periods: int) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start=start, periods=periods)]


def _make_raw_and_adj(
    dates: list[str],
    closes: np.ndarray,
    opens: np.ndarray | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    c = np.asarray(closes, dtype=float)
    o = c.copy() if opens is None else np.asarray(opens, dtype=float)
    hi = np.maximum(o, c) * 1.003
    lo = np.minimum(o, c) * 0.997
    vol = np.full(len(c), 1_000_000.0)
    adj = pd.DataFrame(
        {"date": dates, "open": o, "high": hi, "low": lo, "close": c, "volume": vol}
    )
    raw = pd.DataFrame(
        {
            "date": dates,
            "open": o,
            "high": hi,
            "low": lo,
            "close": c,
            "adj_close": c,
            "volume": vol,
            "dividends": np.zeros(len(c)),
            "stock_splits": np.zeros(len(c)),
        }
    )
    return raw, adj


def _write_synthetic_v4_dataset(tmp_path: Path) -> tuple[Path, Path]:
    """Create a complete 9-ticker synthetic v4 dataset + synthetic v3 TRIAL_LEDGER.json in tmp_path."""
    # Span 2005-12-01 through 2026-11-05? Keep fast (~620 trading days covering 2006-01..2008-06..2010-06)
    # Wait: test custom start_date & short subperiods cleanly so synthetic end-to-end runs in < 2s!
    dates = _make_dates("2006-01-03", 900)  # covers 2006-01-03 .. ~2009-06-15
    rng = np.random.default_rng(2026)

    specs = {
        "TLT": (0.00025, 0.009),
        "GLD": (0.00035, 0.011),
        "DBC": (0.00020, 0.013),
        "BIL": (0.00008, 0.0002),
        "LQD": (0.00020, 0.005),
        "VNQ": (0.00025, 0.013),
        "EEM": (0.00030, 0.015),
        "SPY": (0.00035, 0.011),
        "SHY": (0.00010, 0.0008),
    }

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    files_meta: dict[str, dict[str, object]] = {}
    tickers_meta: dict[str, dict[str, object]] = {}

    for t, (mu, sig) in specs.items():
        r = rng.normal(mu, sig, size=len(dates))
        # Inject synchronized equity/credit stress mid-sample (bars 560..610)
        if t in ("SPY", "VNQ", "EEM", "LQD"):
            r[560:610] -= 0.006
        elif t == "TLT":
            r[560:610] += 0.004
        c = 100.0 * np.cumprod(1.0 + r)
        o = np.concatenate(([100.0], c[:-1] * (1.0 + rng.normal(0.0, sig * 0.2, size=len(dates) - 1))))
        raw_df, adj_df = _make_raw_and_adj(dates, c, o)

        raw_name = f"{t.lower()}_daily_raw.csv"
        adj_name = f"{t.lower()}_daily_adj.csv"
        raw_df.to_csv(data_dir / raw_name, index=False)
        adj_df.to_csv(data_dir / adj_name, index=False)
        r_sha = compute_sha256(data_dir / raw_name)
        a_sha = compute_sha256(data_dir / adj_name)

        files_meta[raw_name] = {
            "ticker": t,
            "series_type": "raw_unadjusted_with_actions",
            "row_count": len(raw_df),
            "first_date": dates[0],
            "last_date": dates[-1],
            "sha256": r_sha,
            "dividends_sum": 0.0,
            "stock_splits_sum": 0.0,
        }
        files_meta[adj_name] = {
            "ticker": t,
            "series_type": "total_return_adjusted",
            "row_count": len(adj_df),
            "first_date": dates[0],
            "last_date": dates[-1],
            "sha256": a_sha,
        }
        tickers_meta[t] = {
            "first_date": dates[0],
            "last_date": dates[-1],
            "row_count": len(adj_df),
            "raw_file": raw_name,
            "raw_sha256": r_sha,
            "adj_file": adj_name,
            "adj_sha256": a_sha,
            "provenance": "synthetic_fixture",
        }

    manifest = {
        "source_name": "synthetic_v4_test",
        "locked_end_date": dates[-1],
        "tickers": tickers_meta,
        "files": files_meta,
    }
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Seed synthetic v3 trial ledger with M=95 (v1=0, v2=68, v3=27)
    seed_ledger_path = tmp_path / "v3_trial_ledger.json"
    seed_ledger = {
        "schema_version": "1.0",
        "policy": "Append-only cumulative trial ledger.",
        "entries": [
            {"generation": "v1", "trial_count_added_to_M": 0},
            {"generation": "v2", "trial_count_added_to_M": 68},
            {"generation": "v3", "trial_count_added_to_M": 27},
        ],
    }
    seed_ledger_path.write_text(json.dumps(seed_ledger, indent=2), encoding="utf-8")
    return data_dir, seed_ledger_path


def test_dsr_implied_trials_jkm_and_cer_math() -> None:
    """Verify DSR small-N fallback, 1/(T-1) floor, Appendix C N_hat, JKM identical-series p=1, and CER."""
    rng = np.random.default_rng(10)
    r_base = rng.normal(0.0005, 0.01, size=500)
    # 9 highly correlated series -> empirical SR variance < 1/(T-1) floor and N_hat < 9
    grid_series = [r_base + rng.normal(0.0, 0.0005, size=500) for _ in range(9)]

    indep = compute_implied_independent_trials(grid_series)
    assert indep["M"] == 9
    assert 1.0 <= indep["n_hat"] < 9.0
    assert indep["well_conditioned"] is True

    d1 = compute_diagnostic_d1_series_suite(r_base, grid_series, trial_counts=(9, 18, 113))
    assert d1["empirical_variance_collapsed_below_floor"] is True
    assert "sampling_floor_1_over_Tm1" in d1["tiers"]
    assert "M_113" in d1["tiers"]["sampling_floor_1_over_Tm1"]["by_trials"]

    # Small N_eff <= 2.0 must trigger PSR fallback
    dsr_small = compute_deflated_sharpe_ratio(0.05, 0.001, 500, 0.0, 3.0, n_eff=1.5)
    assert dsr_small["small_n_fallback"] is True
    assert dsr_small["sr_0_daily"] == 0.0

    # JKM identical series -> delta_sr = 0, p_value = 1.0
    jkm_same = compute_jobson_korkie_memmel_test(r_base, r_base)
    assert jkm_same["delta_sr_ann"] == 0.0
    assert jkm_same["p_value"] == 1.0

    # Higher return + lower vol -> strictly positive delta_CER
    r_better = rng.normal(0.0010, 0.005, size=500)
    cer = compute_cer_comparison(r_better, r_base, gammas=(2.0, 5.0, 10.0))
    assert all(v["delta_cer_pp"] > 0.0 for v in cer.values())


def test_huang_expanding_mean_ablation_is_strictly_causal() -> None:
    """Diagnostic V4-D6 expanding-mean ablation must be invariant to 100x future price corruption."""
    dates = _make_dates("2008-01-02", 180)
    rng = np.random.default_rng(77)
    world1: dict[str, pd.DataFrame] = {}
    for t, mu in (("A", 0.0005), ("B", -0.0004), ("C", 0.0002), ("BIL", 0.0001)):
        c = 100.0 * np.cumprod(1.0 + rng.normal(mu, 0.01 if t != "BIL" else 0.0003, size=180))
        world1[t] = pd.DataFrame(
            {"open": c, "high": c * 1.002, "low": c * 0.998, "close": c, "volume": np.full(180, 1e5)},
            index=pd.Index(dates, name="date"),
        )
    split_idx = 120
    split_date = dates[split_idx]
    world2 = {t: df.copy() for t, df in world1.items()}
    for t in world2:
        world2[t].iloc[split_idx + 1 :, :4] *= 100.0

    ab1 = compute_huang_expanding_mean_ablation(world1, ("A", "B", "C"), "BIL", start_date="2008-04-01", min_periods=20, vol_window=10)
    ab2 = compute_huang_expanding_mean_ablation(world2, ("A", "B", "C"), "BIL", start_date="2008-04-01", min_periods=20, vol_window=10)
    pd.testing.assert_frame_equal(
        ab1["ledger"].loc[:split_date],
        ab2["ledger"].loc[:split_date],
        check_exact=True,
    )


def test_combined_50_50_portfolio_and_four_offset_diagnostic() -> None:
    """Verify V4-D7 50/50 combined portfolio and V4-D5 4-offset timing-luck spread."""
    dates = _make_dates("2008-01-02", 260)
    rng = np.random.default_rng(55)
    prices: dict[str, pd.DataFrame] = {}
    for t, sig in (("A", 0.01), ("B", 0.012), ("C", 0.014), ("BIL", 0.0002)):
        c = 100.0 * np.cumprod(1.0 + rng.normal(0.0003, sig, size=260))
        prices[t] = pd.DataFrame(
            {"open": c, "high": c * 1.001, "low": c * 0.999, "close": c, "volume": np.full(260, 1e5)},
            index=pd.Index(dates, name="date"),
        )

    four_off = compute_four_offset_diagnostic(
        prices, ("A", "B", "C"), "BIL", start_date="2008-04-01", lookback=20, vol_window=10, cost_rate=0.0005
    )
    assert set(four_off["by_offset"].keys()) == {"offset_0", "offset_5", "offset_10", "offset_15"}
    assert four_off["cagr_spread_pp"] >= 0.0

    # Combined 50/50 with synthetic uncorrelated v3 & SPY returns
    sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=20, vol_window=10)
    v4_led = run_multi_asset_engine(prices, sig["target_weights"], ("A", "B", "C"), "BIL", "2008-04-01", 0.0005)
    v3_rets = pd.Series(rng.normal(0.0003, 0.006, size=len(v4_led)), index=v4_led.index)
    spy_rets = pd.Series(rng.normal(0.0004, 0.012, size=len(v4_led)), index=v4_led.index)
    comb = compute_combined_portfolio_analytics(
        v4_ledger=v4_led,
        v3_daily_returns=v3_rets,
        spy_daily_returns=spy_rets,
        cash_df=prices["BIL"],
        crisis_windows={"mid_stress": (str(v4_led.index[40]), str(v4_led.index[90]))},
    )
    assert -1.0 <= comb["corr_v4_vs_v3_full"] <= 1.0
    assert math.isfinite(comb["combined_50_50"]["cagr"])
    assert 0.0 <= comb["combined_50_50"]["max_dd"] < 1.0


def test_subperiods_and_leave_one_crisis_out() -> None:
    """Verify Method-A rebased subperiods and leave-one-crisis-out excision."""
    dates = _make_dates("2008-05-01", 120)
    rng = np.random.default_rng(404)
    r_strat = rng.normal(0.0012, 0.004, size=119)
    r_bench = rng.normal(0.0005, 0.004, size=119)
    led = pd.DataFrame({"close_equity": np.cumprod(1.0 + r_strat)}, index=pd.Index(dates[1:], name="date"))
    bench = pd.DataFrame({"close_equity": np.cumprod(1.0 + r_bench)}, index=pd.Index(dates[1:], name="date"))
    bil = pd.DataFrame({"close": 100.0 * np.cumprod(1.0 + np.full(120, 0.0001))}, index=pd.Index(dates, name="date"))

    subs = compute_subperiod_table(led, bench, bil, slices=((dates[1], dates[60]), (dates[61], dates[-1])))
    assert len(subs) == 2
    assert math.isfinite(subs[0]["strategy_excess_sharpe"])

    loco = compute_leave_one_crisis_out(led, bench, bil, crisis_windows={"win1": (dates[20], dates[40])})
    assert "ex_win1" in loco
    assert loco["ex_win1"]["remaining_days"] == 119 - 21


def test_integrity_report_and_deterministic_end_to_end_run_grid(tmp_path: Path) -> None:
    """Gate 1B integrity + full synthetic run_v4_frozen_grid produces bit-identical JSON & M=113 ledger."""
    data_dir, seed_ledger_path = _write_synthetic_v4_dataset(tmp_path)

    integ = run_integrity_check(
        data_dir=data_dir,
        main_start_date="2008-06-02",
        pre_lehman_start_date="2007-03-01",
        min_warmup_bars=252,
    )
    assert integ["all_checks_passed"] is True
    assert integ["cross_basket_date_aligned"] is True

    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"
    res1 = run_v4_frozen_grid(
        data_dir=data_dir,
        results_dir=out1,
        v3_trial_ledger_path=seed_ledger_path,
        v4_trial_ledger_out=out1 / "TRIAL_LEDGER.json",
        main_start_date="2008-06-02",
        pre_lehman_start_date="2007-03-01",
        v3_ref_start_date="2006-06-01",
        verify_v3_parity=False,
        subperiod_slices=(("2008-06-02", "2008-12-31"), ("2009-01-02", "2009-06-15")),
        crisis_windows={"gfc_slice": ("2008-06-02", "2008-12-31")},
        fixed_timestamp_utc="2026-11-29T00:00:00+00:00",
    )
    res2 = run_v4_frozen_grid(
        data_dir=data_dir,
        results_dir=out2,
        v3_trial_ledger_path=seed_ledger_path,
        v4_trial_ledger_out=out2 / "TRIAL_LEDGER.json",
        main_start_date="2008-06-02",
        pre_lehman_start_date="2007-03-01",
        v3_ref_start_date="2006-06-01",
        verify_v3_parity=False,
        subperiod_slices=(("2008-06-02", "2008-12-31"), ("2009-01-02", "2009-06-15")),
        crisis_windows={"gfc_slice": ("2008-06-02", "2008-12-31")},
        fixed_timestamp_utc="2026-11-29T00:00:00+00:00",
    )
    assert res1["global_score"]["global_verdict"] in ("PASS", "FAIL")
    assert res1["global_score"]["global_verdict"] == res2["global_score"]["global_verdict"]
    h1 = hashlib.sha256((out1 / "v4_grid_metrics.json").read_bytes()).hexdigest()
    h2 = hashlib.sha256((out2 / "v4_grid_metrics.json").read_bytes()).hexdigest()
    assert h1 == h2

    parsed = json.loads((out1 / "v4_grid_metrics.json").read_text(encoding="utf-8"))
    assert set(parsed["baskets"].keys()) == {"PRIMARY", "OOS"}
    ledger_json = json.loads((out1 / "TRIAL_LEDGER.json").read_text(encoding="utf-8"))
    total_m = sum(int(e["trial_count_added_to_M"]) for e in ledger_json["entries"])
    assert total_m == 113
    assert (out1 / "v4_baseline_report.md").exists()
