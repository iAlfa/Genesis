"""Data acquisition script for SPY and SHY daily bars.

Loads raw and total-return adjusted daily series from Yahoo Finance.
Saves raw OHLCV (auto_adjust=False), adjusted close, dividends, and splits.
Enforces that the last row is the most recent completed NYSE session
(drops any partial bar for today).
Generates v2/data/MANIFEST.json with:
- source name
- fetch time in UTC
- yfinance version
- per ticker: first date, last date, row count
- SHA256 of each CSV computed by the script itself.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sys
import numpy as np
import pandas as pd
import pandas_market_calendars as mcal
import yfinance as yf

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("fetch_daily")


def calculate_sha256(file_path: Path) -> str:
    """Compute SHA256 hex digest of a file."""
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            sha.update(chunk)
    return sha.hexdigest()


def drop_incomplete_today_bar(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Drop any partial intraday bar for today if NYSE session has not completed."""
    if df.empty:
        return df

    now_ny = pd.Timestamp.now(tz="America/New_York")
    last_date_str = str(df["date"].iloc[-1])

    nyse = mcal.get_calendar("NYSE")
    sched = nyse.schedule(start_date=last_date_str, end_date=last_date_str)

    if not sched.empty:
        market_close = sched.iloc[0]["market_close"]
        if now_ny < market_close:
            logger.info(
                f"Dropping incomplete intraday bar for {ticker} on {last_date_str} "
                f"(Current NY time: {now_ny.strftime('%Y-%m-%d %H:%M:%S %Z')}, "
                f"Market Close: {market_close.strftime('%Y-%m-%d %H:%M:%S %Z')})"
            )
            df = df.iloc[:-1].reset_index(drop=True)
    elif last_date_str == now_ny.strftime("%Y-%m-%d"):
        logger.info(f"Dropping uncompleted bar for {ticker} on today's date {last_date_str}")
        df = df.iloc[:-1].reset_index(drop=True)

    return df


def fetch_ticker_data(ticker: str, data_dir: Path) -> dict:
    """Fetch raw and adjusted daily bars for a ticker, validate, and save to CSV."""
    logger.info(f"Fetching full daily history for {ticker}...")
    t = yf.Ticker(ticker)

    # 1. Fetch raw unadjusted series
    df_raw = t.history(period="max", auto_adjust=False, actions=True)
    if df_raw is None or df_raw.empty:
        raise RuntimeError(f"CRITICAL: Failed to retrieve raw data for {ticker}. Aborting.")

    # 2. Fetch total-return adjusted series
    df_adj = t.history(period="max", auto_adjust=True, actions=False)
    if df_adj is None or df_adj.empty:
        raise RuntimeError(f"CRITICAL: Failed to retrieve adjusted data for {ticker}. Aborting.")

    # Format Date column to YYYY-MM-DD string
    df_raw.index = pd.to_datetime(df_raw.index).tz_localize(None).strftime("%Y-%m-%d")
    df_adj.index = pd.to_datetime(df_adj.index).tz_localize(None).strftime("%Y-%m-%d")

    df_raw.index.name = "date"
    df_adj.index.name = "date"

    df_raw = df_raw.reset_index()
    df_adj = df_adj.reset_index()

    # Rename columns to standard lowercase
    raw_col_map = {
        "date": "date",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Adj Close": "adj_close",
        "Volume": "volume",
        "Dividends": "dividends",
        "Stock Splits": "stock_splits",
    }
    df_raw = df_raw.rename(columns=raw_col_map)
    raw_cols = ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits"]
    missing_raw = [c for c in raw_cols if c not in df_raw.columns]
    if missing_raw:
        raise KeyError(f"Missing expected columns in raw data for {ticker}: {missing_raw}")
    df_raw = df_raw[raw_cols].sort_values("date").reset_index(drop=True)

    adj_col_map = {
        "date": "date",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    }
    df_adj = df_adj.rename(columns=adj_col_map)
    adj_cols = ["date", "open", "high", "low", "close", "volume"]
    missing_adj = [c for c in adj_cols if c not in df_adj.columns]
    if missing_adj:
        raise KeyError(f"Missing expected columns in adjusted data for {ticker}: {missing_adj}")
    df_adj = df_adj[adj_cols].sort_values("date").reset_index(drop=True)

    # Drop incomplete intraday bar for today
    df_raw = drop_incomplete_today_bar(df_raw, ticker)
    df_adj = drop_incomplete_today_bar(df_adj, ticker)

    # Validate aligned row counts
    if len(df_raw) != len(df_adj):
        raise ValueError(
            f"Row count mismatch between raw ({len(df_raw)}) and adjusted ({len(df_adj)}) for {ticker}."
        )

    # Check for NaN / null values
    if df_raw.isna().any().any():
        nan_cols = df_raw.columns[df_raw.isna().any()].tolist()
        raise ValueError(f"Unclean data: Raw data for {ticker} contains NaN values in columns: {nan_cols}")
    if df_adj.isna().any().any():
        nan_cols = df_adj.columns[df_adj.isna().any()].tolist()
        raise ValueError(f"Unclean data: Adjusted data for {ticker} contains NaN values in columns: {nan_cols}")

    # File paths
    ticker_lower = ticker.lower()
    raw_path = data_dir / f"{ticker_lower}_daily_raw.csv"
    adj_path = data_dir / f"{ticker_lower}_daily_adj.csv"

    # Save CSVs
    df_raw.to_csv(raw_path, index=False)
    df_adj.to_csv(adj_path, index=False)

    logger.info(f"Saved raw {ticker} data ({len(df_raw)} rows) -> {raw_path}")
    logger.info(f"Saved adjusted {ticker} data ({len(df_adj)} rows) -> {adj_path}")

    # Compute SHA256 checksums
    raw_sha = calculate_sha256(raw_path)
    adj_sha = calculate_sha256(adj_path)

    return {
        "ticker": ticker,
        "rows": len(df_raw),
        "first_date": df_raw["date"].iloc[0],
        "last_date": df_raw["date"].iloc[-1],
        "raw_path": raw_path,
        "adj_path": adj_path,
        "raw_sha256": raw_sha,
        "adj_sha256": adj_sha,
        "dividends_sum": float(df_raw["dividends"].sum()),
        "stock_splits_sum": float(df_raw["stock_splits"].sum()),
    }


def write_manifest(results: list, data_dir: Path) -> Path:
    """Write MANIFEST.json recording dataset provenance and integrity hashes."""
    import importlib.metadata
    try:
        yf_version = importlib.metadata.version("yfinance")
    except Exception:
        yf_version = "unknown"

    manifest_files = {}
    tickers_summary = {}

    for r in results:
        raw_name = r["raw_path"].name
        adj_name = r["adj_path"].name

        manifest_files[raw_name] = {
            "ticker": r["ticker"],
            "series_type": "raw_unadjusted_with_actions",
            "row_count": r["rows"],
            "first_date": r["first_date"],
            "last_date": r["last_date"],
            "sha256": r["raw_sha256"],
            "dividends_sum": r["dividends_sum"],
            "stock_splits_sum": r["stock_splits_sum"],
        }
        manifest_files[adj_name] = {
            "ticker": r["ticker"],
            "series_type": "total_return_adjusted",
            "row_count": r["rows"],
            "first_date": r["first_date"],
            "last_date": r["last_date"],
            "sha256": r["adj_sha256"],
        }
        tickers_summary[r["ticker"]] = {
            "first_date": r["first_date"],
            "last_date": r["last_date"],
            "row_count": r["rows"],
            "raw_file": raw_name,
            "raw_sha256": r["raw_sha256"],
            "adj_file": adj_name,
            "adj_sha256": r["adj_sha256"],
        }

    manifest = {
        "source_name": "Yahoo via yfinance",
        "fetch_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "yfinance_version": yf_version,
        "tickers": tickers_summary,
        "files": manifest_files,
    }

    manifest_path = data_dir / "MANIFEST.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    logger.info(f"Saved dataset manifest -> {manifest_path}")
    return manifest_path


def main():
    parser = argparse.ArgumentParser(description="Fetch daily bars for SPY and SHY")
    parser.add_argument("--tickers", nargs="+", default=["SPY", "SHY"], help="Tickers to fetch")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).parent / "data",
        help="Directory to save CSV files",
    )
    args = parser.parse_args()

    data_dir = args.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for ticker in args.tickers:
        try:
            res = fetch_ticker_data(ticker, data_dir)
            results.append(res)
        except Exception as e:
            logger.error(f"Failed to fetch data for {ticker}: {e}")
            sys.exit(1)

    manifest_path = write_manifest(results, data_dir)

    print("\n--- INGESTION & MANIFEST SUMMARY ---")
    print(f"Manifest written: {manifest_path}")
    for r in results:
        print(
            f"Ticker: {r['ticker']} | Rows: {r['rows']} | "
            f"Date Range: {r['first_date']} to {r['last_date']} | "
            f"Raw SHA256: {r['raw_sha256'][:16]}... | Adj SHA256: {r['adj_sha256'][:16]}..."
        )


if __name__ == "__main__":
    main()
