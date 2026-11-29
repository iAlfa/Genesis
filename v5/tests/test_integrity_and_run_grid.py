"""100%-synthetic tests for Gate 1B integrity verifier and Gate 2 run_grid orchestrator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from v5 import generate_integrity_report as gir
from v5 import run_grid


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _synthetic_ohlcv_csv(
    dates: list[str],
    seed: int,
    include_raw: bool = True,
    vol_scale: float = 0.01,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(dates)
    rets = rng.normal(0.0003, vol_scale, size=n)
    closes = np.empty(n, dtype=float)
    opens = np.empty(n, dtype=float)
    px = 100.0
    for i in range(n):
        ov = 0.4 * rets[i]
        intra = (1.0 + rets[i]) / (1.0 + ov) - 1.0
        opens[i] = px * (1.0 + ov)
        closes[i] = opens[i] * (1.0 + intra)
        px = closes[i]
    hi = np.maximum(opens, closes) * 1.003
    lo = np.minimum(opens, closes) * 0.997
    data: dict[str, Any] = {
        "date": dates,
        "open": opens,
        "high": hi,
        "low": lo,
        "close": closes,
        "volume": np.full(n, 50000.0),
    }
    if include_raw:
        data["raw_open"] = opens * 0.9
        data["raw_high"] = hi * 0.9
        data["raw_low"] = lo * 0.9
        data["raw_close"] = closes * 0.9
        data["div_cash"] = np.zeros(n, dtype=float)
        data["split_factor"] = np.ones(n, dtype=float)
    return pd.DataFrame(data)


def _build_synthetic_data_bundle(tmp_path: Path) -> tuple[Path, str, str]:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # Synthetic dates matching MAIN active bounds without any real CSVs
    main_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2007-05-30", "2026-11-27")]
    sgov_dates = [d for d in main_dates if d >= "2020-06-01"]
    ucits_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2019-02-20", "2026-11-27")]
    pre_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("1962-01-02", "2007-12-31")]

    # Ensure exact anchor dates appear if business day filter shifts boundary
    assert "2007-09-04" in main_dates
    assert "2019-06-03" in ucits_dates

    written_files: list[Path] = []

    for idx, t in enumerate(("SPY", "IEF", "GLD", "BIL", "SHY")):
        df = _synthetic_ohlcv_csv(
            main_dates,
            seed=100 + idx,
            include_raw=True,
            vol_scale=0.0004 if t in ("BIL", "SHY") else 0.011,
        )
        p = data_dir / f"{t.lower()}_daily_adj.csv"
        df.to_csv(p, index=False)
        written_files.append(p)

    sgov_df = _synthetic_ohlcv_csv(sgov_dates, seed=200, include_raw=True, vol_scale=0.0004)
    sgov_p = data_dir / "sgov_daily_adj.csv"
    sgov_df.to_csv(sgov_p, index=False)
    written_files.append(sgov_p)

    for idx, t in enumerate(("CSPX.L", "IDTM.L", "IGLN.L", "IB01.L")):
        df = _synthetic_ohlcv_csv(
            ucits_dates,
            seed=300 + idx,
            include_raw=False,
            vol_scale=0.0004 if t == "IB01.L" else 0.010,
        )
        safe = t.lower().replace(".", "_")
        p = data_dir / f"{safe}_daily_adj.csv"
        df.to_csv(p, index=False)
        written_files.append(p)

    # Synthetic Pre-ETF series (strictly pre-2008)
    rng_pre = np.random.default_rng(400)
    kf_df = pd.DataFrame(
        {
            "date": pre_dates,
            "mkt_rf_pct": rng_pre.normal(0.03, 0.9, size=len(pre_dates)),
            "rf_pct": np.full(len(pre_dates), 0.015),
        }
    )
    kf_df["eq_total_return"] = (kf_df["mkt_rf_pct"] + kf_df["rf_pct"]) / 100.0
    dgs_df = pd.DataFrame(
        {
            "date": pre_dates,
            "dgs10_pct": np.clip(6.0 + np.cumsum(rng_pre.normal(0.0, 0.03, size=len(pre_dates))), 1.0, 15.0),
        }
    )
    dtb_df = pd.DataFrame({"date": pre_dates, "dtb3_pct": np.full(len(pre_dates), 4.5)})
    for fname, df in (("kf_daily_factors.csv", kf_df), ("fred_dgs10.csv", dgs_df), ("fred_dtb3.csv", dtb_df)):
        p = data_dir / fname
        df.to_csv(p, index=False)
        written_files.append(p)

    # Synthetic ref_spy and ref_shy copies
    ref_spy = data_dir / "ref_spy_daily_adj.csv"
    ref_shy = data_dir / "ref_shy_daily_adj.csv"
    _synthetic_ohlcv_csv(main_dates, seed=500, include_raw=False).to_csv(ref_spy, index=False)
    _synthetic_ohlcv_csv(main_dates, seed=501, include_raw=False, vol_scale=0.0005).to_csv(ref_shy, index=False)
    written_files.extend([ref_spy, ref_shy])

    parity_json = {
        "schema_version": "1.0",
        "tickers": {
            t: {"return_diff_p99_bps": 0.42, "return_diff_max_bps": 1.1}
            for t in ("SPY", "IEF", "GLD", "BIL", "SHY", "SGOV")
        },
    }
    ucits_align_json = {
        "schema_version": "1.0",
        "currencies": {t: "USD" for t in ("CSPX.L", "IDTM.L", "IGLN.L", "IB01.L")},
        "dividend_events_count": {t: 0 for t in ("CSPX.L", "IDTM.L", "IGLN.L", "IB01.L")},
        "dropped_vs_xlon": [],
    }
    parity_p = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    ucits_p = data_dir / "ucits_alignment_summary.json"
    parity_p.write_text(json.dumps(parity_json, indent=2), encoding="utf-8")
    ucits_p.write_text(json.dumps(ucits_align_json, indent=2), encoding="utf-8")

    manifest_files = {}
    for p in written_files:
        df_r = pd.read_csv(p)
        manifest_files[p.name] = {
            "sha256": _sha256_file(p),
            "row_count": len(df_r),
            "first_date": str(df_r["date"].iloc[0]),
            "last_date": str(df_r["date"].iloc[-1]),
        }
    manifest = {
        "schema_version": "1.0",
        "files": manifest_files,
        "metadata_files": {
            parity_p.name: {"sha256": _sha256_file(parity_p)},
            ucits_p.name: {"sha256": _sha256_file(ucits_p)},
        },
    }
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return data_dir, _sha256_file(ref_spy), _sha256_file(ref_shy)


def test_integrity_report_passes_on_valid_synthetic_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_data_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    out = tmp_path / "integrity_metrics.json"
    rep = gir.verify_and_generate_report(data_dir, out, enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is True


def test_integrity_report_detects_manifest_tamper_and_flatline_and_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_data_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)

    # Corrupt parity JSON AND re-hash metadata so parity failure isolates cleanly
    parity_p = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    pj = json.loads(parity_p.read_text(encoding="utf-8"))
    pj["tickers"]["SPY"]["return_diff_p99_bps"] = 9.5
    parity_p.write_text(json.dumps(pj, indent=2), encoding="utf-8")
    manifest = json.loads((data_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    manifest["metadata_files"]["tiingo_vs_yahoo_parity_summary.json"]["sha256"] = _sha256_file(parity_p)

    # Inject a 25-day flatline window in SPY and re-hash SPY cleanly
    spy_p = data_dir / "spy_daily_adj.csv"
    spy_df = pd.read_csv(spy_p)
    spy_df.loc[10:40, "open"] = 123.45
    spy_df.loc[10:40, "high"] = 123.45
    spy_df.loc[10:40, "low"] = 123.45
    spy_df.loc[10:40, "close"] = 123.45
    spy_df.loc[10:40, "raw_open"] = 100.0
    spy_df.loc[10:40, "raw_close"] = 100.0
    spy_df.to_csv(spy_p, index=False)
    manifest["files"]["spy_daily_adj.csv"]["sha256"] = _sha256_file(spy_p)
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Tamper a UCITS currency check
    ucits_p = data_dir / "ucits_alignment_summary.json"
    uj = json.loads(ucits_p.read_text(encoding="utf-8"))
    uj["currencies"]["IGLN.L"] = "GBp"
    ucits_p.write_text(json.dumps(uj, indent=2), encoding="utf-8")

    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity_metrics.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is False
    assert rep["checks"]["tiingo_vs_yahoo_parity"]["passed"] is False
    assert rep["checks"]["zero_flatline_20d_windows"]["passed"] is False
    assert rep["checks"]["ucits_alignment_and_calendar"]["passed"] is False
    assert rep["checks"]["manifest_integrity"]["passed"] is False


def test_run_grid_end_to_end_on_synthetic_data_and_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_data_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    integrity_path = tmp_path / "integrity_metrics.json"
    gir.verify_and_generate_report(data_dir, integrity_path, enforce_xnys_calendar=False)

    # Stub v3 reference against synthetic dates (no real v3 data loaded in unit tests)
    ref_spy_df = pd.read_csv(data_dir / "ref_spy_daily_adj.csv")
    synth_dates = [str(d) for d in ref_spy_df["date"]]
    ov_dates = [d for d in synth_dates if "2007-09-04" <= d <= "2026-11-05"]
    idx = pd.Index(ov_dates, name="date")
    synth_eq = pd.Series(np.linspace(1.0, 2.2, len(ov_dates)), index=idx, name="v3_close_equity")
    synth_ret = synth_eq.pct_change().fillna(0.0)
    synth_cash = pd.Series(np.full(len(ov_dates), 0.0001), index=idx, name="shy_close")

    def _mock_v3(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "cagr": 0.071557926707,
            "max_dd": 0.143759499947,
            "annualized_turnover": 0.90,
            "close_equity": synth_eq,
            "daily_returns": synth_ret,
            "cash_returns": synth_cash,
        }

    monkeypatch.setattr(run_grid, "run_v3_spy_reference", _mock_v3)

    ledger_path = tmp_path / "TRIAL_LEDGER.json"
    seed_ledger = {
        "schema_version": "1.0",
        "entries": [{"generation": "v4", "trial_count_added_to_M": 113}],
    }
    ledger_path.write_text(json.dumps(seed_ledger), encoding="utf-8")

    results_dir = tmp_path / "results"
    summary = run_grid.run_all(
        data_dir=data_dir,
        results_dir=results_dir,
        integrity_path=integrity_path,
        ledger_path=ledger_path,
        allow_repeat=False,
    )
    assert summary["cumulative_M"] == 122
    assert (results_dir / "v5_grid_metrics.json").is_file()
    assert (results_dir / "v5_baseline_report.md").is_file()

    # Refuses accidental silent overwrite
    with pytest.raises(FileExistsError):
        run_grid.run_all(
            data_dir=data_dir,
            results_dir=results_dir,
            integrity_path=integrity_path,
            ledger_path=ledger_path,
            allow_repeat=False,
        )

    # allow_repeat succeeds cleanly without crashing on already-present v5 entry
    summary_rep = run_grid.run_all(
        data_dir=data_dir,
        results_dir=results_dir,
        integrity_path=integrity_path,
        ledger_path=ledger_path,
        allow_repeat=True,
    )
    assert summary_rep["cumulative_M"] == 122

    # Stale integrity manifest_sha256 must fail closed even with allow_repeat=True
    integ_data = json.loads(integrity_path.read_text(encoding="utf-8"))
    integ_data["manifest_sha256"] = "0" * 64
    integrity_path.write_text(json.dumps(integ_data, indent=2), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Stale"):
        run_grid.run_all(
            data_dir=data_dir,
            results_dir=results_dir,
            integrity_path=integrity_path,
            ledger_path=ledger_path,
            allow_repeat=True,
        )


def test_integrity_report_rejects_nan_raw_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_data_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)

    spy_p = data_dir / "spy_daily_adj.csv"
    spy_df = pd.read_csv(spy_p)
    spy_df.loc[5, "raw_open"] = np.nan
    spy_df.to_csv(spy_p, index=False)
    manifest = json.loads((data_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    manifest["files"]["spy_daily_adj.csv"]["sha256"] = _sha256_file(spy_p)
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity_metrics.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is False
    assert rep["checks"]["ohlc_sanity_and_adj_ratio"]["passed"] is False
