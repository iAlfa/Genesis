"""Synthetic tests for v10/fetch_data.py, generate_integrity_report.py, and run_grid.py (TDD RED phase)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from v10 import fetch_data, run_grid
from v10 import generate_integrity_report as gir
from v10.data_loader import ticker_to_filename
from v10.tests.conftest import make_business_dates
from v10.validation import sha256_file


def _synth_tiingo_df(dates: list[str], seed: int, vol: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r = np.clip(0.00025 + rng.normal(0.0, vol, size=len(dates)), -0.15, 0.15)
    r[0] = 0.0
    c = 100.0 * np.cumprod(1.0 + r)
    o = c * (1.0 + rng.normal(0.0, 0.001, size=len(dates)))
    h = np.maximum(o, c) * 1.004
    lo = np.minimum(o, c) * 0.996
    return pd.DataFrame(
        {
            "date": dates,
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": np.full(len(dates), 250000.0),
            "raw_open": o * 0.8,
            "raw_high": h * 0.8,
            "raw_low": lo * 0.8,
            "raw_close": c * 0.8,
            "div_cash": np.zeros(len(dates)),
            "split_factor": np.ones(len(dates)),
        }
    )


def _build_synthetic_v10_bundle(tmp_path: Path) -> tuple[Path, str, str]:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    main_dates = make_business_dates("2007-04-11", 720)
    sgov_dates = main_dates[460:]
    ucits_dates = make_business_dates("2019-02-20", 380)

    all_25 = fetch_data.PRIMARY_TICKERS + fetch_data.OOS_V10_TICKERS + (fetch_data.CASH_TICKER,)
    written: list[Path] = []
    for i, t in enumerate(all_25):
        vol = 0.0005 if t == fetch_data.CASH_TICKER else 0.008 + 0.002 * (i % 4)
        p = data_dir / ticker_to_filename(t)
        _synth_tiingo_df(main_dates, 100 + i, vol).to_csv(p, index=False)
        written.append(p)

    sgov_p = data_dir / "sgov_daily_adj.csv"
    _synth_tiingo_df(sgov_dates, 300, 0.0004).to_csv(sgov_p, index=False)
    written.append(sgov_p)

    for i, ut in enumerate(fetch_data.UCITS_ALL_TICKERS):
        vol = 0.0004 if ut == fetch_data.UCITS_CASH_TICKER else 0.009 + 0.002 * (i % 3)
        p = data_dir / ticker_to_filename(ut)
        _synth_tiingo_df(ucits_dates, 500 + i, vol)[["date", "open", "high", "low", "close", "volume", "div_cash", "split_factor"]].to_csv(p, index=False)
        written.append(p)

    ref_spy, ref_shy = data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv"
    _synth_tiingo_df(main_dates, 400, 0.011)[["date", "open", "high", "low", "close", "volume"]].to_csv(ref_spy, index=False)
    _synth_tiingo_df(main_dates, 401, 0.0005)[["date", "open", "high", "low", "close", "volume"]].to_csv(ref_shy, index=False)
    written.extend([ref_spy, ref_shy])

    parity = {
        "schema_version": "1.0",
        "tickers": {
            t: {
                "return_diff_p50_bps": 0.001,
                "return_diff_p95_bps": 0.15,
                "return_diff_p99_bps": 1.20,
                "common_rows": len(sgov_dates) if t == fetch_data.SGOV_TICKER else len(main_dates),
            }
            for t in all_25 + (fetch_data.SGOV_TICKER,)
        },
    }
    pp = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    pp.write_text(json.dumps(parity, indent=2), encoding="utf-8")

    ucits_meta = {
        "schema_version": "1.0",
        "tickers": {
            ut: {"currency": "USD", "dividend_events": 0, "row_count": len(ucits_dates), "first_date": ucits_dates[0], "last_date": ucits_dates[-1]}
            for ut in fetch_data.UCITS_ALL_TICKERS
        },
    }
    up = data_dir / "ucits_mirror_summary.json"
    up.write_text(json.dumps(ucits_meta, indent=2), encoding="utf-8")

    files_meta: dict[str, Any] = {}
    for p in written:
        df_r = pd.read_csv(p)
        files_meta[p.name] = {
            "sha256": sha256_file(p),
            "row_count": len(df_r),
            "first_date": str(df_r["date"].iloc[0]),
            "last_date": str(df_r["date"].iloc[-1]),
        }
    manifest = {
        "schema_version": "1.0",
        "files": files_meta,
        "metadata_files": {pp.name: {"sha256": sha256_file(pp)}, up.name: {"sha256": sha256_file(up)}},
    }
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return data_dir, sha256_file(ref_spy), sha256_file(ref_shy)


def test_fetch_data_guards_and_zero_overlap_vs_v1_to_v9_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger_raw = json.loads(Path("v10/TRIAL_LEDGER.json").read_text(encoding="utf-8"))
    spent: set[str] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, str):
            spent.add(obj)
        elif isinstance(obj, list):
            for x in obj:
                _walk(x)
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)

    for entry in ledger_raw["entries"]:
        if entry.get("generation") != "v10":
            _walk(entry.get("markets"))

    assert len(set(fetch_data.PRIMARY_TICKERS) & set(fetch_data.OOS_V10_TICKERS)) == 0
    assert len(spent & set(fetch_data.OOS_V10_TICKERS)) == 0, f"Spent tickers leaked into OOS_V10: {spent & set(fetch_data.OOS_V10_TICKERS)}"
    assert len(fetch_data.PRIMARY_TICKERS) == 12
    assert len(fetch_data.OOS_V10_TICKERS) == 12
    assert len(fetch_data.UCITS_ALL_TICKERS) == 12

    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    with pytest.raises(OSError, match="TIINGO_API_KEY"):
        fetch_data.fetch_all_v10_data(tmp_path / "d", tmp_path / "v3")


def test_integrity_passes_and_rejects_parity_ucits_div_and_nan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v10_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)

    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is True

    p_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    pj = json.loads(p_path.read_text(encoding="utf-8"))
    pj["tickers"]["EWU"]["return_diff_p95_bps"] = 6.2
    pj["tickers"]["EWT"]["return_diff_p99_bps"] = float("nan")
    pj["tickers"]["SPY"]["common_rows"] = 40
    p_path.write_text(json.dumps(pj, allow_nan=True), encoding="utf-8")

    u_path = data_dir / "ucits_mirror_summary.json"
    uj = json.loads(u_path.read_text(encoding="utf-8"))
    uj["tickers"]["CSPX.L"]["dividend_events"] = False
    u_path.write_text(json.dumps(uj), encoding="utf-8")

    iwda_p = data_dir / ticker_to_filename("IWDA.L")
    iwda_df = pd.read_csv(iwda_p)
    iwda_df.loc[5, "div_cash"] = -0.10
    iwda_df.to_csv(iwda_p, index=False)
    mp = data_dir / "MANIFEST.json"
    mj = json.loads(mp.read_text(encoding="utf-8"))
    mj["files"][iwda_p.name]["sha256"] = sha256_file(iwda_p)
    mj["metadata_files"][p_path.name]["sha256"] = sha256_file(p_path)
    mj["metadata_files"][u_path.name]["sha256"] = sha256_file(u_path)
    mp.write_text(json.dumps(mj, indent=2), encoding="utf-8")

    integ_out = tmp_path / "integrity_bad.json"
    rep2 = gir.verify_and_generate_report(data_dir, integ_out, enforce_xnys_calendar=False)
    assert rep2["all_checks_passed"] is False
    assert rep2["checks"]["tiingo_vs_yahoo_parity"]["passed"] is False
    assert rep2["checks"]["ucits_mirror_integrity"]["passed"] is False
    assert "NaN" not in integ_out.read_text(encoding="utf-8")


def test_run_grid_e2e_synthetic_and_trial_ledger_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v10_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    monkeypatch.setattr(run_grid, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(run_grid, "FROZEN_V3_SHY_SHA256", shy_sha)
    integ_p = tmp_path / "integrity.json"
    rep = gir.verify_and_generate_report(data_dir, integ_p, enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is True

    real_ledger = json.loads(Path("v10/TRIAL_LEDGER.json").read_text(encoding="utf-8"))
    real_ledger["entries"] = [e for e in real_ledger["entries"] if e.get("generation") != "v10"]
    ledger_p = tmp_path / "TRIAL_LEDGER.json"
    ledger_p.write_text(json.dumps(real_ledger, indent=2), encoding="utf-8")

    ref_df = pd.read_csv(data_dir / "ref_spy_daily_adj.csv")
    active_end = str(ref_df["date"].iloc[-1])
    ucits_df = pd.read_csv(data_dir / ticker_to_filename("CSPX.L"))
    ucits_active_start = str(ucits_df["date"].iloc[265])
    ucits_active_end = str(ucits_df["date"].iloc[-1])

    out = run_grid.run_v10_gate2(
        data_dir=data_dir,
        integrity_path=integ_p,
        results_dir=tmp_path / "results",
        ledger_path=ledger_p,
        active_start="2008-05-01",
        active_end=active_end,
        ucits_active_start=ucits_active_start,
        ucits_active_end=ucits_active_end,
    )
    assert len(out["primary_grid"]) == 9
    assert "c6_oos_v10" in out
    assert "V10_D7_ucits_mirror" in out["diagnostics"]
    assert "V10_D3_ablations" in out["diagnostics"]
    metrics_txt = (tmp_path / "results" / "v10_grid_metrics.json").read_text(encoding="utf-8")
    assert "NaN" not in metrics_txt and "Infinity" not in metrics_txt
    assert (tmp_path / "results" / "v10_baseline_report.md").is_file()

    upd = json.loads(ledger_p.read_text(encoding="utf-8"))
    assert sum(int(e["trial_count_added_to_M"]) for e in upd["entries"]) == 172
    assert upd["entries"][-1]["generation"] == "v10"

    with pytest.raises(ValueError, match="already contains a v10 entry"):
        run_grid.run_v10_gate2(
            data_dir=data_dir,
            integrity_path=integ_p,
            results_dir=tmp_path / "results",
            ledger_path=ledger_p,
            active_start="2008-05-01",
            active_end=active_end,
            ucits_active_start=ucits_active_start,
            ucits_active_end=ucits_active_end,
        )
