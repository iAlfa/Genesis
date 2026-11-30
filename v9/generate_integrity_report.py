"""Offline Gate 1B data integrity verifier for Genesis v9 (SPEC_v9.0.md V9-DEC-9)."""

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

from v9.data_loader import load_basket, load_ticker_csv, ticker_to_filename
from v9.fetch_data import (
    CASH_TICKER,
    END_DATE,
    OOS_V9_TICKERS,
    PRIMARY_TICKERS,
    SGOV_TICKER,
    START_DATE,
    UCITS_ALL_TICKERS,
    ucits_filename,
)
from v9.v3_reference import FROZEN_V3_SHY_SHA256, FROZEN_V3_SPY_SHA256
from v9.validation import ZERO_STD_EPS, atomic_write_text, sanitize_json, sha256_file

ACTIVE_START: str = "2008-05-01"


def _min_rms_vol(close_ser: pd.Series, window: int) -> float:
    c = close_ser.to_numpy(dtype=float)
    r = (c[1:] / c[:-1]) - 1.0
    sq = r * r
    min_vol = float("inf")
    sqrt_252 = math.sqrt(252.0)
    for i in range(window, len(sq) + 1):
        v = math.sqrt(float(np.mean(sq[i - window : i]))) * sqrt_252
        min_vol = min(min_vol, v)
    return min_vol


def _verify_sgov_calendar(sgov_dates: list[str], aligned_dates: list[str]) -> bool:
    if len(sgov_dates) < 200 or not set(sgov_dates).issubset(set(aligned_dates)):
        return False
    expected_slice = [d for d in aligned_dates if d >= sgov_dates[0]]
    return sgov_dates == expected_slice


def verify_and_generate_report(
    data_dir: Path,
    output_path: Path,
    enforce_xnys_calendar: bool = True,
) -> dict[str, Any]:
    manifest_path = data_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json not found in {data_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks: dict[str, Any] = {}

    files_meta = manifest.get("files", {})
    meta_files = manifest.get("metadata_files", {})
    manifest_errors: list[str] = []

    all_us = PRIMARY_TICKERS + OOS_V9_TICKERS + (CASH_TICKER, SGOV_TICKER)
    required_csvs = (
        [ticker_to_filename(t) for t in all_us]
        + [ucits_filename(ut) for ut in UCITS_ALL_TICKERS]
        + ["ref_spy_daily_adj.csv", "ref_shy_daily_adj.csv"]
    )
    for req_csv in required_csvs:
        if req_csv not in files_meta:
            manifest_errors.append(f"Required CSV missing from MANIFEST.json: {req_csv}")
    for req_meta in ("tiingo_vs_yahoo_parity_summary.json", "ucits_mirror_summary.json"):
        if req_meta not in meta_files:
            manifest_errors.append(f"Required metadata missing from MANIFEST.json: {req_meta}")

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

    # 2. Universe alignment & exact XNYS calendar
    full_25 = PRIMARY_TICKERS + OOS_V9_TICKERS + (CASH_TICKER,)
    frames_25 = load_basket(data_dir, full_25, manifest_path=manifest_path) if len(manifest_errors) == 0 else {}
    aligned_dates = list(frames_25["SPY"].index.astype(str)) if frames_25 else []
    warmup_count = sum(1 for d in aligned_dates if d < ACTIVE_START)
    active_count = sum(1 for d in aligned_dates if ACTIVE_START <= d <= END_DATE)

    calendar_ok = True
    missing_xnys: list[str] = []
    extra_xnys: list[str] = []
    if enforce_xnys_calendar and aligned_dates:
        xnys = xcals.get_calendar("XNYS")
        exp_xnys = [ts.strftime("%Y-%m-%d") for ts in xnys.sessions_in_range(pd.Timestamp(START_DATE), pd.Timestamp(END_DATE))]
        missing_xnys = sorted(set(exp_xnys) - set(aligned_dates))
        extra_xnys = sorted(set(aligned_dates) - set(exp_xnys))
        calendar_ok = (len(missing_xnys) == 0) and (len(extra_xnys) == 0)

    sgov_ok = False
    sgov_rows = 0
    if len(manifest_errors) == 0:
        sgov_df = load_ticker_csv(data_dir / ticker_to_filename(SGOV_TICKER), manifest_path=manifest_path)
        sgov_dates = list(sgov_df.index.astype(str))
        sgov_rows = len(sgov_dates)
        sgov_ok = _verify_sgov_calendar(sgov_dates, aligned_dates)

    align_ok = bool(frames_25) and calendar_ok and (ACTIVE_START in aligned_dates) and (warmup_count >= 256) and sgov_ok
    checks["universe_alignment_and_calendar"] = {
        "passed": align_ok,
        "primary_tickers": len(PRIMARY_TICKERS),
        "oos_v9_tickers": len(OOS_V9_TICKERS),
        "disjoint_primary_vs_oos": len(set(PRIMARY_TICKERS) & set(OOS_V9_TICKERS)) == 0,
        "total_rows": len(aligned_dates),
        "warmup_sessions": warmup_count,
        "active_sessions": active_count,
        "missing_xnys": missing_xnys,
        "extra_xnys": extra_xnys,
        "sgov_rows": sgov_rows,
        "sgov_subset_ok": sgov_ok,
    }

    # 3. OHLC bounds (incl. lo <= 0) & adj/raw ratio across all 26 US ETFs
    ohlc_errors: list[str] = []
    max_rel_ratio_diff = 0.0
    for t in all_us:
        p = data_dir / ticker_to_filename(t)
        if not p.is_file():
            ohlc_errors.append(f"Missing {p.name}")
            continue
        df = pd.read_csv(p)
        o, h, lo, c = (df[col].to_numpy(dtype=float) for col in ("open", "high", "low", "close"))
        if not (np.isfinite(o).all() and np.isfinite(h).all() and np.isfinite(lo).all() and np.isfinite(c).all()):
            ohlc_errors.append(f"{t}: non-finite OHLC")
            continue
        if (np.minimum(np.minimum(o, c), lo) <= 0.0).any() or (h < np.maximum(o, c) - 1e-8).any() or (lo > np.minimum(o, c) + 1e-8).any():
            ohlc_errors.append(f"{t}: OHLC envelope violation")
        if "raw_open" in df.columns and "raw_close" in df.columns:
            ro, rc = df["raw_open"].to_numpy(dtype=float), df["raw_close"].to_numpy(dtype=float)
            if not (np.isfinite(ro).all() and np.isfinite(rc).all()) or (ro <= 0.0).any() or (rc <= 0.0).any():
                ohlc_errors.append(f"{t}: invalid raw_open/raw_close")
            else:
                rel_diff = float(np.max(np.abs((c / o) - (rc / ro)) / np.maximum(1e-12, rc / ro)))
                max_rel_ratio_diff = max(max_rel_ratio_diff, rel_diff)
                if rel_diff > 1e-4:
                    ohlc_errors.append(f"{t}: adj/raw close-open ratio diff {rel_diff:.6f} > 1e-4")

    checks["ohlc_sanity_and_adj_ratio"] = {
        "passed": len(ohlc_errors) == 0,
        "max_adj_raw_open_close_rel_diff": max_rel_ratio_diff,
        "errors": ohlc_errors,
    }

    # 4. Zero flatline 40d & 126d RMS vol windows across all 24 US risky ETFs
    min_vols_40: dict[str, float] = {}
    min_vols_126: dict[str, float] = {}
    if frames_25:
        for t in PRIMARY_TICKERS + OOS_V9_TICKERS:
            min_vols_40[t] = _min_rms_vol(frames_25[t]["close"], window=40)
            min_vols_126[t] = _min_rms_vol(frames_25[t]["close"], window=126)
    checks["zero_flatline_vol_windows"] = {
        "passed": (
            bool(min_vols_40)
            and all(math.isfinite(v) and v > ZERO_STD_EPS for v in min_vols_40.values())
            and all(math.isfinite(v) and v > ZERO_STD_EPS for v in min_vols_126.values())
        ),
        "min_40d_ann_rms_vol": {k: round(v, 8) for k, v in min_vols_40.items()},
        "min_126d_ann_rms_vol": {k: round(v, 8) for k, v in min_vols_126.items()},
    }

    # 5. Multi-quantile Tiingo-vs-Yahoo parity (V9-DEC-9: P50 <= 1.0, P95 <= 5.0, P99 <= 50.0 bps, >= 99% overlap)
    parity_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    parity_errors: list[str] = []
    tickers_parity: dict[str, Any] = {}
    if not parity_path.is_file():
        parity_errors.append("Missing tiingo_vs_yahoo_parity_summary.json")
    else:
        tickers_parity = json.loads(parity_path.read_text(encoding="utf-8")).get("tickers", {})
        for t in all_us:
            info = tickers_parity.get(t)
            if not isinstance(info, dict):
                parity_errors.append(f"Missing parity entry for {t}")
                continue
            for key, label, cap in (
                ("return_diff_p50_bps", "P50", 1.0),
                ("return_diff_p95_bps", "P95", 5.0),
                ("return_diff_p99_bps", "P99", 50.0),
            ):
                raw_v = info.get(key)
                if raw_v is None or isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)):
                    parity_errors.append(f"{t} invalid/missing {key}: {raw_v!r}")
                    continue
                val = float(raw_v)
                if not math.isfinite(val) or val < 0.0 or val > cap:
                    parity_errors.append(f"{t} {label} parity {raw_v} bps out of [0, {cap}]")
            csv_meta = files_meta.get(ticker_to_filename(t))
            if csv_meta is not None:
                exp_rows = int(csv_meta["row_count"])
                raw_cr = info.get("common_rows")
                if isinstance(raw_cr, bool) or not isinstance(raw_cr, int):
                    parity_errors.append(f"{t} invalid common_rows: {raw_cr!r}")
                elif raw_cr < math.ceil(0.99 * exp_rows):
                    parity_errors.append(f"{t} Yahoo overlap {raw_cr}/{exp_rows} < 99%")
    checks["tiingo_vs_yahoo_parity"] = {
        "passed": len(parity_errors) == 0,
        "tickers_checked": len(all_us),
        "errors": parity_errors,
        "tickers": tickers_parity,
    }

    # 6. 12/12 USD Accumulating LSE UCITS Mirror Integrity (metadata + direct CSV div_cash verification)
    ucits_errors: list[str] = []
    ucits_wick_warnings: list[dict[str, Any]] = []
    ucits_common_rows = 0
    ucits_meta_path = data_dir / "ucits_mirror_summary.json"
    if not ucits_meta_path.is_file():
        ucits_errors.append("Missing ucits_mirror_summary.json")
    else:
        u_tickers_meta = json.loads(ucits_meta_path.read_text(encoding="utf-8")).get("tickers", {})
        for ut in UCITS_ALL_TICKERS:
            u_info = u_tickers_meta.get(ut)
            if not isinstance(u_info, dict):
                ucits_errors.append(f"Missing UCITS metadata for {ut}")
                continue
            if str(u_info.get("currency", "")) != "USD":
                ucits_errors.append(f"{ut} currency '{u_info.get('currency')}' != USD")
            raw_div = u_info.get("dividend_events")
            if isinstance(raw_div, bool) or not isinstance(raw_div, int) or raw_div != 0:
                ucits_errors.append(f"{ut} invalid/non-zero dividend_events={raw_div!r} (must be 0 Acc)")
        if len(manifest_errors) == 0:
            for ut in UCITS_ALL_TICKERS:
                raw_u = load_ticker_csv(data_dir / ucits_filename(ut), manifest_path=manifest_path)
                if "div_cash" not in raw_u.columns:
                    ucits_errors.append(f"{ut} CSV missing div_cash column")
                else:
                    dc = raw_u["div_cash"].to_numpy(dtype=float)
                    if not np.isfinite(dc).all() or (dc != 0.0).any():
                        ucits_errors.append(f"{ut} CSV contains non-zero or non-finite div_cash (not 100% Acc)")
            u_frames = load_basket(data_dir, UCITS_ALL_TICKERS, manifest_path=manifest_path, require_exact_dates=False)
            ucits_common_rows = len(u_frames[UCITS_ALL_TICKERS[0]])
            min_ucits_rows = 1200 if enforce_xnys_calendar else 300
            if ucits_common_rows < min_ucits_rows:
                ucits_errors.append(f"UCITS common overlap {ucits_common_rows} < {min_ucits_rows}")
            for ut, df_u in u_frames.items():
                o, h, lo, c = (df_u[col].to_numpy(dtype=float) for col in ("open", "high", "low", "close"))
                bad_wick = (h < np.maximum(o, c) - 1e-8) | (lo > np.minimum(o, c) + 1e-8)
                if bad_wick.any():
                    ucits_wick_warnings.append({"ticker": ut, "count": int(bad_wick.sum())})
        else:
            ucits_errors.append("Skipped UCITS CSV verification due to manifest_integrity errors")

    checks["ucits_mirror_integrity"] = {
        "passed": (len(manifest_errors) == 0) and (len(ucits_errors) == 0),
        "tickers_checked": len(UCITS_ALL_TICKERS),
        "common_aligned_rows": ucits_common_rows,
        "wick_warnings": ucits_wick_warnings,
        "errors": ucits_errors,
    }

    all_passed = all(bool(c["passed"]) for c in checks.values())
    report = sanitize_json(
        {
            "schema_version": "1.0",
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "manifest_sha256": sha256_file(manifest_path),
            "all_checks_passed": all_passed,
            "checks": checks,
        }
    )
    atomic_write_text(output_path, json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis v9 Gate 1B offline integrity verifier.")
    parser.add_argument("--data-dir", type=Path, default=Path("v9/data"))
    parser.add_argument("--output", type=Path, default=Path("v9/integrity_metrics.json"))
    args = parser.parse_args()
    rep = verify_and_generate_report(args.data_dir, args.output, enforce_xnys_calendar=True)
    print(f"Genesis v9 Gate 1B Integrity Passed: {rep['all_checks_passed']}")
    if not rep["all_checks_passed"]:
        for name, detail in rep["checks"].items():
            if not detail.get("passed", False):
                summary = {k: v for k, v in detail.items() if k not in {"tickers", "min_40d_ann_rms_vol", "min_126d_ann_rms_vol"}}
                print(f"FAILED CHECK [{name}]: {json.dumps(summary)}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
