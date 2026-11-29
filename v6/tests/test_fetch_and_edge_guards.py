"""100%-synthetic tests for fetch_data, fill_delay=2, benchmark fail-closed, C5 DD, & integrity guards."""

from __future__ import annotations

import io
import json
import math
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from v6 import fetch_data, run_grid
from v6 import generate_integrity_report as gir
from v6.benchmark import solve_benchmark
from v6.portfolio_engine import run_engine
from v6.scorer import score_v6_gate2
from v6.tests.conftest import (
    make_business_dates,
    make_synthetic_ohlcv,
)
from v6.tests.test_integrity_and_run_grid import _build_synthetic_v6_bundle
from v6.validation import sha256_file


def test_benchmark_max_iter_reached_and_below_cash_fail_closed() -> None:
    dates = make_business_dates("2020-01-02", 40)
    closes_r = [100.0 * (0.985**i if 10 <= i <= 20 else 1.002**i) for i in range(40)]
    closes_c = [100.0 * (0.999 if i == 15 else 1.0002) ** i for i in range(40)]
    risky = {"SPY": make_synthetic_ohlcv(dates, closes_r)}
    cash = make_synthetic_ohlcv(dates, closes_c)

    # max_iter=1 with impossible tight tol must fail closed (bracket_ok=False)
    res_max = solve_benchmark(
        risky_frames=risky,
        cash_df=cash,
        base_weights={"SPY": 1.0},
        target_max_dd=0.08,
        start_date=dates[5],
        tol=1e-9,
        max_iter=1,
    )
    assert res_max["bracket_status"] == "MAX_ITER_REACHED"
    assert res_max["bracket_ok"] is False
    assert math.isfinite(res_max["dd_match_err"])

    # target_max_dd strictly below cash drawdown must return BELOW_CASH_MAX_DD and bracket_ok=False
    res_below = solve_benchmark(
        risky_frames=risky,
        cash_df=cash,
        base_weights={"SPY": 1.0},
        target_max_dd=0.0,
        start_date=dates[5],
        tol=1e-6,
    )
    if res_below["dd_at_0"] > 1e-6:
        assert res_below["bracket_status"] == "BELOW_CASH_MAX_DD"
        assert res_below["bracket_ok"] is False


def test_engine_fill_delay_two_and_cash_ticker_collision() -> None:
    dates = make_business_dates("2020-01-02", 8)
    risky_df = make_synthetic_ohlcv(dates, [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0])
    cash_df = make_synthetic_ohlcv(dates, [100.0] * 8)
    tw = pd.DataFrame(
        {
            "SPY": [0.20, 0.30, 0.40, 0.80, 0.80, 0.80, 0.80, 0.80],
            "BIL": [0.80, 0.70, 0.60, 0.20, 0.20, 0.20, 0.20, 0.20],
        },
        index=pd.Index(dates, name="date"),
    )

    # fill_delay=2 requires start_date idx >= 2
    with pytest.raises(ValueError, match="fill_delay"):
        run_engine({"SPY": risky_df}, cash_df, tw, start_date=dates[1], fill_delay=2)

    # cash_ticker colliding with risky_frames must fail closed
    with pytest.raises(ValueError, match="cash_ticker"):
        run_engine({"BIL": risky_df}, cash_df, tw.rename(columns={"SPY": "X"}), start_date=dates[2], cash_ticker="BIL")

    # On trade date idx=2 with fill_delay=2, signal date must be idx=0 (weight 0.20),
    # and jump to 0.80 on idx=3 must execute on idx=5!
    res = run_engine(
        {"SPY": risky_df},
        cash_df,
        tw,
        start_date=dates[2],
        rebalance_mode="daily_center_buffer",
        rebalance_buffer=0.05,
        cost_rate=0.0,
        fill_delay=2,
    )
    led = res["ledger"]
    assert led.loc[dates[2], "signal_date"] == dates[0]
    assert led.loc[dates[2], "open_post_w_SPY"] == pytest.approx(0.20, abs=1e-12)
    assert led.loc[dates[4], "signal_date"] == dates[2]
    assert led.loc[dates[4], "open_post_w_SPY"] == pytest.approx(0.40, abs=1e-12)
    assert led.loc[dates[5], "signal_date"] == dates[3]
    assert led.loc[dates[5], "open_post_w_SPY"] == pytest.approx(0.80, abs=1e-12)


def test_scorer_c5_fails_when_v6_dd_not_strictly_below_static() -> None:
    grid = [
        {
            "variant_id": f"v{i}",
            "is_center": i == 4,
            "max_dd": 0.135,
            "cagr_gap_pp": -0.25,
            "bracket_ok": True,
            "rebalances_per_yr": 7.0,
            "annualized_turnover": 1.30,
        }
        for i in range(9)
    ]
    stress = {"bracket_ok": True, "max_dd": 0.140, "cagr_gap_pp": 0.10}
    oos = {"bracket_ok": True, "max_dd": 0.145, "cagr_gap_pp": -0.30, "excess_sr": 0.45}
    tw = {"main_own": "CLEAR", "main_static": "CLEAR", "oos_own": "CLEAR", "oos_static": "CLEAR"}

    # Equal drawdown fails strict v6_max_dd < static_max_dd - SCORER_EPS
    ev = score_v6_gate2(
        grid,
        stress,
        stress,
        {"v6_max_dd": 0.30, "static_max_dd": 0.30, "v6_excess_sr": 0.40},
        oos,
        tw,
    )
    assert ev["gates"]["C5_pre_etf_oos"]["passed"] is False
    assert ev["all_gates_passed"] is False


def test_integrity_rejects_omitted_manifest_entry_and_nan_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v6_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)

    # 1. Omit fred_dgs10.csv and parity metadata from MANIFEST.json -> must fail manifest_integrity
    m_path = data_dir / "MANIFEST.json"
    m = json.loads(m_path.read_text(encoding="utf-8"))
    m["files"].pop("fred_dgs10.csv")
    m["metadata_files"].pop("tiingo_vs_yahoo_parity_summary.json")
    m_path.write_text(json.dumps(m, indent=2), encoding="utf-8")

    # 2. Inject NaN parity on VEA -> must fail tiingo_vs_yahoo_parity
    p_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    p_json = json.loads(p_path.read_text(encoding="utf-8"))
    p_json["tickers"]["VEA"]["return_diff_p99_bps"] = float("nan")
    p_path.write_text(json.dumps(p_json, allow_nan=True), encoding="utf-8")

    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is False
    assert rep["checks"]["manifest_integrity"]["passed"] is False
    assert rep["checks"]["tiingo_vs_yahoo_parity"]["passed"] is False


def test_run_grid_rejects_wrong_prior_ledger_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v6_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    integ_p = tmp_path / "integrity.json"
    gir.verify_and_generate_report(data_dir, integ_p, enforce_xnys_calendar=False)

    bad_ledger = tmp_path / "TRIAL_LEDGER.json"
    bad_ledger.write_text(json.dumps({"entries": [{"generation": "v5", "trial_count_added_to_M": 99}]}), encoding="utf-8")
    res_dir = tmp_path / "results"
    with pytest.raises(RuntimeError, match="Expected prior cumulative M=122"):
        run_grid.run_all(data_dir, res_dir, integ_p, bad_ledger, allow_repeat=False)
    assert not (res_dir / "v6_grid_metrics.json").exists()


def test_fetch_data_guards_parity_kf_parser_and_empty_yahoo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Missing TIINGO_API_KEY fails closed immediately
    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    with pytest.raises(OSError, match="TIINGO_API_KEY"):
        fetch_data.fetch_all_v6_data(tmp_path / "data", tmp_path / "v3_data")

    # 2. _compute_tiingo_yahoo_parity exact return diff & dividend events
    dates = make_business_dates("2020-01-02", 30)
    closes = np.linspace(100.0, 110.0, 30)
    t_df = pd.DataFrame({"date": dates, "close": closes, "div_cash": np.where(np.arange(30) == 10, 0.5, 0.0)})
    y_closes = closes.copy()
    y_closes[15] *= 1.0002  # +2 bps shock on day 15
    y_df = pd.DataFrame({"date": dates, "close": y_closes, "div_cash": np.zeros(30)})
    parity = fetch_data._compute_tiingo_yahoo_parity(t_df, y_df, "TEST")
    assert parity["common_rows"] == 30
    assert parity["return_diff_max_bps"] == pytest.approx(2.0, abs=0.05)
    assert parity["tiingo_only_dividend_dates"] == [dates[10]]

    # 3. _fetch_ken_french_daily parses synthetic ZIP CSV cleanly
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        lines = ["Header line", ",Mkt-RF,SMB,HML,RF"]
        for d in pd.bdate_range("1962-01-02", "2007-12-31"):
            lines.append(f"{d.strftime('%Y%m%d')}, 0.05, 0.01, -0.02, 0.02")
        zf.writestr("kf.csv", "\n".join(lines))
    zip_bytes = buf.getvalue()

    class _FakeResp:
        content = zip_bytes

        def raise_for_status(self) -> None:
            return None

    class _FakeSession:
        def get(self, *_args: Any, **_kwargs: Any) -> _FakeResp:
            return _FakeResp()

    kf_df = fetch_data._fetch_ken_french_daily(_FakeSession())  # type: ignore[arg-type]
    assert len(kf_df) > 10000
    assert float(kf_df["eq_total_return"].iloc[0]) == pytest.approx(0.0007, abs=1e-12)

    # 4. _fetch_yahoo_history rejects all-NaN OHLC rows after filtering
    class _BadTicker:
        def __init__(self) -> None:
            self.fast_info = {"currency": "USD"}

        def history(self, **_kwargs: Any) -> pd.DataFrame:
            idx = pd.to_datetime(["2020-01-02", "2020-01-03"])
            return pd.DataFrame(
                {"Open": [np.nan, -1.0], "High": [1.0, 1.0], "Low": [1.0, 1.0], "Close": [1.0, 1.0], "Volume": [10.0, 10.0]},
                index=idx,
            )

    monkeypatch.setattr(fetch_data.yf, "Ticker", lambda _t: _BadTicker())
    monkeypatch.setattr(fetch_data.time, "sleep", lambda _s: None)
    with pytest.raises(RuntimeError, match="zero valid OHLC rows"):
        fetch_data._fetch_yahoo_history("FAKE", "2020-01-01", "2020-01-10", "2020-01-09", retries=1)

    # 5. Non-USD UCITS rejected & bad v3 ref SHA rejected before copy
    monkeypatch.setenv("TIINGO_API_KEY", "dummy-synthetic-key")
    valid_ohlcv = pd.DataFrame(
        {
            "date": make_business_dates("2007-05-30", 5),
            "open": [100.0] * 5,
            "high": [101.0] * 5,
            "low": [99.0] * 5,
            "close": [100.5] * 5,
            "volume": [1000.0] * 5,
            "raw_open": [100.0] * 5,
            "raw_high": [101.0] * 5,
            "raw_low": [99.0] * 5,
            "raw_close": [100.5] * 5,
            "div_cash": [0.0] * 5,
            "split_factor": [1.0] * 5,
        }
    )
    monkeypatch.setattr(fetch_data, "_fetch_tiingo_eod", lambda *_a, **_kw: valid_ohlcv.copy())
    monkeypatch.setattr(fetch_data, "_compute_tiingo_yahoo_parity", lambda *_a, **_kw: {"return_diff_p99_bps": 0.1})
    monkeypatch.setattr(fetch_data, "_fetch_yahoo_history", lambda t, *_a, **_kw: (valid_ohlcv.copy(), "GBp" if t == "CSPX.L" else "USD"))
    with pytest.raises(ValueError, match="expected 'USD'"):
        fetch_data.fetch_all_v6_data(tmp_path / "d_gbp", tmp_path / "v3_none")

    monkeypatch.setattr(fetch_data, "_fetch_yahoo_history", lambda *_a, **_kw: (valid_ohlcv.copy(), "USD"))
    monkeypatch.setattr(fetch_data, "_fetch_fred_series", lambda *_a, **_kw: pd.DataFrame({"date": ["1962-01-02"], "v": [4.0]}))
    monkeypatch.setattr(fetch_data, "_fetch_ken_french_daily", lambda *_a, **_kw: pd.DataFrame({"date": ["1962-01-02"], "eq_total_return": [0.001]}))
    fake_v3 = tmp_path / "fake_v3"
    fake_v3.mkdir()
    (fake_v3 / "spy_daily_adj.csv").write_text("date,close\n2007-01-02,100\n", encoding="utf-8")
    (fake_v3 / "shy_daily_adj.csv").write_text("date,close\n2007-01-02,100\n", encoding="utf-8")
    out_bad = tmp_path / "d_badv3"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch_data.fetch_all_v6_data(out_bad, fake_v3)
    assert not (out_bad / "ref_spy_daily_adj.csv").exists()
    assert sha256_file(fake_v3 / "spy_daily_adj.csv") != fetch_data.FROZEN_V3_SPY_SHA256
