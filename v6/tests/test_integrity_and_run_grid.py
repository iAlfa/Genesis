"""100%-synthetic TDD tests for Genesis v6 Gate 1B integrity verifier and Gate 2 run_grid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from v6 import generate_integrity_report as gir
from v6 import run_grid
from v6.validation import sha256_file


def _synth_ohlcv_df(dates: list[str], seed: int, include_raw: bool = True, vol_scale: float = 0.01) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(dates)
    rets = rng.normal(0.0003, vol_scale, size=n)
    closes, opens = np.empty(n, dtype=float), np.empty(n, dtype=float)
    px = 100.0
    for i in range(n):
        ov = 0.4 * rets[i]
        intra = (1.0 + rets[i]) / (1.0 + ov) - 1.0
        opens[i] = px * (1.0 + ov)
        closes[i] = opens[i] * (1.0 + intra)
        px = closes[i]
    hi, lo = np.maximum(opens, closes) * 1.003, np.minimum(opens, closes) * 0.997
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


def _build_synthetic_v6_bundle(tmp_path: Path) -> tuple[Path, str, str]:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    main_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2007-05-30", "2026-11-27")]
    oos_dates = [d for d in main_dates if d >= "2007-07-26"]
    sgov_dates = [d for d in main_dates if d >= "2020-06-01"]
    ucits_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2019-02-20", "2026-11-27")]
    pre_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("1962-01-02", "2007-12-31")]

    written: list[Path] = []
    for i, t in enumerate(("SPY", "IEF", "GLD", "BIL", "SHY")):
        p = data_dir / f"{t.lower()}_daily_adj.csv"
        _synth_ohlcv_df(main_dates, 100 + i, True, 0.0004 if t in ("BIL", "SHY") else 0.011).to_csv(p, index=False)
        written.append(p)

    for i, t in enumerate(("VEA", "TIP", "IAU")):
        p = data_dir / f"{t.lower()}_daily_adj.csv"
        _synth_ohlcv_df(oos_dates, 150 + i, True, 0.005 if t == "TIP" else 0.011).to_csv(p, index=False)
        written.append(p)

    sgov_p = data_dir / "sgov_daily_adj.csv"
    _synth_ohlcv_df(sgov_dates, 200, True, 0.0004).to_csv(sgov_p, index=False)
    written.append(sgov_p)

    for i, t in enumerate(("CSPX.L", "CBU0.L", "IGLN.L", "IB01.L")):
        safe = t.lower().replace(".", "_")
        p = data_dir / f"{safe}_daily_adj.csv"
        _synth_ohlcv_df(ucits_dates, 300 + i, False, 0.0004 if t == "IB01.L" else 0.010).to_csv(p, index=False)
        written.append(p)

    rng_pre = np.random.default_rng(400)
    kf_df = pd.DataFrame({"date": pre_dates, "mkt_rf_pct": rng_pre.normal(0.03, 0.9, len(pre_dates)), "rf_pct": np.full(len(pre_dates), 0.015)})
    kf_df["eq_total_return"] = (kf_df["mkt_rf_pct"] + kf_df["rf_pct"]) / 100.0
    dgs_df = pd.DataFrame({"date": pre_dates, "dgs10_pct": np.clip(6.0 + np.cumsum(rng_pre.normal(0.0, 0.03, len(pre_dates))), 1.0, 15.0)})
    dtb_df = pd.DataFrame({"date": pre_dates, "dtb3_pct": np.full(len(pre_dates), 4.5)})
    for fname, df in (("kf_daily_factors.csv", kf_df), ("fred_dgs10.csv", dgs_df), ("fred_dtb3.csv", dtb_df)):
        p = data_dir / fname
        df.to_csv(p, index=False)
        written.append(p)

    ref_spy, ref_shy = data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv"
    _synth_ohlcv_df(main_dates, 500, False).to_csv(ref_spy, index=False)
    _synth_ohlcv_df(main_dates, 501, False, 0.0005).to_csv(ref_shy, index=False)
    written.extend([ref_spy, ref_shy])

    parity = {
        "schema_version": "1.0",
        "tickers": {t: {"return_diff_p99_bps": 0.45} for t in ("SPY", "IEF", "GLD", "BIL", "SHY", "SGOV", "VEA", "TIP", "IAU")},
    }
    ucits_align = {
        "schema_version": "1.0",
        "currencies": {t: "USD" for t in ("CSPX.L", "CBU0.L", "IGLN.L", "IB01.L")},
        "dividend_events_count": {t: 0 for t in ("CSPX.L", "CBU0.L", "IGLN.L", "IB01.L")},
        "dropped_vs_xlon": [],
    }
    pp, up = data_dir / "tiingo_vs_yahoo_parity_summary.json", data_dir / "ucits_alignment_summary.json"
    pp.write_text(json.dumps(parity, indent=2), encoding="utf-8")
    up.write_text(json.dumps(ucits_align, indent=2), encoding="utf-8")

    files_meta = {}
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


def test_v6_integrity_passes_and_rejects_nan_raw_and_dividends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v6_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity_metrics.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is True

    # Inject NaN raw_open on VEA & dividend on CBU0.L -> both must fail
    vea_p = data_dir / "vea_daily_adj.csv"
    df_v = pd.read_csv(vea_p)
    df_v.loc[3, "raw_open"] = np.nan
    df_v.to_csv(vea_p, index=False)
    up = data_dir / "ucits_alignment_summary.json"
    uj = json.loads(up.read_text(encoding="utf-8"))
    uj["dividend_events_count"]["CBU0.L"] = 2
    up.write_text(json.dumps(uj, indent=2), encoding="utf-8")
    m = json.loads((data_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    m["files"]["vea_daily_adj.csv"]["sha256"] = sha256_file(vea_p)
    m["metadata_files"]["ucits_alignment_summary.json"]["sha256"] = sha256_file(up)
    (data_dir / "MANIFEST.json").write_text(json.dumps(m, indent=2), encoding="utf-8")

    rep2 = gir.verify_and_generate_report(data_dir, tmp_path / "integrity_metrics.json", enforce_xnys_calendar=False)
    assert rep2["all_checks_passed"] is False
    assert rep2["checks"]["ohlc_sanity_and_adj_ratio"]["passed"] is False
    assert rep2["checks"]["ucits_alignment_and_calendar"]["passed"] is False


def test_v6_run_grid_e2e_synthetic_and_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v6_bundle(tmp_path)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    integ_p = tmp_path / "integrity_metrics.json"
    gir.verify_and_generate_report(data_dir, integ_p, enforce_xnys_calendar=False)

    ref_df = pd.read_csv(data_dir / "ref_spy_daily_adj.csv")
    ov = [str(d) for d in ref_df["date"] if "2007-09-04" <= str(d) <= "2026-11-05"]
    idx = pd.Index(ov, name="date")
    eq = pd.Series(np.linspace(1.0, 2.2, len(ov)), index=idx)
    monkeypatch.setattr(
        run_grid,
        "run_v3_spy_reference",
        lambda *a, **kw: {
            "cagr": 0.071557926707,
            "max_dd": 0.143759499947,
            "annualized_turnover": 0.90,
            "close_equity": eq,
            "daily_returns": eq.pct_change().fillna(0.0),
            "cash_returns": pd.Series(np.full(len(ov), 0.0001), index=idx),
        },
    )

    ledger_p = tmp_path / "TRIAL_LEDGER.json"
    ledger_p.write_text(json.dumps({"schema_version": "1.0", "entries": [{"generation": "v5", "trial_count_added_to_M": 122}]}))

    res_dir = tmp_path / "results"
    out = run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=False)
    assert out["cumulative_M"] == 132
    assert (res_dir / "v6_grid_metrics.json").is_file()
    assert (res_dir / "v6_baseline_report.md").is_file()

    with pytest.raises(FileExistsError):
        run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=False)
    out_rep = run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=True)
    assert out_rep["cumulative_M"] == 132

    integ_d = json.loads(integ_p.read_text(encoding="utf-8"))
    integ_d["manifest_sha256"] = "0" * 64
    integ_p.write_text(json.dumps(integ_d), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Stale"):
        run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=True)
