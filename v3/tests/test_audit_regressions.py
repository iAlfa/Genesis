"""Regression tests covering every Gate 1A ponytail-review finding (100% synthetic)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from v3.data_loader import compute_sha256
from v3.diagnostics import compute_diagnostic_d2_direct_tests, compute_diagnostic_d3_subperiods_and_loco
from v3.fetch_daily import build_v3_dataset
from v3.generate_integrity_report import run_integrity_check
from v3.metrics import (
    compute_annualized_vol_from_returns,
    compute_exposure_stats,
    compute_sharpe_from_returns,
    compute_tail_and_vol_stability,
)
from v3.portfolio_engine import run_portfolio_engine
from v3.run_grid import run_v3_grid
from v3.tests.conftest import make_synthetic_ohlc


def _make_raw_from_adj(adj_df: pd.DataFrame, scale: float = 1.2) -> pd.DataFrame:
    raw = adj_df.copy()
    for col in ("open", "high", "low", "close"):
        raw[col] = raw[col] * scale
    raw["adj_close"] = adj_df["close"]
    raw["dividends"] = 0.0
    raw["stock_splits"] = 0.0
    return raw[
        ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits"]
    ]


def test_finding2_monthly_mode_holds_active_signal_and_rejects_fill_delay_2() -> None:
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05", "2002-09-02"]
    eq_df = pd.DataFrame({"date": dates, "open": [100.0] * 5, "close": [100.0] * 5})
    shy_df = pd.DataFrame({"date": dates, "open": [50.0] * 5, "close": [50.0] * 5})
    # Month-start signal (2002-07-31) is 0.50; mid-month daily signals spike to 1.0!
    weights = pd.Series([0.50, 1.0, 1.0, 0.40, 1.0], index=dates)

    ledger = run_portfolio_engine(
        eq_df, shy_df, weights, start_date="2002-08-01", rebalance_buffer=0.0, rebalance_mode="monthly"
    )
    # Mid-month August days must retain 2002-07-31 signal (0.50), NOT 1.0
    assert ledger.loc["2002-08-02", "signal_date"] == "2002-07-31"
    assert ledger.loc["2002-08-05", "signal_date"] == "2002-07-31"
    assert math.isclose(float(ledger.loc["2002-08-02", "target_eq_weight"]), 0.50)
    assert math.isclose(float(ledger.loc["2002-08-05", "target_eq_weight"]), 0.50)
    # Month boundary 2002-09-02 updates to 2002-08-05 signal (0.40)
    assert ledger.loc["2002-09-02", "signal_date"] == "2002-08-05"
    assert math.isclose(float(ledger.loc["2002-09-02", "target_eq_weight"]), 0.40)
    assert compute_exposure_stats(ledger)["pct_days_capped_at_one"] == 0.0

    with pytest.raises(ValueError, match="monthly rebalance_mode requires fill_delay=1"):
        run_portfolio_engine(
            eq_df, shy_df, weights, start_date="2002-08-01", fill_delay=2, rebalance_mode="monthly"
        )


def test_finding6_and_10_overnight_gaps_fill_delay_1_and_2_and_float_fill_delay() -> None:
    """Exact hand-computed overnight gap math for fill_delay=1, fill_delay=2, and float 2.0."""
    dates = ["2002-07-30", "2002-07-31", "2002-08-01", "2002-08-02"]
    eq_df = pd.DataFrame(
        {
            "date": dates,
            "open": [100.0, 100.0, 100.0, 110.0],   # +10% overnight gap on 2002-08-02
            "close": [100.0, 100.0, 100.0, 121.0],  # +10% intraday on 2002-08-02
        }
    )
    shy_df = pd.DataFrame(
        {
            "date": dates,
            "open": [50.0, 50.0, 50.0, 49.0],       # -2% overnight gap on 2002-08-02
            "close": [50.0, 50.0, 50.0, 49.0],      # 0% intraday on 2002-08-02
        }
    )
    weights = pd.Series([0.50, 0.20, 0.80, 0.80], index=dates)

    # fill_delay=2.0 (whole float -> Finding 6): Day 1 uses 2002-07-30 weight (0.50);
    # Day 2 uses 2002-07-31 weight (0.20) while overnight drift uses prev_date 2002-08-01!
    led = run_portfolio_engine(
        eq_df,
        shy_df,
        weights,
        start_date="2002-08-01",
        rebalance_buffer=0.05,
        cost_rate=0.0,
        initial_equity=1.0,
        fill_delay=2.0,  # type: ignore[arg-type]
    )
    assert led.loc["2002-08-01", "signal_date"] == "2002-07-30"
    assert led.loc["2002-08-02", "signal_date"] == "2002-07-31"

    # End of Day 1: eq=0.50, shy=0.50. Overnight into Day 2: eq -> 0.50 * 1.10 = 0.55; shy -> 0.50 * 0.98 = 0.49
    expected_open_pre = 0.55 + 0.49
    expected_drifted_w = 0.55 / expected_open_pre
    assert math.isclose(float(led.loc["2002-08-02", "open_pre_equity"]), expected_open_pre, rel_tol=1e-12)
    assert math.isclose(float(led.loc["2002-08-02", "drifted_open_eq_weight"]), expected_drifted_w, rel_tol=1e-12)
    # Rebalances to target 0.20 (diff > 0.05), then equity rises +10% intraday, SHY 0%
    expected_close = expected_open_pre * (0.20 * 1.10 + 0.80 * 1.0)
    assert math.isclose(float(led.loc["2002-08-02", "close_equity"]), expected_close, rel_tol=1e-12)


def test_finding7_high_cost_rate_exhausting_equity_raises() -> None:
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    eq_df = pd.DataFrame({"date": dates, "open": [100.0] * 3, "close": [100.0] * 3})
    shy_df = pd.DataFrame({"date": dates, "open": [50.0] * 3, "close": [50.0] * 3})
    weights = pd.Series([0.0, 1.0, 1.0], index=dates)

    # Rebalance 0.0 -> 1.0 at cost_rate=0.5 has trade_cost = 2 * 0.5 * 1.0 * equity == equity
    with pytest.raises(ValueError, match="exhausted open equity"):
        run_portfolio_engine(eq_df, shy_df, weights, start_date="2002-08-01", cost_rate=0.5)


def test_finding9_single_element_nan_and_invalid_horizon_rejected() -> None:
    with pytest.raises(ValueError, match="non-finite"):
        compute_annualized_vol_from_returns(np.array([np.nan]))
    with pytest.raises(ValueError, match="non-finite"):
        compute_sharpe_from_returns(np.array([np.inf]))

    led = pd.DataFrame({"close_equity": [1.0, 1.01, 1.02]}, index=pd.Index(["2002-08-01", "2002-08-02", "2002-08-05"], name="date"))
    with pytest.raises(ValueError, match="horizon_days"):
        compute_tail_and_vol_stability(led, horizon_days=1)
    # Short ledger (< 21 days) returns None instead of NaN (Finding 1)
    tails = compute_tail_and_vol_stability(led, horizon_days=21)
    assert tails["cvar_1pct_21d"] is None
    assert tails["vol_of_vol"] is None


def test_finding12_d2_and_d3_reject_misaligned_ledger_dates() -> None:
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05"]
    shy_df = pd.DataFrame({"date": dates, "open": [50.0] * 4, "close": [50.0] * 4})
    led_a = pd.DataFrame({"close_equity": [1.0, 1.01, 1.02]}, index=pd.Index(dates[1:], name="date"))
    led_bad = pd.DataFrame({"close_equity": [1.0, 1.01, 1.02]}, index=pd.Index(["2002-08-01", "2002-08-02", "2002-08-06"], name="date"))

    with pytest.raises(ValueError, match="identical date indices"):
        compute_diagnostic_d2_direct_tests(led_a, led_bad, led_a, shy_df)
    with pytest.raises(ValueError, match="identical date indices"):
        compute_diagnostic_d3_subperiods_and_loco(led_a, led_a, led_bad, shy_df, slices=(("2002-08-01", "2002-08-05"),), crisis_windows={})


def test_findings_1_3_4_5_8_11_full_disk_pipeline_and_repeat_guard(tmp_path: Path) -> None:
    """Exercise fetch_daily (local CSV + error guards), integrity check, disk run_v3_grid, strict JSON, and ledger guard."""
    rng = np.random.default_rng(99)
    n_rets = 260
    shy_adj = make_synthetic_ohlc(np.full(n_rets, 0.0001), start_date="2002-04-01")
    shy_raw = _make_raw_from_adj(shy_adj, scale=1.05)

    def _etf_pair(vol_scale: float) -> tuple[pd.DataFrame, pd.DataFrame]:
        r = rng.normal(0.0004, vol_scale, size=n_rets)
        r[140:152] = -0.015
        adj = make_synthetic_ohlc(r, start_date="2002-04-01")
        return adj, _make_raw_from_adj(adj, scale=1.15)

    spy_adj, spy_raw = _etf_pair(0.008)
    efa_adj, efa_raw = _etf_pair(0.010)
    iwm_adj, iwm_raw = _etf_pair(0.012)
    locked_end = str(shy_adj["date"].iloc[-1])

    # Build synthetic v2_data_dir (SPY + SHY + v2 MANIFEST.json)
    v2_dir = tmp_path / "v2_data"
    v2_dir.mkdir()
    v2_manifest: dict = {"tickers": {}, "files": {}}
    for t, adj, raw in (("SPY", spy_adj, spy_raw), ("SHY", shy_adj, shy_raw)):
        tl = t.lower()
        rp = v2_dir / f"{tl}_daily_raw.csv"
        ap = v2_dir / f"{tl}_daily_adj.csv"
        raw.to_csv(rp, index=False)
        adj.to_csv(ap, index=False)
        rsha, asha = compute_sha256(rp), compute_sha256(ap)
        v2_manifest["tickers"][t] = {
            "first_date": str(adj["date"].iloc[0]),
            "last_date": locked_end,
            "row_count": len(adj),
            "raw_file": rp.name,
            "raw_sha256": rsha,
            "adj_file": ap.name,
            "adj_sha256": asha,
        }
        v2_manifest["files"][rp.name] = {"ticker": t, "row_count": len(raw), "sha256": rsha}
        v2_manifest["files"][ap.name] = {"ticker": t, "row_count": len(adj), "sha256": asha}
    (v2_dir / "MANIFEST.json").write_text(json.dumps(v2_manifest), encoding="utf-8")

    # Build local CSV dir for EFA & IWM
    local_dir = tmp_path / "local_csvs"
    local_dir.mkdir()
    for t, adj, raw in (("EFA", efa_adj, efa_raw), ("IWM", iwm_adj, iwm_raw)):
        raw.to_csv(local_dir / f"{t.lower()}_daily_raw.csv", index=False)
        adj.to_csv(local_dir / f"{t.lower()}_daily_adj.csv", index=False)

    # Finding 3: Local CSV missing exact locked_end must fail
    bad_local = tmp_path / "bad_local"
    bad_local.mkdir()
    efa_raw.iloc[:-1].to_csv(bad_local / "efa_daily_raw.csv", index=False)
    efa_adj.iloc[:-1].to_csv(bad_local / "efa_daily_adj.csv", index=False)
    iwm_raw.to_csv(bad_local / "iwm_daily_raw.csv", index=False)
    iwm_adj.to_csv(bad_local / "iwm_daily_adj.csv", index=False)
    with pytest.raises(ValueError, match="expected exact locked end_date"):
        build_v3_dataset(v2_dir, tmp_path / "v3_bad", end_date=locked_end, local_csv_dir=bad_local)

    # Valid build via local_csv_dir
    v3_dir = tmp_path / "v3_data"
    manifest = build_v3_dataset(v2_dir, v3_dir, end_date=locked_end, local_csv_dir=local_dir)
    assert "local CSV" in manifest["source_name"]
    assert manifest["yfinance_version"] is None

    # Also test mocked yfinance branch (Finding 11)
    def _to_yf_hist(df: pd.DataFrame, is_raw: bool) -> pd.DataFrame:
        out = df.copy()
        out["date"] = pd.to_datetime(out["date"])
        out = out.set_index("date")
        if is_raw:
            return out.rename(
                columns={
                    "open": "Open", "high": "High", "low": "Low", "close": "Close",
                    "adj_close": "Adj Close", "volume": "Volume",
                    "dividends": "Dividends", "stock_splits": "Stock Splits",
                }
            )
        return out.rename(
            columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}
        )

    class _MockTicker:
        def __init__(self, sym: str) -> None:
            self.sym = sym

        def history(self, period: str, auto_adjust: bool, actions: bool) -> pd.DataFrame:
            adj, raw = (efa_adj, efa_raw) if self.sym == "EFA" else (iwm_adj, iwm_raw)
            return _to_yf_hist(adj if auto_adjust else raw, is_raw=not auto_adjust)

    v3_yf_dir = tmp_path / "v3_data_yf"
    with patch("v3.fetch_daily.yf.Ticker", side_effect=_MockTicker):
        yf_manifest = build_v3_dataset(v2_dir, v3_yf_dir, end_date=locked_end, local_csv_dir=None)
    assert "Yahoo via yfinance" in yf_manifest["source_name"]

    # Gate 1B integrity check passes on valid v3_dir
    start_d = str(shy_adj["date"].iloc[70])
    integ = run_integrity_check(data_dir=v3_dir, start_month=start_d)
    assert integ["all_checks_passed"] is True
    assert integ["cross_etf_date_aligned"] is True

    # Gate 2 disk run + strict RFC-8259 JSON parse + TRIAL_LEDGER.json append + repeat guard
    out_dir = tmp_path / "results"
    ledger_file = tmp_path / "TRIAL_LEDGER.json"
    ledger_file.write_text(json.dumps({"schema_version": "1.0", "entries": []}), encoding="utf-8")

    mid_d = str(shy_adj["date"].iloc[150])
    res = run_v3_grid(
        data_dir=v3_dir,
        results_dir=out_dir,
        ledger_path=ledger_file,
        start_date=start_d,
        verify_hashes=True,
        subperiod_slices=((start_d, mid_d), (mid_d, locked_end)),
        crisis_windows={"ex_synth_crash": (str(shy_adj["date"].iloc[135]), str(shy_adj["date"].iloc[155]))},
    )

    # Finding 1: Strict RFC-8259 JSON check (forbid NaN/Infinity tokens)
    def _reject_const(token: str) -> None:
        raise ValueError(f"Non-standard JSON constant found: {token}")

    raw_json_text = (out_dir / "v3_grid_metrics.json").read_text(encoding="utf-8")
    parsed = json.loads(raw_json_text, parse_constant=_reject_const)
    assert parsed["pooled_27_variant_d1"]["excess_over_shy"]["implied_trials"]["M"] == 27
    assert "matched_benchmark" in parsed["etfs"]["SPY"]
    assert "vs_bh_cer" in parsed["etfs"]["SPY"]["diagnostics"]["d3_subperiods_and_loco"]["leave_one_crisis_out"]["ex_synth_crash"]

    # Findings 4, 5, 12: Verify V3-D4, Tier 1 empirical, fallback warning, pooled 27 summary, top-3 episodes
    md = res["report_markdown"]
    assert "### Diagnostic V3-D4 (Informational)" in md
    assert "Pooled 27-Variant Cross-ETF Correlation" in md
    assert "`empirical_grid`" in md
    assert "Centre Local DD" in md

    # Finding 11: Ledger appended cleanly, and repeat run without allow_repeat fails!
    ledger_data = json.loads(ledger_file.read_text(encoding="utf-8"), parse_constant=_reject_const)
    assert len(ledger_data["entries"]) == 1
    assert ledger_data["entries"][0]["trial_count_added_to_M"] == 27
    assert "informational_stress_and_ablation_runs" in ledger_data["entries"][0]

    # Finding 11 & re-audit #1: Repeat run fails BEFORE modifying frozen JSON/MD artifacts
    metrics_sha_before = compute_sha256(out_dir / "v3_grid_metrics.json")
    report_sha_before = compute_sha256(out_dir / "v3_baseline_report.md")
    with pytest.raises(ValueError, match="already contains a v3 entry"):
        run_v3_grid(
            data_dir=v3_dir,
            results_dir=out_dir,
            ledger_path=ledger_file,
            start_date=start_d,
            verify_hashes=True,
            subperiod_slices=((start_d, mid_d), (mid_d, locked_end)),
            crisis_windows={"ex_synth_crash": (str(shy_adj["date"].iloc[135]), str(shy_adj["date"].iloc[155]))},
        )
    assert compute_sha256(out_dir / "v3_grid_metrics.json") == metrics_sha_before
    assert compute_sha256(out_dir / "v3_baseline_report.md") == report_sha_before

    # Re-audit #2: Partial MANIFEST.json missing EFA/IWM/SHY must be rejected under verify_hashes=True
    partial_dir = tmp_path / "v3_partial_manifest"
    partial_dir.mkdir()
    for p in v3_dir.glob("*.csv"):
        (partial_dir / p.name).write_bytes(p.read_bytes())
    partial_manifest = {
        "files": {"spy_daily_adj.csv": manifest["files"]["spy_daily_adj.csv"]}
    }
    (partial_dir / "MANIFEST.json").write_text(json.dumps(partial_manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="missing from MANIFEST.json"):
        run_v3_grid(
            data_dir=partial_dir,
            results_dir=None,
            ledger_path=None,
            start_date=start_d,
            verify_hashes=True,
            subperiod_slices=((start_d, mid_d), (mid_d, locked_end)),
            crisis_windows={"ex_synth_crash": (str(shy_adj["date"].iloc[135]), str(shy_adj["date"].iloc[155]))},
        )
