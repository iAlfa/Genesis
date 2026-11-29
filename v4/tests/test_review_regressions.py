"""Regression tests proving all 13 Gate 1A ponytail-review findings stay closed."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v4.benchmark import build_scaled_target_weights, solve_benchmark
from v4.data_loader import compute_sha256, load_ticker_csv
from v4.diagnostics import (
    compute_combined_portfolio_analytics,
    compute_jobson_korkie_memmel_test,
    compute_return_moments_and_daily_sr,
)
from v4.episodes import find_series_episodes
from v4.fetch_daily import _copy_verified_v3_ticker, build_v4_dataset
from v4.generate_integrity_report import check_adjusted_open_consistency, run_integrity_check
from v4.metrics import compute_sharpe_from_returns, compute_sortino_from_returns
from v4.portfolio_engine import run_multi_asset_engine
from v4.run_grid import run_v4_frozen_grid
from v4.scorer import score_basket_gate2
from v4.tests.test_diagnostics_and_pipeline import _make_raw_and_adj, _write_synthetic_v4_dataset
from v4.trend_signal import compute_multi_asset_trend_weights
from v4.validation import normalize_price_df, require_finite_float


def _b_dates(start: str, periods: int) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start=start, periods=periods)]


def _ohlc(dates: list[str], closes: np.ndarray | list[float], opens: np.ndarray | list[float] | None = None) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = c.copy() if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame(
        {"open": o, "high": np.maximum(o, c) * 1.002, "low": np.minimum(o, c) * 0.998, "close": c, "volume": np.full(len(c), 1e5)},
        index=pd.Index(dates, name="date"),
    )


def test_finding1_and_finding5_and_finding6_and_dec4_in_run_grid(tmp_path: Path) -> None:
    """Prove: (1) raw-cash bound reuses exact centre weights & positive dividend drag,
    (5) overwrite guard + true append-only ledger (M=113 -> 131),
    (6) V4-D7 neutral crisis keys vs V4-D3 ex_* keys,
    (8a) DEC-4 stress gaps use exact fixed base benchmark CAGR.
    """
    data_dir, seed_ledger_path = _write_synthetic_v4_dataset(tmp_path)

    # Make BIL adj grow at +5%/yr while BIL raw stays flat (~100) so dividend drag is strictly positive
    bil_adj = pd.read_csv(data_dir / "bil_daily_adj.csv")
    bil_raw = pd.read_csv(data_dir / "bil_daily_raw.csv")
    n = len(bil_adj)
    adj_curve = 100.0 * (1.0002 ** np.arange(n))
    for col in ("open", "high", "low", "close"):
        bil_adj[col] = adj_curve
    for col in ("open", "high", "low", "close"):
        bil_raw[col] = 100.0
    bil_raw["adj_close"] = adj_curve
    bil_adj.to_csv(data_dir / "bil_daily_adj.csv", index=False)
    bil_raw.to_csv(data_dir / "bil_daily_raw.csv", index=False)

    manifest = json.loads((data_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    manifest["files"]["bil_daily_adj.csv"]["sha256"] = compute_sha256(data_dir / "bil_daily_adj.csv")
    manifest["files"]["bil_daily_raw.csv"]["sha256"] = compute_sha256(data_dir / "bil_daily_raw.csv")
    manifest["tickers"]["BIL"]["adj_sha256"] = manifest["files"]["bil_daily_adj.csv"]["sha256"]
    manifest["tickers"]["BIL"]["raw_sha256"] = manifest["files"]["bil_daily_raw.csv"]["sha256"]
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    out_dir = tmp_path / "results"
    ledger_out = tmp_path / "TRIAL_LEDGER.json"
    res = run_v4_frozen_grid(
        data_dir=data_dir,
        results_dir=out_dir,
        v3_trial_ledger_path=seed_ledger_path,
        v4_trial_ledger_out=ledger_out,
        main_start_date="2008-06-02",
        pre_lehman_start_date="2007-03-01",
        v3_ref_start_date="2006-06-01",
        verify_v3_parity=False,
        subperiod_slices=(("2008-06-02", "2008-12-31"), ("2009-01-02", "2009-06-15")),
        crisis_windows={"gfc_2008": ("2008-06-02", "2008-12-31")},
        fixed_timestamp_utc="2026-11-29T00:00:00+00:00",
    )

    # Finding #1: stripping BIL dividends MUST reduce CAGR (drag >= 0) when holding BIL > 0%
    for bname in ("PRIMARY", "OOS"):
        rc = res["baskets"][bname]["diagnostics"]["v4_d5_raw_cash_bound"]
        assert rc["cash_dividend_drag_pp"] >= 0.0

    # Finding #6: V4-D7 has neutral key 'gfc_2008'; V4-D3 LOCO has 'ex_gfc_2008'
    assert "gfc_2008" in res["v4_d7_v3_diversification"]["crisis_regimes"]
    assert "ex_gfc_2008" not in res["v4_d7_v3_diversification"]["crisis_regimes"]
    assert "ex_gfc_2008" in res["baskets"]["PRIMARY"]["diagnostics"]["v4_d3_leave_one_crisis_out"]

    # Finding #8a: DEC-4 fixed base benchmark during stresses
    for bname in ("PRIMARY", "OOS"):
        base_bench_cagr = res["baskets"][bname]["binding_matched_benchmark"]["cagr"]
        for s_key in ("late_fill", "doubled_cost", "crash_spread_20bps_info"):
            st = res["baskets"][bname]["centre_stresses"][s_key]
            expected_gap = (base_bench_cagr - st["cagr"]) * 100.0
            assert math.isclose(st["cagr_gap_pp"], expected_gap, abs_tol=1e-12)

    # Finding #5: Default re-run refuses overwrite; explicit allow_repeat=True appends (+18 -> 131)
    with pytest.raises(FileExistsError):
        run_v4_frozen_grid(
            data_dir=data_dir,
            results_dir=out_dir,
            v3_trial_ledger_path=seed_ledger_path,
            v4_trial_ledger_out=ledger_out,
            verify_v3_parity=False,
        )
    run_v4_frozen_grid(
        data_dir=data_dir,
        results_dir=out_dir,
        v3_trial_ledger_path=seed_ledger_path,
        v4_trial_ledger_out=ledger_out,
        main_start_date="2008-06-02",
        pre_lehman_start_date="2007-03-01",
        v3_ref_start_date="2006-06-01",
        verify_v3_parity=False,
        subperiod_slices=(("2008-06-02", "2008-12-31"), ("2009-01-02", "2009-06-15")),
        crisis_windows={"gfc_2008": ("2008-06-02", "2008-12-31")},
        fixed_timestamp_utc="2026-11-29T00:01:00+00:00",
        allow_repeat=True,
    )
    led_doc = json.loads(ledger_out.read_text(encoding="utf-8"))
    assert sum(int(e["trial_count_added_to_M"]) for e in led_doc["entries"]) == 131


def test_finding2_float_noise_zero_std_guards() -> None:
    """1e-16 float rounding noise on 100%-cash slices must yield 0.0 SR/Sortino and raise/None cleanly."""
    rng = np.random.default_rng(1)
    noise = rng.normal(1e-16, 1e-16, size=200)
    assert compute_sharpe_from_returns(noise) == 0.0
    assert compute_sortino_from_returns(noise) == 0.0
    with pytest.raises(ValueError, match="standard deviation"):
        compute_return_moments_and_daily_sr(noise)
    with pytest.raises(ValueError, match="std"):
        compute_jobson_korkie_memmel_test(noise, rng.normal(0.0, 0.01, size=200))


def test_finding3_omitted_csv_or_row_count_mismatch_rejected(tmp_path: Path) -> None:
    """load_ticker_csv rejects any CSV missing from MANIFEST.json or with wrong row_count."""
    dates = _b_dates("2008-01-02", 20)
    df = _ohlc(dates, np.linspace(100.0, 110.0, 20)).reset_index()
    p = tmp_path / "spy_daily_adj.csv"
    df.to_csv(p, index=False)

    with pytest.raises(ValueError, match="not declared in MANIFEST"):
        load_ticker_csv("SPY", data_dir=tmp_path, series_type="adj", verified_manifest={"files": {}})

    bad_manifest = {"files": {"spy_daily_adj.csv": {"row_count": 999, "sha256": compute_sha256(p)}}}
    with pytest.raises(ValueError, match="row count"):
        load_ticker_csv("SPY", data_dir=tmp_path, series_type="adj", verified_manifest=bad_manifest)


def test_finding4_and_8d_integrity_rejects_adj_open_ohlc_spy_misalign_and_warmup_flatline(tmp_path: Path) -> None:
    """Gate 1B integrity must fail on adj_open error, OHLC inversion, SPY misalignment, and warm-up flatline."""
    # Direct check_adjusted_open_consistency failure
    dates = _b_dates("2008-01-02", 5)
    raw_df, adj_df = _make_raw_and_adj(dates, np.array([100.0, 101.0, 102.0, 103.0, 104.0]))
    adj_bad = adj_df.copy()
    adj_bad.loc[2, "open"] *= 1.05
    chk = check_adjusted_open_consistency(raw_df, adj_bad)
    assert chk["passed"] is False

    # Warm-up 20d flatline inside OOS ticker (LQD bars 140..170, prior to 2008-06-02!) must fail Gate 1B
    data_dir, _ = _write_synthetic_v4_dataset(tmp_path / "flat")
    lqd_adj = pd.read_csv(data_dir / "lqd_daily_adj.csv")
    lqd_raw = pd.read_csv(data_dir / "lqd_daily_raw.csv")
    for col in ("open", "high", "low", "close"):
        lqd_adj.loc[140:170, col] = 100.0
        lqd_raw.loc[140:170, col] = 100.0
    lqd_raw.loc[140:170, "adj_close"] = 100.0
    lqd_adj.to_csv(data_dir / "lqd_daily_adj.csv", index=False)
    lqd_raw.to_csv(data_dir / "lqd_daily_raw.csv", index=False)
    m = json.loads((data_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    m["files"]["lqd_daily_adj.csv"]["sha256"] = compute_sha256(data_dir / "lqd_daily_adj.csv")
    m["files"]["lqd_daily_raw.csv"]["sha256"] = compute_sha256(data_dir / "lqd_daily_raw.csv")
    (data_dir / "MANIFEST.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    integ_flat = run_integrity_check(data_dir, main_start_date="2008-06-02", pre_lehman_start_date="2007-03-01")
    assert integ_flat["all_checks_passed"] is False
    assert integ_flat["tickers"]["LQD"]["no_degenerate_vol"] is False

    # SPY misaligned date inside BIL span must fail Gate 1B
    data_dir2, _ = _write_synthetic_v4_dataset(tmp_path / "spy_bad")
    spy_adj = pd.read_csv(data_dir2 / "spy_daily_adj.csv").drop(index=500).reset_index(drop=True)
    spy_raw = pd.read_csv(data_dir2 / "spy_daily_raw.csv").drop(index=500).reset_index(drop=True)
    spy_adj.to_csv(data_dir2 / "spy_daily_adj.csv", index=False)
    spy_raw.to_csv(data_dir2 / "spy_daily_raw.csv", index=False)
    m2 = json.loads((data_dir2 / "MANIFEST.json").read_text(encoding="utf-8"))
    m2["files"]["spy_daily_adj.csv"]["sha256"] = compute_sha256(data_dir2 / "spy_daily_adj.csv")
    m2["files"]["spy_daily_adj.csv"]["row_count"] = len(spy_adj)
    m2["files"]["spy_daily_raw.csv"]["sha256"] = compute_sha256(data_dir2 / "spy_daily_raw.csv")
    m2["files"]["spy_daily_raw.csv"]["row_count"] = len(spy_raw)
    (data_dir2 / "MANIFEST.json").write_text(json.dumps(m2, indent=2), encoding="utf-8")
    integ_spy = run_integrity_check(data_dir2, main_start_date="2008-06-02", pre_lehman_start_date="2007-03-01")
    assert integ_spy["all_checks_passed"] is False
    assert integ_spy["tickers"]["SPY"]["aligned_over_full_ref_span"] is False


def test_finding7_fail_closed_bools_dates_bracket_and_nan_corr() -> None:
    """Prove Finding #7 fail-closed guards across validation, engine, scorer, and diagnostics."""
    with pytest.raises(ValueError, match="bool"):
        require_finite_float(np.bool_(True), "x")

    # Non-zero-padded date must fail
    bad_date_df = pd.DataFrame(
        {"open": [100.0], "close": [100.0]}, index=pd.Index(["2020-1-5"], name="date")
    )
    with pytest.raises(ValueError, match="zero-padded"):
        normalize_price_df(bad_date_df, "bad")

    # Nullable boolean dtype must fail
    bool_df = pd.DataFrame(
        {"open": pd.Series([True], dtype="boolean"), "close": [100.0]},
        index=pd.Index(["2020-01-05"], name="date"),
    )
    with pytest.raises(ValueError, match="bool"):
        normalize_price_df(bool_df, "bool_df")

    # Boolean target_weights column must fail in portfolio_engine
    dates = _b_dates("2008-05-26", 10)
    prices = {"A": _ohlc(dates, np.linspace(100.0, 109.0, 10)), "BIL": _ohlc(dates, np.linspace(100.0, 101.0, 10))}
    tw_bool = pd.DataFrame({"A": [True] * 10, "BIL": [False] * 10}, index=pd.Index(dates, name="date"))
    with pytest.raises(ValueError, match="bool"):
        run_multi_asset_engine(prices, tw_bool, ("A",), "BIL", dates[2])

    # Missing bracket_status in scorer must fail closed (not default to OK)
    grid_missing_br = [
        {"lookback": l, "vol_window": n, "max_dd": 0.10, "cagr_gap_pp": 0.0}
        for l in (126, 189, 252)
        for n in (20, 40, 60)
    ]
    st = {"late_fill": {"max_dd": 0.10, "cagr_gap_pp": 0.0}, "doubled_cost": {"max_dd": 0.10, "cagr_gap_pp": 0.0}}
    sc = score_basket_gate2("PRIMARY", grid_missing_br, st, {"status": "CLEAR"}, max_dd_limit=0.18)
    assert sc["basket_passed"] is False
    assert sc["c2a_centre_gap_passed"] is False

    # NaN in v3_daily_returns must raise inside compute_combined_portfolio_analytics
    led = pd.DataFrame({"close_equity": np.linspace(1.0, 1.1, 8)}, index=pd.Index(dates[2:], name="date"))
    bad_v3 = pd.Series([0.001, np.nan] + [0.001] * 6, index=led.index)
    ok_spy = pd.Series([0.001] * 8, index=led.index)
    with pytest.raises(ValueError, match="non-finite"):
        compute_combined_portfolio_analytics(led, bad_v3, ok_spy, prices["BIL"])


def test_finding8b_8c_13_extreme_regimes_solver_below_cash_and_day1_peak() -> None:
    """Test all-OFF 100% BIL, 90% crash, short month, BELOW_CASH_MAX_DD, alpha=1 clip, and Day-1 peak."""
    # Short 1-day month + 90% single-asset crash + all-OFF transition
    dates = ["2008-05-29", "2008-05-30", "2008-06-02", "2008-07-01", "2008-08-01", "2008-08-04"]
    prices = {
        "A": _ohlc(dates, [100.0, 100.0, 10.0, 10.0, 10.0, 10.0], opens=[100.0, 100.0, 100.0, 10.0, 10.0, 10.0]),  # 90% intraday crash!
        "B": _ohlc(dates, [100.0] * 6),
        "C": _ohlc(dates, [100.0] * 6),
        "BIL": _ohlc(dates, [100.0, 100.0, 100.0, 100.0, 100.0, 100.0]),
    }
    tw = pd.DataFrame(
        {
            "A": [np.nan, 0.3, 0.0, 0.0, 0.0, 0.0],
            "B": [np.nan, 0.0, 0.0, 0.0, 0.0, 0.0],
            "C": [np.nan, 0.0, 0.0, 0.0, 0.0, 0.0],
            "BIL": [np.nan, 0.7, 1.0, 1.0, 1.0, 1.0],
        },
        index=pd.Index(dates, name="date"),
    )
    led = run_multi_asset_engine(prices, tw, ("A", "B", "C"), "BIL", "2008-06-02", cost_rate=0.0005, fill_delay=1)
    assert float(led.loc["2008-07-01", "open_post_w_BIL"]) == 1.0  # All-OFF 100% BIL
    assert float(led.loc["2008-06-02", "close_equity"]) > 0.70  # Survived 90% crash in A

    # Finding #13: alpha=1.0 never yields negative cash weight & Day-1 peak captures Day-1 drop
    u_df = pd.DataFrame({"A": [1 / 3] * 6, "B": [1 / 3] * 6, "C": [1 / 3] * 6}, index=pd.Index(dates, name="date"))
    scaled_1 = build_scaled_target_weights(u_df, ("A", "B", "C"), "BIL", alpha=1.0)
    assert (scaled_1["BIL"] >= 0.0).all()

    ep_day1 = find_series_episodes(led["close_equity"], start_date="2008-06-02", top_k=1, initial_peak=1.0)
    assert math.isclose(ep_day1[0]["peak_value"], 1.0, abs_tol=1e-12)
    assert ep_day1[0]["depth"] > 0.25

    # Finding #8c: First test endpoint monotonicity violation when cash DD (5%) > risky DD (~1.7%)
    dates_b = _b_dates("2008-01-02", 60)
    bil_dip = np.full(60, 100.0)
    bil_dip[35:45] = 95.0  # 5% cash drawdown
    prices_mono = {
        "A": _ohlc(dates_b, 100.0 * np.cumprod(1.0 + np.linspace(-0.005, 0.005, 60))),
        "B": _ohlc(dates_b, 100.0 * np.cumprod(1.0 + np.linspace(-0.008, 0.004, 60))),
        "C": _ohlc(dates_b, 100.0 * np.cumprod(1.0 + np.linspace(-0.006, 0.003, 60))),
        "BIL": _ohlc(dates_b, bil_dip),
    }
    sig_m = compute_multi_asset_trend_weights(prices_mono, ("A", "B", "C"), "BIL", lookback=5, vol_window=5)
    with pytest.raises(ValueError, match="monotonicity"):
        solve_benchmark(prices_mono, sig_m["unmasked_weights"], ("A", "B", "C"), "BIL", dates_b[20], target_max_dd=0.01)

    # Now give risky assets a 20% drawdown so dd(1) > dd(0) = 5%, testing BELOW_CASH_MAX_DD cleanly
    prices_b = dict(prices_mono)
    for t in ("A", "B", "C"):
        arr = prices_mono[t]["close"].to_numpy(dtype=float).copy()
        arr[35:45] *= 0.80
        prices_b[t] = _ohlc(dates_b, arr)
    sig_b = compute_multi_asset_trend_weights(prices_b, ("A", "B", "C"), "BIL", lookback=5, vol_window=5)
    below = solve_benchmark(prices_b, sig_b["unmasked_weights"], ("A", "B", "C"), "BIL", dates_b[20], target_max_dd=0.01)
    assert below["bracket_status"] == "BELOW_CASH_MAX_DD"
    assert below["alpha"] is None


def test_finding8e_fetch_daily_copy_and_build_local_dataset(tmp_path: Path) -> None:
    """Verify _copy_verified_v3_ticker tamper rejection and build_v4_dataset local CSV assembly."""
    src_data, _ = _write_synthetic_v4_dataset(tmp_path / "src")
    v4_out = tmp_path / "built"
    manifest = build_v4_dataset(
        v3_data_dir=src_data,
        v4_data_dir=v4_out,
        end_date=json.loads((src_data / "MANIFEST.json").read_text(encoding="utf-8"))["locked_end_date"],
        local_csv_dir=src_data,
    )
    assert len(manifest["files"]) == 18
    assert manifest["tickers"]["SPY"]["provenance"] == "copied_verbatim_from_v3_data"

    # Tamper SPY in src_data -> _copy_verified_v3_ticker must raise ValueError
    bad_out = tmp_path / "bad_out"
    bad_out.mkdir()
    v3_m = json.loads((src_data / "MANIFEST.json").read_text(encoding="utf-8"))
    (src_data / "spy_daily_adj.csv").write_bytes((src_data / "spy_daily_adj.csv").read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        _copy_verified_v3_ticker("SPY", src_data, bad_out, v3_m)
