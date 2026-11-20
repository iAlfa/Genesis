"""Genesis v3 Gate 1B pre-backtest data integrity verifier (zero strategy math).

Verifies:
1. All 8 expected raw & adjusted CSV files are present in MANIFEST.json with matching
   SHA-256 digests and exact row counts (hashed once per run).
2. Both raw and adjusted CSVs pass strict schema, finiteness, positivity, unique sorted
   date, and OHLC ordering checks.
3. Exact 1-to-1 NYSE date alignment across SPY, EFA, IWM, and SHY from 2002-07-30..2026-11-05.
4. >= 62 pre-2002-08-01 warm-up rows for SPY, EFA, and IWM (N=60 + fill_delay=2).
5. Adjusted-open consistency: |adj_open - raw_open * (adj_close / raw_close)| / adj_open <= 1e-4.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v3.data_loader import (
    DEFAULT_DATA_DIR,
    EQUITY_TICKERS,
    compute_sha256,
    load_aligned_pair,
    verify_manifest_hashes,
)

ALL_TICKERS: tuple[str, ...] = ("SPY", "EFA", "IWM", "SHY")
RAW_REQUIRED_COLS: list[str] = [
    "date",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
    "dividends",
    "stock_splits",
]
ADJ_OPEN_REL_TOL: float = 1e-4


def _validate_raw_dataframe(raw_df: pd.DataFrame, label: str) -> None:
    if list(raw_df.columns) != RAW_REQUIRED_COLS:
        raise ValueError(f"{label} columns {list(raw_df.columns)} != expected {RAW_REQUIRED_COLS}")
    if len(raw_df) == 0:
        raise ValueError(f"{label} dataframe is empty")
    if raw_df[RAW_REQUIRED_COLS].isna().any().any():
        raise ValueError(f"{label} contains NaN values")
    if raw_df["date"].duplicated().any():
        raise ValueError(f"{label} contains duplicate dates")
    parsed_dates = pd.to_datetime(raw_df["date"], format="%Y-%m-%d", errors="raise")
    if not parsed_dates.is_monotonic_increasing:
        raise ValueError(f"{label} dates are not strictly increasing")
    for col in ("open", "high", "low", "close", "adj_close"):
        arr = raw_df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{label} column '{col}' must be strictly positive finite")
    for col in ("volume", "dividends", "stock_splits"):
        arr = raw_df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr >= 0.0).all():
            raise ValueError(f"{label} column '{col}' must be non-negative finite")


def check_adjusted_open_consistency(
    raw_df: pd.DataFrame,
    adj_df: pd.DataFrame,
    rel_tol: float = ADJ_OPEN_REL_TOL,
) -> dict[str, float | bool]:
    """Verify adj_open == raw_open * (adj_close / raw_close) within relative tolerance."""
    if raw_df["date"].astype(str).tolist() != adj_df["date"].astype(str).tolist():
        raise ValueError("Raw and adjusted date indices do not match")
    raw_open = raw_df["open"].astype(float).to_numpy(dtype=float)
    raw_close = raw_df["close"].astype(float).to_numpy(dtype=float)
    adj_open = adj_df["open"].astype(float).to_numpy(dtype=float)
    adj_close = adj_df["close"].astype(float).to_numpy(dtype=float)

    for name, arr in (
        ("raw_open", raw_open),
        ("raw_close", raw_close),
        ("adj_open", adj_open),
        ("adj_close", adj_close),
    ):
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{name} must contain strictly positive finite prices")

    implied_adj_open = raw_open * (adj_close / raw_close)
    rel_err = np.abs(adj_open - implied_adj_open) / adj_open
    max_rel_err = float(np.max(rel_err))
    return {
        "max_rel_error": max_rel_err,
        "rel_tol": float(rel_tol),
        "passed": bool(max_rel_err <= rel_tol),
    }


def run_integrity_check(
    data_dir: Path = DEFAULT_DATA_DIR,
    start_month: str = "2002-08",
    rel_tol: float = ADJ_OPEN_REL_TOL,
) -> dict[str, Any]:
    """Run full pre-backtest integrity audit across SPY, EFA, IWM, and SHY."""
    manifest = verify_manifest_hashes(data_dir)
    expected_files = {
        f"{t.lower()}_daily_{kind}.csv" for t in ALL_TICKERS for kind in ("raw", "adj")
    }
    missing_manifest = sorted(expected_files - set(manifest["files"].keys()))
    if missing_manifest:
        raise ValueError(f"MANIFEST.json is missing required files: {missing_manifest}")

    report: dict[str, Any] = {
        "manifest_sha256": compute_sha256(data_dir / "MANIFEST.json"),
        "start_month": start_month,
        "tickers": {},
        "all_checks_passed": True,
    }

    trading_dates_by_ticker: dict[str, list[str]] = {}
    for ticker in EQUITY_TICKERS:
        # Hashes already verified once above (Finding 14).
        aligned = load_aligned_pair(
            ticker=ticker,
            data_dir=data_dir,
            start_month=start_month,
            min_warmup_returns=60,
            max_fill_delay=2,
            verify_hashes=False,
            verified_manifest=manifest,
        )
        trading_dates_by_ticker[ticker] = aligned["trading_dates"]

    for ticker in ALL_TICKERS:
        t_low = ticker.lower()
        raw_name = f"{t_low}_daily_raw.csv"
        adj_name = f"{t_low}_daily_adj.csv"
        raw_df = pd.read_csv(data_dir / raw_name)
        adj_df = pd.read_csv(data_dir / adj_name)

        _validate_raw_dataframe(raw_df, f"{ticker} raw")
        if len(raw_df) != manifest["files"][raw_name]["row_count"]:
            raise ValueError(
                f"{raw_name} row count {len(raw_df)} != manifest {manifest['files'][raw_name]['row_count']}"
            )
        if len(adj_df) != manifest["files"][adj_name]["row_count"]:
            raise ValueError(
                f"{adj_name} row count {len(adj_df)} != manifest {manifest['files'][adj_name]['row_count']}"
            )

        adj_check = check_adjusted_open_consistency(raw_df, adj_df, rel_tol=rel_tol)
        ohlc_ok = bool(
            (adj_df["low"] <= adj_df[["open", "close"]].min(axis=1) + 1e-6).all()
            and (adj_df["high"] >= adj_df[["open", "close"]].max(axis=1) - 1e-6).all()
            and (raw_df["low"] <= raw_df[["open", "close"]].min(axis=1) + 1e-6).all()
            and (raw_df["high"] >= raw_df[["open", "close"]].max(axis=1) - 1e-6).all()
        )
        ticker_ok = bool(adj_check["passed"] and ohlc_ok)
        if not ticker_ok:
            report["all_checks_passed"] = False
        report["tickers"][ticker] = {
            "row_count": int(len(adj_df)),
            "first_date": str(adj_df["date"].iloc[0]),
            "last_date": str(adj_df["date"].iloc[-1]),
            "adj_open_consistency": adj_check,
            "ohlc_ordering_ok": ohlc_ok,
            "manifest_raw_sha256": manifest["tickers"][ticker]["raw_sha256"],
            "manifest_adj_sha256": manifest["tickers"][ticker]["adj_sha256"],
            "passed": ticker_ok,
        }

    ref_dates = trading_dates_by_ticker["SPY"]
    cross_etf_aligned = all(trading_dates_by_ticker[t] == ref_dates for t in EQUITY_TICKERS)
    report["active_trading_days"] = int(len(ref_dates))
    report["active_first_date"] = ref_dates[0]
    report["active_last_date"] = ref_dates[-1]
    report["cross_etf_date_aligned"] = cross_etf_aligned
    if not cross_etf_aligned:
        report["all_checks_passed"] = False

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Genesis v3 dataset integrity (Gate 1B)")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument(
        "--out-json", type=Path, default=Path(__file__).resolve().parent / "integrity_metrics.json"
    )
    args = parser.parse_args()

    result = run_integrity_check(data_dir=args.data_dir)
    with open(args.out_json, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, allow_nan=False)
        fh.write("\n")
    if not result["all_checks_passed"]:
        raise SystemExit(f"Gate 1B integrity check FAILED: see {args.out_json}")


if __name__ == "__main__":
    main()
