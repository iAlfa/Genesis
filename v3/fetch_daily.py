"""Genesis v3 Gate 1B deterministic data acquisition script (SPEC_v3.0.md Section 3.1).

- Copies frozen SPY and SHY raw/adjusted CSVs verbatim from v2/data/ and verifies
  every byte against v2/data/MANIFEST.json SHA-256 checksums.
- Fetches EFA and IWM raw (auto_adjust=False, actions=True) and total-return adjusted
  (auto_adjust=True, actions=False) daily series via yfinance (or reads from an optional
  --local-csv-dir), validates both paths through one strict validator (non-empty, exact
  end_date, zero duplicates, finite positive OHLC, zero NaNs), and writes strict JSON
  to `v3/data/MANIFEST.json`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import shutil
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from v3.data_loader import compute_sha256

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("v3.fetch_daily")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_V2_DATA_DIR = REPO_ROOT / "v2" / "data"
DEFAULT_V3_DATA_DIR = Path(__file__).resolve().parent / "data"
LOCKED_END_DATE: str = "2026-11-05"

RAW_COLS = [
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
ADJ_COLS = ["date", "open", "high", "low", "close", "volume"]
RAW_PRICE_COLS = ["open", "high", "low", "close", "adj_close"]
ADJ_PRICE_COLS = ["open", "high", "low", "close"]


def _copy_verified_v2_ticker(
    ticker: str,
    v2_data_dir: Path,
    v3_data_dir: Path,
    v2_manifest: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    t_lower = ticker.lower()
    raw_name = f"{t_lower}_daily_raw.csv"
    adj_name = f"{t_lower}_daily_adj.csv"

    for fname in (raw_name, adj_name):
        src = v2_data_dir / fname
        if not src.exists():
            raise FileNotFoundError(f"Missing frozen v2 source file: {src}")
        expected_sha = v2_manifest["files"][fname]["sha256"]
        actual_sha = compute_sha256(src)
        if actual_sha != expected_sha:
            raise ValueError(
                f"v2 source file {fname} SHA-256 mismatch: expected {expected_sha}, got {actual_sha}"
            )
        dst = v3_data_dir / fname
        shutil.copy2(src, dst)
        if compute_sha256(dst) != expected_sha:
            raise RuntimeError(f"Copy integrity check failed for {dst}")

    ticker_meta = dict(v2_manifest["tickers"][ticker])
    ticker_meta["provenance"] = "copied_verbatim_from_v2_data"
    file_entries = {
        raw_name: dict(v2_manifest["files"][raw_name]),
        adj_name: dict(v2_manifest["files"][adj_name]),
    }
    return ticker_meta, file_entries


def _validate_and_truncate_frames(
    raw_df: pd.DataFrame,
    adj_df: pd.DataFrame,
    ticker: str,
    end_date: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Shared validator for both Yahoo and local CSV paths (Finding 3)."""
    for label, frame, cols in (("raw", raw_df, RAW_COLS), ("adj", adj_df, ADJ_COLS)):
        missing = [c for c in cols if c not in frame.columns]
        if missing:
            raise KeyError(f"{ticker} {label} missing columns: {missing}")

    raw = raw_df[RAW_COLS].copy()
    adj = adj_df[ADJ_COLS].copy()
    raw["date"] = raw["date"].astype(str)
    adj["date"] = adj["date"].astype(str)

    raw = raw.sort_values("date").loc[lambda d: d["date"] <= end_date].reset_index(drop=True)
    adj = adj.sort_values("date").loc[lambda d: d["date"] <= end_date].reset_index(drop=True)

    if len(raw) == 0 or len(adj) == 0:
        raise ValueError(f"{ticker} has zero rows on or before {end_date}")
    if raw["date"].duplicated().any() or adj["date"].duplicated().any():
        raise ValueError(f"{ticker} contains duplicate dates")
    if len(raw) != len(adj) or raw["date"].tolist() != adj["date"].tolist():
        raise ValueError(
            f"{ticker} raw ({len(raw)}) and adjusted ({len(adj)}) dates do not match"
        )
    if raw.isna().any().any() or adj.isna().any().any():
        raise ValueError(f"{ticker} contains NaN values after truncation to {end_date}")
    if str(raw["date"].iloc[-1]) != end_date:
        raise ValueError(
            f"{ticker} last date is {raw['date'].iloc[-1]}, expected exact locked end_date {end_date}"
        )

    for label, frame, pcols in (("raw", raw, RAW_PRICE_COLS), ("adj", adj, ADJ_PRICE_COLS)):
        for col in pcols:
            arr = frame[col].astype(float).to_numpy(dtype=float)
            if not np.isfinite(arr).all() or not (arr > 0.0).all():
                raise ValueError(f"{ticker} {label} column '{col}' must be strictly positive finite")
        vol_arr = frame["volume"].astype(float).to_numpy(dtype=float)
        if not np.isfinite(vol_arr).all() or not (vol_arr >= 0.0).all():
            raise ValueError(f"{ticker} {label} column 'volume' must be non-negative finite")

    for col in ("dividends", "stock_splits"):
        arr = raw[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr >= 0.0).all():
            raise ValueError(f"{ticker} raw column '{col}' must be non-negative finite")

    return raw, adj


def _normalize_yfinance_frames(
    df_raw: pd.DataFrame,
    df_adj: pd.DataFrame,
    ticker: str,
    end_date: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df_raw is None or df_raw.empty or df_adj is None or df_adj.empty:
        raise RuntimeError(f"Empty Yahoo Finance history returned for {ticker}")

    raw = df_raw.copy()
    adj = df_adj.copy()
    raw.index = pd.to_datetime(raw.index).tz_localize(None).strftime("%Y-%m-%d")
    adj.index = pd.to_datetime(adj.index).tz_localize(None).strftime("%Y-%m-%d")
    raw.index.name = "date"
    adj.index.name = "date"
    raw = raw.reset_index().rename(
        columns={
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Adj Close": "adj_close",
            "Volume": "volume",
            "Dividends": "dividends",
            "Stock Splits": "stock_splits",
        }
    )
    adj = adj.reset_index().rename(
        columns={
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Volume": "volume",
        }
    )
    return _validate_and_truncate_frames(raw, adj, ticker, end_date)


def fetch_or_load_ticker(
    ticker: str,
    v3_data_dir: Path,
    end_date: str = LOCKED_END_DATE,
    local_csv_dir: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fetch EFA/IWM from yfinance (or optional local CSVs), validate, save, and hash."""
    t_lower = ticker.lower()
    raw_name = f"{t_lower}_daily_raw.csv"
    adj_name = f"{t_lower}_daily_adj.csv"

    if local_csv_dir is not None:
        raw_df = pd.read_csv(local_csv_dir / raw_name)
        adj_df = pd.read_csv(local_csv_dir / adj_name)
        raw_df, adj_df = _validate_and_truncate_frames(raw_df, adj_df, ticker, end_date)
        provenance = f"local_csv:{local_csv_dir}"
    else:
        logger.info("Fetching %s full history from Yahoo Finance via yfinance...", ticker)
        tk = yf.Ticker(ticker)
        raw_hist = tk.history(period="max", auto_adjust=False, actions=True)
        adj_hist = tk.history(period="max", auto_adjust=True, actions=False)
        raw_df, adj_df = _normalize_yfinance_frames(raw_hist, adj_hist, ticker, end_date)
        provenance = "Yahoo via yfinance"

    raw_path = v3_data_dir / raw_name
    adj_path = v3_data_dir / adj_name
    raw_df.to_csv(raw_path, index=False)
    adj_df.to_csv(adj_path, index=False)

    raw_sha = compute_sha256(raw_path)
    adj_sha = compute_sha256(adj_path)

    ticker_meta = {
        "first_date": str(raw_df["date"].iloc[0]),
        "last_date": str(raw_df["date"].iloc[-1]),
        "row_count": int(len(raw_df)),
        "raw_file": raw_name,
        "raw_sha256": raw_sha,
        "adj_file": adj_name,
        "adj_sha256": adj_sha,
        "provenance": provenance,
    }
    file_entries = {
        raw_name: {
            "ticker": ticker,
            "series_type": "raw_unadjusted_with_actions",
            "row_count": int(len(raw_df)),
            "first_date": str(raw_df["date"].iloc[0]),
            "last_date": str(raw_df["date"].iloc[-1]),
            "sha256": raw_sha,
            "dividends_sum": float(raw_df["dividends"].sum()),
            "stock_splits_sum": float(raw_df["stock_splits"].sum()),
        },
        adj_name: {
            "ticker": ticker,
            "series_type": "total_return_adjusted",
            "row_count": int(len(adj_df)),
            "first_date": str(adj_df["date"].iloc[0]),
            "last_date": str(adj_df["date"].iloc[-1]),
            "sha256": adj_sha,
        },
    }
    return ticker_meta, file_entries


def build_v3_dataset(
    v2_data_dir: Path = DEFAULT_V2_DATA_DIR,
    v3_data_dir: Path = DEFAULT_V3_DATA_DIR,
    end_date: str = LOCKED_END_DATE,
    local_csv_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble v3/data/ (SPY, SHY verbatim from v2 + EFA, IWM fetched) and write MANIFEST.json."""
    v3_data_dir.mkdir(parents=True, exist_ok=True)
    with open(v2_data_dir / "MANIFEST.json", "r", encoding="utf-8") as fh:
        v2_manifest = json.load(fh)

    source_name = (
        f"v2 frozen SPY/SHY + local CSV ({local_csv_dir}) EFA/IWM"
        if local_csv_dir is not None
        else "v2 frozen SPY/SHY + Yahoo via yfinance EFA/IWM"
    )
    manifest: dict[str, Any] = {
        "source_name": source_name,
        "locked_end_date": end_date,
        "fetch_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "yfinance_version": None if local_csv_dir is not None else getattr(yf, "__version__", "unknown"),
        "v2_manifest_sha256": compute_sha256(v2_data_dir / "MANIFEST.json"),
        "tickers": {},
        "files": {},
    }

    for ticker in ("SPY", "SHY"):
        t_meta, f_entries = _copy_verified_v2_ticker(ticker, v2_data_dir, v3_data_dir, v2_manifest)
        manifest["tickers"][ticker] = t_meta
        manifest["files"].update(f_entries)

    for ticker in ("EFA", "IWM"):
        t_meta, f_entries = fetch_or_load_ticker(
            ticker, v3_data_dir, end_date=end_date, local_csv_dir=local_csv_dir
        )
        manifest["tickers"][ticker] = t_meta
        manifest["files"].update(f_entries)

    manifest_path = v3_data_dir / "MANIFEST.json"
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, allow_nan=False)
        fh.write("\n")

    logger.info("Wrote %s (SHA-256: %s)", manifest_path, compute_sha256(manifest_path))
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build frozen Genesis v3 dataset and MANIFEST.json")
    parser.add_argument("--v2-data-dir", type=Path, default=DEFAULT_V2_DATA_DIR)
    parser.add_argument("--v3-data-dir", type=Path, default=DEFAULT_V3_DATA_DIR)
    parser.add_argument("--end-date", type=str, default=LOCKED_END_DATE)
    parser.add_argument("--local-csv-dir", type=Path, default=None)
    args = parser.parse_args()
    build_v3_dataset(
        v2_data_dir=args.v2_data_dir,
        v3_data_dir=args.v3_data_dir,
        end_date=args.end_date,
        local_csv_dir=args.local_csv_dir,
    )


if __name__ == "__main__":
    main()
