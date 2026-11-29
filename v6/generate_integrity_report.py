"""Gate 1B dual-vendor parity & integrity verifier for Genesis v6 (zero strategy math)."""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from v6.data_loader import load_basket, load_ticker_csv
from v6.v3_reference import FROZEN_V3_SHY_SHA256, FROZEN_V3_SPY_SHA256
from v6.validation import (
    ZERO_STD_EPS,
    atomic_write_text,
    sha256_file,
    validate_iso_date_index,
)

MAIN_TICKERS: tuple[str, ...] = ("SPY", "IEF", "GLD", "BIL", "SHY")
MAIN_RISKY_WEIGHTS: dict[str, float] = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
MAIN_START: str = "2007-05-30"
MAIN_ACTIVE_START: str = "2007-09-04"
MAIN_END: str = "2026-11-27"

OOS_INTL_TICKERS: tuple[str, ...] = ("VEA", "TIP", "IAU")
OOS_INTL_RISKY_WEIGHTS: dict[str, float] = {"VEA": 0.50, "TIP": 0.30, "IAU": 0.20}
OOS_INTL_START: str = "2007-07-26"
OOS_INTL_ACTIVE_START: str = "2007-11-01"

UCITS_TICKERS: tuple[str, ...] = ("CSPX.L", "CBU0.L", "IGLN.L", "IB01.L")
UCITS_RISKY_WEIGHTS: dict[str, float] = {"CSPX.L": 0.50, "CBU0.L": 0.30, "IGLN.L": 0.20}
UCITS_ACTIVE_START: str = "2019-06-03"


def _min_rms_vol(close_series: pd.Series, window: int = 10) -> float:
    arr = close_series.astype(float).to_numpy(dtype=float)
    rets = (arr[1:] / arr[:-1]) - 1.0
    sq = rets ** 2
    min_vol = float("inf")
    for i in range(window - 1, len(sq)):
        v = math.sqrt(float(np.mean(sq[i - window + 1 : i + 1]))) * math.sqrt(252.0)
        min_vol = min(min_vol, v)
    return min_vol


def _check_basket_min_rms_vol(frames: dict[str, pd.DataFrame], weights: dict[str, float], window: int = 10) -> float:
    basket_ret = None
    for ticker, w in weights.items():
        closes = frames[ticker]["close"].astype(float).to_numpy(dtype=float)
        rets = (closes[1:] / closes[:-1]) - 1.0
        weighted = w * rets
        basket_ret = weighted if basket_ret is None else (basket_ret + weighted)
    assert basket_ret is not None
    sq = basket_ret ** 2
    min_vol = float("inf")
    for i in range(window - 1, len(sq)):
        v = math.sqrt(float(np.mean(sq[i - window + 1 : i + 1]))) * math.sqrt(252.0)
        min_vol = min(min_vol, v)
    return min_vol


def verify_and_generate_report(
    data_dir: Path,
    output_path: Path,
    *,
    enforce_xnys_calendar: bool = True,
) -> dict[str, Any]:
    manifest_path = data_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json not found in {data_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks: dict[str, Any] = {}

    # 1. Manifest & metadata hashes + frozen v3 ref hashes
    files_meta = manifest.get("files", {})
    meta_files = manifest.get("metadata_files", {})
    manifest_errors: list[str] = []

    required_csvs = (
        [f"{t.lower()}_daily_adj.csv" for t in MAIN_TICKERS + OOS_INTL_TICKERS + ("SGOV",)]
        + [f"{t.lower().replace('.', '_')}_daily_adj.csv" for t in UCITS_TICKERS]
        + ["fred_dgs10.csv", "fred_dtb3.csv", "kf_daily_factors.csv", "ref_spy_daily_adj.csv", "ref_shy_daily_adj.csv"]
    )
    required_metadata = ("tiingo_vs_yahoo_parity_summary.json", "ucits_alignment_summary.json")
    for req_csv in required_csvs:
        if req_csv not in files_meta:
            manifest_errors.append(f"Required CSV missing from MANIFEST.json files: {req_csv}")
    for req_meta in required_metadata:
        if req_meta not in meta_files:
            manifest_errors.append(f"Required metadata missing from MANIFEST.json metadata_files: {req_meta}")

    for fname, meta in files_meta.items():
        fpath = data_dir / fname
        if not fpath.is_file():
            manifest_errors.append(f"Missing file: {fname}")
            continue
        if sha256_file(fpath) != meta["sha256"]:
            manifest_errors.append(f"SHA mismatch on {fname}")
        if len(pd.read_csv(fpath)) != int(meta["row_count"]):
            manifest_errors.append(f"Row count mismatch on {fname}")
    for fname, meta in meta_files.items():
        fpath = data_dir / fname
        if not fpath.is_file() or sha256_file(fpath) != meta["sha256"]:
            manifest_errors.append(f"Metadata hash mismatch on {fname}")

    ref_spy, ref_shy = data_dir / "ref_spy_daily_adj.csv", data_dir / "ref_shy_daily_adj.csv"
    v3_spy_ok = ref_spy.is_file() and (sha256_file(ref_spy) == FROZEN_V3_SPY_SHA256)
    v3_shy_ok = ref_shy.is_file() and (sha256_file(ref_shy) == FROZEN_V3_SHY_SHA256)
    if not v3_spy_ok:
        manifest_errors.append("ref_spy_daily_adj.csv hash mismatch vs frozen v3")
    if not v3_shy_ok:
        manifest_errors.append("ref_shy_daily_adj.csv hash mismatch vs frozen v3")

    checks["manifest_integrity"] = {
        "passed": len(manifest_errors) == 0,
        "file_count": len(files_meta),
        "v3_ref_spy_sha_ok": v3_spy_ok,
        "v3_ref_shy_sha_ok": v3_shy_ok,
        "errors": manifest_errors,
    }

    # 2. MAIN + OOS_INTL + SGOV alignment & XNYS calendar verification
    main_frames = load_basket(data_dir, MAIN_TICKERS, manifest_path=manifest_path)
    main_dates = list(main_frames["SPY"].index.astype(str))
    warmup_count = sum(1 for d in main_dates if d < MAIN_ACTIVE_START)
    active_count = sum(1 for d in main_dates if MAIN_ACTIVE_START <= d <= MAIN_END)

    oos_frames = load_basket(data_dir, OOS_INTL_TICKERS, manifest_path=manifest_path)
    oos_dates = list(oos_frames["VEA"].index.astype(str))
    oos_warmup = sum(1 for d in oos_dates if d < OOS_INTL_ACTIVE_START)
    oos_active = sum(1 for d in oos_dates if OOS_INTL_ACTIVE_START <= d <= MAIN_END)
    oos_subset_ok = set(oos_dates).issubset(set(main_dates)) and (OOS_INTL_ACTIVE_START in oos_dates) and (oos_warmup >= 60)

    calendar_ok = True
    missing_xnys: list[str] = []
    extra_xnys: list[str] = []
    missing_oos_xnys: list[str] = []
    if enforce_xnys_calendar:
        xnys = xcals.get_calendar("XNYS")
        exp_main = [ts.strftime("%Y-%m-%d") for ts in xnys.sessions_in_range(pd.Timestamp(MAIN_START), pd.Timestamp(MAIN_END))]
        exp_oos = [ts.strftime("%Y-%m-%d") for ts in xnys.sessions_in_range(pd.Timestamp(OOS_INTL_START), pd.Timestamp(MAIN_END))]
        missing_xnys = sorted(set(exp_main) - set(main_dates))
        extra_xnys = sorted(set(main_dates) - set(exp_main))
        missing_oos_xnys = sorted(set(exp_oos) - set(oos_dates))
        calendar_ok = (len(missing_xnys) == 0) and (len(extra_xnys) == 0) and (len(missing_oos_xnys) == 0)

    sgov_df = load_ticker_csv(data_dir / "sgov_daily_adj.csv", manifest_path=manifest_path)
    sgov_dates = list(sgov_df.index.astype(str))
    sgov_subset_ok = set(sgov_dates).issubset(set(main_dates)) and len(sgov_dates) >= 200

    main_ok = calendar_ok and (MAIN_ACTIVE_START in main_dates) and (warmup_count >= 60) and oos_subset_ok and sgov_subset_ok
    checks["main_and_oos_alignment"] = {
        "passed": main_ok,
        "main_rows": len(main_dates),
        "main_warmup_sessions": warmup_count,
        "main_active_sessions": active_count,
        "oos_intl_rows": len(oos_dates),
        "oos_intl_warmup_sessions": oos_warmup,
        "oos_intl_active_sessions": oos_active,
        "missing_xnys": missing_xnys,
        "extra_xnys": extra_xnys,
        "missing_oos_xnys": missing_oos_xnys,
        "sgov_rows": len(sgov_dates),
        "sgov_subset_of_main": sgov_subset_ok,
    }

    # 3. 100% USD Accumulating UCITS Mirror alignment, currency & zero-dividend check
    ucits_frames = load_basket(data_dir, UCITS_TICKERS, manifest_path=manifest_path)
    ucits_dates = list(ucits_frames["CSPX.L"].index.astype(str))
    ucits_warmup = sum(1 for d in ucits_dates if d < UCITS_ACTIVE_START)
    ucits_summary = json.loads((data_dir / "ucits_alignment_summary.json").read_text(encoding="utf-8"))
    ucits_usd_ok = all(ucits_summary.get("currencies", {}).get(t) == "USD" for t in UCITS_TICKERS)
    ucits_div_counts = ucits_summary.get("dividend_events_count", {})
    ucits_csv_div_ok = True
    for t in UCITS_TICKERS:
        df_u = ucits_frames[t]
        if "div_cash" in df_u.columns:
            div_arr = df_u["div_cash"].astype(float).to_numpy(dtype=float)
            if not np.isfinite(div_arr).all() or bool(np.any(div_arr != 0.0)):
                ucits_csv_div_ok = False
    ucits_acc_ok = all(ucits_div_counts.get(t, -1) == 0 for t in UCITS_TICKERS) and ucits_csv_div_ok
    ucits_ok = (UCITS_ACTIVE_START in ucits_dates) and (ucits_warmup >= 60) and ucits_usd_ok and ucits_acc_ok
    checks["ucits_alignment_and_calendar"] = {
        "passed": ucits_ok,
        "total_rows": len(ucits_dates),
        "first_date": ucits_dates[0],
        "last_date": ucits_dates[-1],
        "warmup_sessions": ucits_warmup,
        "all_usd_currency": ucits_usd_ok,
        "all_zero_dividends_acc": ucits_acc_ok,
        "dividend_events_count": ucits_div_counts,
        "dropped_vs_xlon_count": len(ucits_summary.get("dropped_vs_xlon", [])),
    }

    # 4. Pre-ETF OOS series integrity
    dgs10_df = pd.read_csv(data_dir / "fred_dgs10.csv")
    dtb3_df = pd.read_csv(data_dir / "fred_dtb3.csv")
    kf_df = pd.read_csv(data_dir / "kf_daily_factors.csv")
    dgs_dates = validate_iso_date_index(pd.Index(dgs10_df["date"].astype(str)), name="fred_dgs10")
    dtb_dates = validate_iso_date_index(pd.Index(dtb3_df["date"].astype(str)), name="fred_dtb3")
    kf_dates = validate_iso_date_index(pd.Index(kf_df["date"].astype(str)), name="kf_daily")
    dgs_vals = dgs10_df["dgs10_pct"].astype(float).to_numpy(dtype=float)
    dtb_vals = dtb3_df["dtb3_pct"].astype(float).to_numpy(dtype=float)
    eq_vals = kf_df["eq_total_return"].astype(float).to_numpy(dtype=float)
    pre_bounds_ok = bool(
        np.isfinite(dgs_vals).all()
        and np.isfinite(dtb_vals).all()
        and np.isfinite(eq_vals).all()
        and ((dgs_vals >= 0.0) & (dgs_vals < 25.0)).all()
        and ((dtb_vals >= 0.0) & (dtb_vals < 25.0)).all()
        and ((eq_vals > -0.5) & (eq_vals < 0.5)).all()
        and max(dgs_dates[-1], dtb_dates[-1], kf_dates[-1]) <= "2007-12-31"
    )
    pre_warmup = sum(1 for d in dgs_dates[1:] if d < "1962-04-02")
    checks["pre_etf_integrity"] = {
        "passed": pre_bounds_ok and (pre_warmup >= 60),
        "dgs10_rows": len(dgs_dates),
        "dtb3_rows": len(dtb_dates),
        "kf_rows": len(kf_dates),
        "bond_warmup_sessions": pre_warmup,
        "last_date_max": max(dgs_dates[-1], dtb_dates[-1], kf_dates[-1]),
    }

    # 5. OHLC sanity & adj/raw open-close ratio check
    all_ohlcv = {**main_frames, **oos_frames, "SGOV": sgov_df, **ucits_frames}
    tiingo_tickers = set(MAIN_TICKERS) | set(OOS_INTL_TICKERS) | {"SGOV"}
    ohlc_errors: list[str] = []
    ucits_envelope_warnings: list[dict[str, Any]] = []
    max_rel_ratio_diff = 0.0
    for ticker, df in all_ohlcv.items():
        o = df["open"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l_arr = df["low"].to_numpy(dtype=float)
        c = df["close"].to_numpy(dtype=float)
        if not (np.isfinite(o).all() and np.isfinite(h).all() and np.isfinite(l_arr).all() and np.isfinite(c).all()):
            ohlc_errors.append(f"{ticker}: non-finite OHLC")
            continue
        if not ((o > 0.0).all() and (h > 0.0).all() and (l_arr > 0.0).all() and (c > 0.0).all()):
            ohlc_errors.append(f"{ticker}: non-positive OHLC")

        hi_viol = h * (1.0 + 1e-6) < np.maximum(o, c)
        lo_viol = np.minimum(o, c) * (1.0 + 1e-6) < l_arr
        if ticker in tiingo_tickers:
            if hi_viol.any():
                ohlc_errors.append(f"{ticker}: high < max(open, close)")
            if lo_viol.any():
                ohlc_errors.append(f"{ticker}: low > min(open, close)")
        else:
            bad_mask = hi_viol | lo_viol
            if bad_mask.any():
                rel_hi = float(np.max((np.maximum(o, c) - h) / np.maximum(1e-12, h)))
                rel_lo = float(np.max((l_arr - np.minimum(o, c)) / np.maximum(1e-12, l_arr)))
                ucits_envelope_warnings.append(
                    {
                        "ticker": ticker,
                        "count": int(np.sum(bad_mask)),
                        "max_hi_rel_diff": round(max(0.0, rel_hi), 6),
                        "max_lo_rel_diff": round(max(0.0, rel_lo), 6),
                        "sample_dates": [str(d) for d in df.index[bad_mask][:5]],
                    }
                )
                if max(rel_hi, rel_lo) > 0.10:
                    ohlc_errors.append(f"{ticker}: severe OHLC envelope anomaly > 10%")

        if "raw_open" in df.columns and "raw_close" in df.columns:
            ro = df["raw_open"].astype(float).to_numpy(dtype=float)
            rc = df["raw_close"].astype(float).to_numpy(dtype=float)
            if not (np.isfinite(ro).all() and np.isfinite(rc).all()):
                ohlc_errors.append(f"{ticker}: non-finite raw_open/raw_close")
                continue
            if not ((ro > 0.0).all() and (rc > 0.0).all()):
                ohlc_errors.append(f"{ticker}: non-positive raw_open/raw_close")
                continue
            adj_ratio, raw_ratio = o / c, ro / rc
            rel_diff_val = float(np.max(np.abs(adj_ratio - raw_ratio) / np.maximum(1e-12, np.abs(raw_ratio))))
            if not math.isfinite(rel_diff_val) or rel_diff_val > 1e-4:
                ohlc_errors.append(f"{ticker}: adj/raw open-close ratio diff {rel_diff_val:.6e} > 1e-4")
            if math.isfinite(rel_diff_val) and rel_diff_val > max_rel_ratio_diff:
                max_rel_ratio_diff = rel_diff_val

    checks["ohlc_sanity_and_adj_ratio"] = {
        "passed": len(ohlc_errors) == 0,
        "max_adj_raw_open_close_rel_diff": max_rel_ratio_diff,
        "ucits_ohlc_envelope_warnings": ucits_envelope_warnings,
        "errors": ohlc_errors,
    }

    # 6. Zero flatline 10-day windows (matches smallest v6 N_short = 10)
    min_vols: dict[str, float] = {}
    for t in ("SPY", "IEF", "GLD"):
        min_vols[t] = _min_rms_vol(main_frames[t]["close"], window=10)
    min_vols["MAIN_BASKET_50_30_20"] = _check_basket_min_rms_vol(main_frames, MAIN_RISKY_WEIGHTS, window=10)
    for t in ("VEA", "TIP", "IAU"):
        min_vols[t] = _min_rms_vol(oos_frames[t]["close"], window=10)
    min_vols["OOS_INTL_BASKET_50_30_20"] = _check_basket_min_rms_vol(oos_frames, OOS_INTL_RISKY_WEIGHTS, window=10)
    for t in ("CSPX.L", "CBU0.L", "IGLN.L"):
        min_vols[t] = _min_rms_vol(ucits_frames[t]["close"], window=10)
    min_vols["UCITS_BASKET_50_30_20"] = _check_basket_min_rms_vol(ucits_frames, UCITS_RISKY_WEIGHTS, window=10)

    checks["zero_flatline_10d_windows"] = {
        "passed": all(math.isfinite(v) and v > ZERO_STD_EPS for v in min_vols.values()),
        "min_10d_ann_rms_vol": {k: round(v, 8) for k, v in min_vols.items()},
    }

    # 7. Tiingo-vs-Yahoo parity verification (P99 <= 5.0 bps across all 9 US tickers)
    parity_data = json.loads((data_dir / "tiingo_vs_yahoo_parity_summary.json").read_text(encoding="utf-8"))
    tickers_parity = parity_data.get("tickers", {})
    parity_errors: list[str] = []
    for t in MAIN_TICKERS + OOS_INTL_TICKERS + ("SGOV",):
        info = tickers_parity.get(t)
        if info is None:
            parity_errors.append(f"Missing parity entry for {t}")
            continue
        p99 = float(info["return_diff_p99_bps"])
        if not math.isfinite(p99) or p99 > 5.0:
            parity_errors.append(f"{t} P99 parity {info['return_diff_p99_bps']} bps > 5.0 bps or non-finite")
    checks["tiingo_vs_yahoo_parity"] = {
        "passed": len(parity_errors) == 0,
        "tickers": tickers_parity,
        "errors": parity_errors,
    }

    all_passed = all(bool(c["passed"]) for c in checks.values())
    report = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "manifest_sha256": sha256_file(manifest_path),
        "all_checks_passed": all_passed,
        "checks": checks,
    }
    atomic_write_text(output_path, json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Genesis v6 Gate 1B integrity verifier")
    parser.add_argument("--data-dir", type=Path, default=Path("v6/data"))
    parser.add_argument("--output-path", type=Path, default=Path("v6/integrity_metrics.json"))
    args = parser.parse_args()

    rep = verify_and_generate_report(args.data_dir, args.output_path)
    print(f"Genesis v6 Gate 1B Integrity Passed: {rep['all_checks_passed']}")
    if not rep["all_checks_passed"]:
        failed = {k: v for k, v in rep["checks"].items() if not v.get("passed")}
        print(json.dumps(failed, indent=2))
    return 0 if rep["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
