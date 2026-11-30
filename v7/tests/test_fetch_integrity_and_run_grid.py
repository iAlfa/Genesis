"""100%-synthetic TDD tests for v7 fetch_data, Gate 1B integrity verifier, and Gate 2 run_grid."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from v7 import fetch_data, run_grid
from v7 import generate_integrity_report as gir
from v7.tests.conftest import make_business_dates
from v7.validation import sha256_file


def _synth_tiingo_df(dates: list[str], seed: int, vol_scale: float = 0.01) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(dates)
    rets = rng.normal(0.00025, vol_scale, size=n)
    opens, closes = np.empty(n, dtype=float), np.empty(n, dtype=float)
    px = 100.0
    for i in range(n):
        ov = 0.35 * rets[i]
        intra = (1.0 + rets[i]) / (1.0 + ov) - 1.0
        opens[i] = px * (1.0 + ov)
        closes[i] = opens[i] * (1.0 + intra)
        px = closes[i]
    hi, lo = np.maximum(opens, closes) * 1.003, np.minimum(opens, closes) * 0.997
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": hi,
            "low": lo,
            "close": closes,
            "volume": np.full(n, 50000.0),
            "raw_open": opens * 0.9,
            "raw_high": hi * 0.9,
            "raw_low": lo * 0.9,
            "raw_close": closes * 0.9,
            "div_cash": np.zeros(n, dtype=float),
            "split_factor": np.ones(n, dtype=float),
        }
    )


def _build_synthetic_v7_bundle(tmp_path: Path, short_horizon: bool = False) -> tuple[Path, str, str]:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    # Use a compact synthetic horizon for fast e2e testing unless full dates requested
    end_d = "2010-12-31" if short_horizon else "2026-11-27"
    main_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2007-04-11", end_d)]
    sgov_dates = [d for d in main_dates if d >= ("2009-01-02" if short_horizon else "2020-06-01")]

    all_us = fetch_data.PRIMARY_TICKERS + fetch_data.OOS_BROAD_TICKERS + (fetch_data.CASH_TICKER,)
    written: list[Path] = []
    for idx, t in enumerate(all_us):
        p = data_dir / f"{t.lower()}_daily_adj.csv"
        vol = 0.0005 if t == "SHV" else (0.005 if t in ("IEF", "TIP", "MBB", "IEI", "BND") else 0.011)
        _synth_tiingo_df(main_dates, 100 + idx, vol).to_csv(p, index=False)
        written.append(p)

    sgov_p = data_dir / "sgov_daily_adj.csv"
    _synth_tiingo_df(sgov_dates, 300, 0.0004).to_csv(sgov_p, index=False)
    written.append(sgov_p)

    ref_spy, ref_shy = data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv"
    _synth_tiingo_df(main_dates, 400, 0.011)[["date", "open", "high", "low", "close", "volume"]].to_csv(ref_spy, index=False)
    _synth_tiingo_df(main_dates, 401, 0.0005)[["date", "open", "high", "low", "close", "volume"]].to_csv(ref_shy, index=False)
    written.extend([ref_spy, ref_shy])

    parity = {
        "schema_version": "1.0",
        "tickers": {
            t: {
                "return_diff_p50_bps": 0.001,
                "return_diff_p95_bps": 0.12,
                "return_diff_p99_bps": 0.55,
                "common_rows": len(sgov_dates) if t == fetch_data.SGOV_TICKER else len(main_dates),
            }
            for t in all_us + (fetch_data.SGOV_TICKER,)
        },
    }
    pp = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    pp.write_text(json.dumps(parity, indent=2), encoding="utf-8")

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
        "metadata_files": {pp.name: {"sha256": sha256_file(pp)}},
    }
    (data_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return data_dir, sha256_file(ref_spy), sha256_file(ref_shy)


def test_fetch_data_guards_and_parity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    with pytest.raises(OSError, match="TIINGO_API_KEY"):
        fetch_data.fetch_all_v7_data(tmp_path / "d", tmp_path / "v3")

    dates = make_business_dates("2020-01-02", 30)
    closes = np.linspace(100.0, 110.0, 30)
    t_df = pd.DataFrame({"date": dates, "close": closes, "div_cash": np.zeros(30)})
    y_closes = closes.copy()
    y_closes[12] *= 1.0003
    y_df = pd.DataFrame({"date": dates, "close": y_closes, "div_cash": np.zeros(30)})
    p_info = fetch_data._compute_tiingo_yahoo_parity(t_df, y_df, "VGK")
    assert p_info["return_diff_max_bps"] == pytest.approx(3.0, abs=0.05)


def test_integrity_passes_and_rejects_omitted_nan_and_truncated_overlap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v7_bundle(tmp_path, short_horizon=True)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)

    rep = gir.verify_and_generate_report(data_dir, tmp_path / "integrity.json", enforce_xnys_calendar=False)
    assert rep["all_checks_passed"] is True

    # Inject NaN parity, truncated Yahoo overlap on SPY, and omit a required CSV -> must fail closed & write strict JSON
    m_path = data_dir / "MANIFEST.json"
    m = json.loads(m_path.read_text(encoding="utf-8"))
    m["files"].pop("xlb_daily_adj.csv")
    m_path.write_text(json.dumps(m, indent=2), encoding="utf-8")

    p_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    pj = json.loads(p_path.read_text(encoding="utf-8"))
    pj["tickers"]["VGK"]["return_diff_p99_bps"] = float("nan")
    pj["tickers"]["EEM"]["return_diff_p95_bps"] = 5.5
    pj["tickers"]["IEF"]["return_diff_p50_bps"] = 1.2
    pj["tickers"]["SPY"]["common_rows"] = 50
    p_path.write_text(json.dumps(pj, allow_nan=True), encoding="utf-8")

    integ_out = tmp_path / "integrity.json"
    rep2 = gir.verify_and_generate_report(data_dir, integ_out, enforce_xnys_calendar=False)
    assert rep2["all_checks_passed"] is False
    assert rep2["checks"]["manifest_integrity"]["passed"] is False
    assert rep2["checks"]["tiingo_vs_yahoo_parity"]["passed"] is False
    errs = rep2["checks"]["tiingo_vs_yahoo_parity"]["errors"]
    assert any("Yahoo overlap" in err for err in errs)
    assert any("EEM P95 parity" in err for err in errs)
    assert any("IEF P50 parity" in err for err in errs)
    # Output file must be strict RFC-8259 JSON (no bare NaN tokens)
    assert "NaN" not in integ_out.read_text(encoding="utf-8")


def test_run_grid_e2e_synthetic_and_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, spy_sha, shy_sha = _build_synthetic_v7_bundle(tmp_path, short_horizon=True)
    monkeypatch.setattr(gir, "FROZEN_V3_SPY_SHA256", spy_sha)
    monkeypatch.setattr(gir, "FROZEN_V3_SHY_SHA256", shy_sha)
    integ_p = tmp_path / "integrity.json"
    gir.verify_and_generate_report(data_dir, integ_p, enforce_xnys_calendar=False)

    ref_df = pd.read_csv(data_dir / "ref_spy_daily_adj.csv")
    ov = [str(d) for d in ref_df["date"] if "2008-05-01" <= str(d) <= "2010-12-31"]
    idx = pd.Index(ov, name="date")
    eq = pd.Series(np.linspace(1.0, 1.3, len(ov)), index=idx)
    monkeypatch.setattr(
        run_grid,
        "run_v3_spy_reference",
        lambda *_a, **_kw: {
            "cagr": 0.071557926707,
            "max_dd": 0.143759499947,
            "annualized_turnover": 0.90,
            "close_equity": eq,
            "daily_returns": eq.pct_change().fillna(0.0),
            "cash_returns": pd.Series(np.full(len(ov), 0.0001), index=idx),
        },
    )

    # Wrong prior M != 132 must fail BEFORE writing outputs
    bad_ledger = tmp_path / "bad_ledger.json"
    bad_ledger.write_text(json.dumps({"entries": [{"generation": "v6", "trial_count_added_to_M": 100}]}), encoding="utf-8")
    res_dir = tmp_path / "results"
    with pytest.raises(RuntimeError, match="Expected prior cumulative M=132"):
        run_grid.run_all(data_dir, res_dir, integ_p, bad_ledger, allow_repeat=False)
    assert not (res_dir / "v7_grid_metrics.json").exists()

    # Valid prior M=132 -> runs cleanly & updates to M=142, including LOCO & Huang TSH/CVOL
    ledger_p = tmp_path / "TRIAL_LEDGER.json"
    ledger_p.write_text(json.dumps({"schema_version": "1.0", "entries": [{"generation": "v6", "trial_count_added_to_M": 132}]}), encoding="utf-8")
    out = run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=False)
    assert out["cumulative_M"] == 142
    assert "V7_D4_loco_vs_matched_bench" in out["diagnostics"]
    assert "V7_D6_huang_tsh_cvol" in out["diagnostics"]
    assert (res_dir / "v7_grid_metrics.json").is_file()
    assert (res_dir / "v7_baseline_report.md").is_file()

    # Repeat blocked unless allow_repeat=True
    with pytest.raises(FileExistsError):
        run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=False)
    out_rep = run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=True)
    assert out_rep["cumulative_M"] == 142

    # Stale integrity manifest hash rejected
    idict = json.loads(integ_p.read_text(encoding="utf-8"))
    idict["manifest_sha256"] = "0" * 64
    integ_p.write_text(json.dumps(idict), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Stale"):
        run_grid.run_all(data_dir, res_dir, integ_p, ledger_p, allow_repeat=True)
