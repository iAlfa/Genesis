"""Genesis v4 Gate 1B pre-backtest data integrity verifier (zero strategy math).

Implements SPEC_v4.0.md Section 3.1 + ponytail-review Finding #4:
1. Verifies all 18 raw & adjusted CSV files declared in MANIFEST.json by SHA-256 and row counts.
2. Verifies strict schema, finiteness, positivity, unique sorted dates, and OHLC ordering.
3. Verifies exact 1-to-1 date alignment across ALL 9 tickers (including SPY and SHY) over the
   full aligned warm-up + active window (2007-05-30..end), plus pre-Lehman (TLT/GLD/DBC/SHY).
4. Verifies adjusted-open consistency: |adj_open - raw_open * (adj_close / raw_close)| / adj_open <= 1e-4.
5. Verifies zero degenerate 20-day flatline vol windows (sigma > 1e-12) across all 6 risky ETFs
   starting from index min(LOOKBACK_GRID)=126 of the aligned warm-up window (covering Day-1 signals).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v4.data_loader import (
    ALL_V4_TICKERS,
    CASH_TICKER,
    DEFAULT_DATA_DIR,
    OOS_RISKY_TICKERS,
    PRIMARY_RISKY_TICKERS,
    compute_sha256,
    load_aligned_basket,
    load_ticker_csv,
    verify_manifest_hashes,
)
from v4.scorer import LOOKBACK_GRID
from v4.trend_signal import MIN_VALID_RMS_VOL, compute_zero_mean_rms_vol
from v4.validation import validate_iso_date_index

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
ADJ_REQUIRED_COLS: list[str] = ["date", "open", "high", "low", "close", "volume"]
ADJ_OPEN_REL_TOL: float = 1e-4
ALL_RISKY_TICKERS: tuple[str, ...] = PRIMARY_RISKY_TICKERS + OOS_RISKY_TICKERS


def _validate_raw_dataframe(raw_df: pd.DataFrame, label: str) -> None:
    if list(raw_df.columns) != RAW_REQUIRED_COLS:
        raise ValueError(f"{label} columns {list(raw_df.columns)} != expected {RAW_REQUIRED_COLS}")
    if len(raw_df) == 0:
        raise ValueError(f"{label} dataframe is empty")
    if raw_df[RAW_REQUIRED_COLS].isna().any().any():
        raise ValueError(f"{label} contains NaN values")
    validate_iso_date_index(pd.Index(raw_df["date"].astype(str)), label)
    for col in ("open", "high", "low", "close", "adj_close"):
        arr = raw_df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{label} column '{col}' must be strictly positive finite")
    for col in ("volume", "dividends", "stock_splits"):
        arr = raw_df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr >= 0.0).all():
            raise ValueError(f"{label} column '{col}' must be non-negative finite")


def _validate_adj_dataframe(adj_df: pd.DataFrame, label: str) -> None:
    if list(adj_df.columns) != ADJ_REQUIRED_COLS:
        raise ValueError(f"{label} columns {list(adj_df.columns)} != expected {ADJ_REQUIRED_COLS}")
    if len(adj_df) == 0:
        raise ValueError(f"{label} dataframe is empty")
    if adj_df[ADJ_REQUIRED_COLS].isna().any().any():
        raise ValueError(f"{label} contains NaN values")
    validate_iso_date_index(pd.Index(adj_df["date"].astype(str)), label)
    for col in ("open", "high", "low", "close"):
        arr = adj_df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{label} column '{col}' must be strictly positive finite")
    vol_arr = adj_df["volume"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(vol_arr).all() or not (vol_arr >= 0.0).all():
        raise ValueError(f"{label} column 'volume' must be non-negative finite")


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
    main_start_date: str = "2008-06-02",
    pre_lehman_start_date: str = "2007-03-01",
    min_warmup_bars: int = 252,
    rel_tol: float = ADJ_OPEN_REL_TOL,
) -> dict[str, Any]:
    """Run full pre-backtest integrity audit across all 9 Genesis v4 tickers (zero strategy math)."""
    manifest = verify_manifest_hashes(data_dir)
    expected_files = {
        f"{t.lower()}_daily_{kind}.csv" for t in ALL_V4_TICKERS for kind in ("raw", "adj")
    }
    missing_manifest = sorted(expected_files - set(manifest["files"].keys()))
    if missing_manifest:
        raise ValueError(f"MANIFEST.json is missing required files: {missing_manifest}")

    primary_b = load_aligned_basket(
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker=CASH_TICKER,
        data_dir=data_dir,
        start_date=main_start_date,
        min_warmup_bars=min_warmup_bars,
        max_fill_delay=2,
        verify_hashes=False,
        verified_manifest=manifest,
    )
    oos_b = load_aligned_basket(
        risky_tickers=OOS_RISKY_TICKERS,
        cash_ticker=CASH_TICKER,
        data_dir=data_dir,
        start_date=main_start_date,
        min_warmup_bars=min_warmup_bars,
        max_fill_delay=2,
        verify_hashes=False,
        verified_manifest=manifest,
    )
    pre_lehman_b = load_aligned_basket(
        risky_tickers=PRIMARY_RISKY_TICKERS,
        cash_ticker="SHY",
        data_dir=data_dir,
        start_date=pre_lehman_start_date,
        min_warmup_bars=min_warmup_bars,
        max_fill_delay=2,
        verify_hashes=False,
        verified_manifest=manifest,
    )

    ref_full_dates = primary_b["all_dates"]
    ref_first = ref_full_dates[0]
    ref_last = ref_full_dates[-1]
    min_lb = min(LOOKBACK_GRID)
    main_vol_scan_start = ref_full_dates[min_lb]
    pre_lehman_vol_scan_start = pre_lehman_b["all_dates"][min_lb]

    report: dict[str, Any] = {
        "manifest_sha256": compute_sha256(data_dir / "MANIFEST.json"),
        "main_start_date": main_start_date,
        "pre_lehman_start_date": pre_lehman_start_date,
        "tickers": {},
        "all_checks_passed": True,
    }

    all_nine_aligned = True
    for ticker in ALL_V4_TICKERS:
        t_low = ticker.lower()
        raw_name = f"{t_low}_daily_raw.csv"
        adj_name = f"{t_low}_daily_adj.csv"
        raw_df = pd.read_csv(data_dir / raw_name)
        adj_df = pd.read_csv(data_dir / adj_name)

        _validate_raw_dataframe(raw_df, f"{ticker} raw")
        _validate_adj_dataframe(adj_df, f"{ticker} adj")
        if len(raw_df) != manifest["files"][raw_name]["row_count"]:
            raise ValueError(f"{raw_name} row count mismatch vs manifest")
        if len(adj_df) != manifest["files"][adj_name]["row_count"]:
            raise ValueError(f"{adj_name} row count mismatch vs manifest")

        # Verify exact 1-to-1 date alignment of every ticker over the full BIL-common span
        norm_adj = load_ticker_csv(ticker, data_dir=data_dir, series_type="adj", verified_manifest=manifest)
        span_dates = list(norm_adj.loc[(norm_adj.index >= ref_first) & (norm_adj.index <= ref_last)].index.astype(str))
        aligned_to_ref = span_dates == ref_full_dates
        if not aligned_to_ref:
            all_nine_aligned = False

        adj_check = check_adjusted_open_consistency(raw_df, adj_df, rel_tol=rel_tol)
        ohlc_ok = bool(
            (adj_df["low"] <= adj_df[["open", "close"]].min(axis=1) + 1e-6).all()
            and (adj_df["high"] >= adj_df[["open", "close"]].max(axis=1) - 1e-6).all()
            and (raw_df["low"] <= raw_df[["open", "close"]].min(axis=1) + 1e-6).all()
            and (raw_df["high"] >= raw_df[["open", "close"]].max(axis=1) - 1e-6).all()
        )

        min_20d_vol: float | None = None
        no_degenerate_vol = True
        if ticker in ALL_RISKY_TICKERS:
            s_close = pd.Series(
                adj_df["close"].astype(float).to_numpy(dtype=float),
                index=pd.Index(adj_df["date"].astype(str)),
            )
            v20 = compute_zero_mean_rms_vol(s_close, vol_window=20)
            scan_start = (
                pre_lehman_vol_scan_start if ticker in PRIMARY_RISKY_TICKERS else main_vol_scan_start
            )
            v_active = v20.loc[v20.index >= scan_start].dropna()
            min_20d_vol = float(v_active.min()) if len(v_active) > 0 else 0.0
            no_degenerate_vol = bool(min_20d_vol > MIN_VALID_RMS_VOL)

        ticker_ok = bool(adj_check["passed"] and ohlc_ok and no_degenerate_vol and aligned_to_ref)
        if not ticker_ok:
            report["all_checks_passed"] = False

        report["tickers"][ticker] = {
            "row_count": int(len(adj_df)),
            "first_date": str(adj_df["date"].iloc[0]),
            "last_date": str(adj_df["date"].iloc[-1]),
            "aligned_over_full_ref_span": aligned_to_ref,
            "adj_open_consistency": adj_check,
            "ohlc_ordering_ok": ohlc_ok,
            "min_active_20d_rms_vol": min_20d_vol,
            "no_degenerate_vol": no_degenerate_vol,
            "manifest_raw_sha256": manifest["tickers"][ticker]["raw_sha256"],
            "manifest_adj_sha256": manifest["tickers"][ticker]["adj_sha256"],
            "passed": ticker_ok,
        }

    cross_aligned = bool(
        all_nine_aligned
        and primary_b["all_dates"] == oos_b["all_dates"]
        and primary_b["trading_dates"] == oos_b["trading_dates"]
    )
    report["ref_full_span_first_date"] = ref_first
    report["ref_full_span_last_date"] = ref_last
    report["active_trading_days"] = int(len(primary_b["trading_dates"]))
    report["active_first_date"] = primary_b["trading_dates"][0]
    report["active_last_date"] = primary_b["trading_dates"][-1]
    report["primary_warmup_bars_before_start"] = int(primary_b["first_trade_idx"])
    report["oos_warmup_bars_before_start"] = int(oos_b["first_trade_idx"])
    report["pre_lehman_trading_days"] = int(len(pre_lehman_b["trading_dates"]))
    report["pre_lehman_warmup_bars_before_start"] = int(pre_lehman_b["first_trade_idx"])
    report["cross_basket_date_aligned"] = cross_aligned
    if not cross_aligned:
        report["all_checks_passed"] = False

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Genesis v4 dataset integrity (Gate 1B)")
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
