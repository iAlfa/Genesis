"""Alpaca daily bars parity verification against Yahoo Finance data.

PURPOSE:
Compares baseline Yahoo data in v2/data with Alpaca daily bars for SPY and SHY.
Evaluates frozen criteria:
- P1: Adjusted closes differ <= 0.1% on >= 99% of overlapping days.
- P2: close > SMA150, SMA200, and SMA250 signals each differ on <= 1% of days.
      SMAs are computed on each source's own adjusted closes over the overlap window
      only, compared where both are available.
      If overlap is too short to compute an SMA, records "not computable" and sets
      P2 to FAIL (never PASS by default).

SECURITY:
- APCA_API_KEY_ID and APCA_API_SECRET_KEY are read from environment variables at runtime only.
- Keys are never logged, printed, or saved to metrics files.
- API exceptions are sanitized to scrub keys, credentialed URLs, and auth headers.
"""

import argparse
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import sys
import zoneinfo
import numpy as np
import pandas as pd

NY_TZ = zoneinfo.ZoneInfo("America/New_York")
logger = logging.getLogger("parity_check")


def sanitize_message(text: str, sensitive_tokens: list[str]) -> str:
    """Scrub sensitive credentials, headers, and credentialed URLs from strings."""
    if not text:
        return ""
    clean = str(text)
    for token in sensitive_tokens:
        if token and len(token) > 0:
            clean = clean.replace(token, "[REDACTED]")
    # Scrub headers e.g. APCA-API-KEY-ID: xxx or api-key: xxx
    clean = re.sub(
        r"(?i)(APCA[-_]API[-_]KEY[-_]ID|APCA[-_]API[-_]SECRET[-_]KEY|api[-_]?key|secret[-_]?key)\s*[:=]\s*[^\s,;&]+",
        r"\1: [REDACTED]",
        clean,
    )
    # Scrub HTTP basic auth URLs (e.g. https://user:pass@host)
    clean = re.sub(r"://([^:@\s]+):([^@\s]+)@", r"://[REDACTED]:[REDACTED]@", clean)
    # Scrub query parameters
    clean = re.sub(r"(?i)([?&](?:api_key|secret|key)=)[^&\s]+", r"\1[REDACTED]", clean)
    return clean


def convert_to_ny_date(ts) -> str:
    """Convert timestamp (datetime, string, or pd.Timestamp) to America/New_York YYYY-MM-DD."""
    if isinstance(ts, str):
        if len(ts) == 10 and ts[4] == "-" and ts[7] == "-":
            return ts
        ts = pd.to_datetime(ts)

    if hasattr(ts, "to_pydatetime"):
        ts = ts.to_pydatetime()

    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ny_ts = ts.astimezone(NY_TZ)
        return ny_ts.strftime("%Y-%m-%d")

    pdt = pd.to_datetime(ts)
    if pdt.tz is None:
        pdt = pdt.tz_localize("UTC")
    return pdt.tz_convert("America/New_York").strftime("%Y-%m-%d")


def parse_alpaca_bars_response(bars_response, ticker: str) -> pd.DataFrame:
    """Parse BarSet, DataFrame, or list of bars into standard DataFrame with date and close."""
    if isinstance(bars_response, pd.DataFrame):
        df = bars_response.copy()
        if isinstance(df.index, pd.MultiIndex):
            if ticker in df.index.get_level_values(0):
                df = df.xs(ticker, level=0)
        if "close" in df.columns:
            if "date" in df.columns:
                df["date"] = df["date"].apply(convert_to_ny_date)
            elif "timestamp" in df.columns:
                df["date"] = df["timestamp"].apply(convert_to_ny_date)
            else:
                df["date"] = [convert_to_ny_date(idx) for idx in df.index]
            return df[["date", "close"]].drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)

    records = []
    bars_list = None
    if hasattr(bars_response, "data") and isinstance(bars_response.data, dict):
        bars_list = bars_response.data.get(ticker, [])
    elif hasattr(bars_response, "__getitem__"):
        try:
            bars_list = bars_response[ticker]
        except Exception:
            bars_list = []
    elif isinstance(bars_response, list):
        bars_list = bars_response

    if bars_list is not None:
        for bar in bars_list:
            ts = getattr(bar, "timestamp", None) or (bar.get("timestamp") if isinstance(bar, dict) else None)
            c = getattr(bar, "close", None) or (bar.get("close") if isinstance(bar, dict) else None)
            if ts is not None and c is not None:
                records.append({"date": convert_to_ny_date(ts), "close": float(c)})

    df_out = pd.DataFrame(records, columns=["date", "close"])
    if not df_out.empty:
        df_out = df_out.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    return df_out


def fetch_alpaca_bars(
    ticker: str,
    feed: str,
    start_date: str,
    end_date: str,
    adjustment: str,
    key_id: str,
    secret_key: str,
) -> pd.DataFrame:
    """Lazily import alpaca-py and fetch daily bars for ticker. Wraps and sanitizes API errors."""
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        from alpaca.data.enums import Adjustment, DataFeed
    except ImportError as e:
        raise RuntimeError(f"alpaca-py is required: {e}") from None

    sensitive_tokens = [k for k in [key_id, secret_key] if k]

    try:
        client = StockHistoricalDataClient(api_key=key_id, secret_key=secret_key)
        feed_enum = DataFeed.IEX if feed.lower() == "iex" else DataFeed.SIP
        adj_enum = Adjustment.RAW if adjustment.lower() == "raw" else Adjustment.ALL

        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=timezone.utc
        )

        request = StockBarsRequest(
            symbol_or_symbols=ticker,
            timeframe=TimeFrame.Day,
            start=start_dt,
            end=end_dt,
            adjustment=adj_enum,
            feed=feed_enum,
        )
        bars_response = client.get_stock_bars(request)
    except Exception as exc:
        sanitized_msg = sanitize_message(str(exc), sensitive_tokens)
        raise RuntimeError(f"Alpaca API error during fetch for {ticker} ({adjustment}): {sanitized_msg}") from None

    return parse_alpaca_bars_response(bars_response, ticker)


def load_yahoo_data(data_dir: Path, ticker: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load raw and total-return adjusted CSVs for ticker from v2/data."""
    raw_path = data_dir / f"{ticker.lower()}_daily_raw.csv"
    adj_path = data_dir / f"{ticker.lower()}_daily_adj.csv"

    if not raw_path.exists():
        raise FileNotFoundError(f"Missing raw CSV: {raw_path}")
    if not adj_path.exists():
        raise FileNotFoundError(f"Missing adjusted CSV: {adj_path}")

    df_raw = pd.read_csv(raw_path, usecols=["date", "close"]).sort_values("date").reset_index(drop=True)
    df_adj = pd.read_csv(adj_path, usecols=["date", "close"]).sort_values("date").reset_index(drop=True)
    return df_raw, df_adj


def get_manifest_last_date(manifest_path: Path, ticker: str) -> str:
    """Read last_date for ticker from MANIFEST.json."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest file: {manifest_path}")
    with open(manifest_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    if "tickers" in meta and ticker in meta["tickers"] and "last_date" in meta["tickers"][ticker]:
        return meta["tickers"][ticker]["last_date"]
    if "files" in meta:
        for f_info in meta["files"].values():
            if f_info.get("ticker") == ticker and "last_date" in f_info:
                return f_info["last_date"]
    raise ValueError(f"Ticker {ticker} last_date not found in manifest")


def evaluate_close_diffs(df_yahoo: pd.DataFrame, df_alpaca: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Compute close differences on overlapping dates."""
    merged = pd.merge(
        df_yahoo[["date", "close"]].rename(columns={"close": "close_yahoo"}),
        df_alpaca[["date", "close"]].rename(columns={"close": "close_alpaca"}),
        on="date",
        how="inner",
    ).sort_values("date").reset_index(drop=True)

    n_overlap = len(merged)
    if n_overlap == 0:
        return {
            "overlap_rows": 0,
            "pct_days_differing_gt_0_1": 100.0,
            "max_diff_pct": 0.0,
            "max_diff_date": None,
            "dates_differing_gt_0_5_count": 0,
            "dates_differing_gt_0_5": [],
        }, merged

    y_vals = merged["close_yahoo"].values
    a_vals = merged["close_alpaca"].values

    with np.errstate(divide="ignore", invalid="ignore"):
        denom = np.where(y_vals == 0, 1e-9, y_vals)
        diff_pct = np.abs(a_vals - y_vals) / np.abs(denom) * 100.0

    merged["diff_pct"] = diff_pct
    count_gt_0_1 = int(np.sum(diff_pct > 0.1))
    pct_gt_0_1 = round(float(count_gt_0_1 / n_overlap * 100.0), 4)

    max_idx = int(np.argmax(diff_pct))
    max_diff_pct = round(float(diff_pct[max_idx]), 4)
    max_diff_date = str(merged.loc[max_idx, "date"])

    dates_gt_0_5_all = merged.loc[diff_pct > 0.5, "date"].tolist()
    dates_gt_0_5_count = len(dates_gt_0_5_all)
    dates_gt_0_5_capped = dates_gt_0_5_all[:200]

    metrics = {
        "overlap_rows": n_overlap,
        "pct_days_differing_gt_0_1": pct_gt_0_1,
        "max_diff_pct": max_diff_pct,
        "max_diff_date": max_diff_date,
        "dates_differing_gt_0_5_count": dates_gt_0_5_count,
        "dates_differing_gt_0_5": dates_gt_0_5_capped,
    }
    return metrics, merged


def evaluate_sma_signals(df_merged_adj: pd.DataFrame, windows: list[int] = [150, 200, 250]) -> tuple[dict, bool]:
    """Compute SMA signals on overlap window only, record days compared and mismatches."""
    sma_metrics = {}
    p2_pass = True
    n_overlap = len(df_merged_adj)

    yahoo_closes = df_merged_adj["close_yahoo"].values
    alpaca_closes = df_merged_adj["close_alpaca"].values

    for w in windows:
        key = f"SMA{w}"
        if n_overlap < w:
            sma_metrics[key] = {
                "window": w,
                "days_compared": "not computable",
                "mismatch_count": "not computable",
                "mismatch_pct": "not computable",
                "pass": False,
            }
            p2_pass = False
            continue

        yahoo_sma = pd.Series(yahoo_closes).rolling(window=w).mean().values
        alpaca_sma = pd.Series(alpaca_closes).rolling(window=w).mean().values

        # Days where both are available: from index w - 1 to n_overlap - 1
        days_compared = n_overlap - w + 1
        y_slice = yahoo_closes[w - 1:]
        a_slice = alpaca_closes[w - 1:]
        y_sma_slice = yahoo_sma[w - 1:]
        a_sma_slice = alpaca_sma[w - 1:]

        yahoo_signal = y_slice > y_sma_slice
        alpaca_signal = a_slice > a_sma_slice

        mismatches = int(np.sum(yahoo_signal != alpaca_signal))
        mismatch_pct = round(float(mismatches / days_compared * 100.0), 4)
        passed = bool(mismatch_pct <= 1.0)

        if not passed:
            p2_pass = False

        sma_metrics[key] = {
            "window": w,
            "days_compared": days_compared,
            "mismatch_count": mismatches,
            "mismatch_pct": mismatch_pct,
            "pass": passed,
        }

    return sma_metrics, p2_pass


def compute_parity_for_ticker(
    ticker: str,
    feed: str,
    df_yahoo_raw: pd.DataFrame,
    df_yahoo_adj: pd.DataFrame,
    df_alpaca_raw: pd.DataFrame,
    df_alpaca_adj: pd.DataFrame,
) -> dict:
    """Run full parity check for a single ticker."""
    alpaca_first_date = str(df_alpaca_adj["date"].iloc[0]) if not df_alpaca_adj.empty else None
    alpaca_last_date = str(df_alpaca_adj["date"].iloc[-1]) if not df_alpaca_adj.empty else None

    adj_metrics, merged_adj = evaluate_close_diffs(df_yahoo_adj, df_alpaca_adj)
    raw_metrics, _ = evaluate_close_diffs(df_yahoo_raw, df_alpaca_raw)

    n_overlap = adj_metrics["overlap_rows"]

    # P1: adjusted closes differ <= 0.1% on >= 99% of overlapping days
    p1_pass = bool(n_overlap > 0 and adj_metrics["pct_days_differing_gt_0_1"] <= 1.0)

    # P2: close>SMA150, SMA200, SMA250 signals each differ on <= 1% of days
    sma_metrics, p2_pass = evaluate_sma_signals(merged_adj, windows=[150, 200, 250])

    ticker_result = {
        "ticker": ticker,
        "feed": feed,
        "first_alpaca_date": alpaca_first_date,
        "last_alpaca_date": alpaca_last_date,
        "overlap_rows": n_overlap,
        "adjusted_close": adj_metrics,
        "raw_close": raw_metrics,
        "sma_signals": sma_metrics,
        "P1": p1_pass,
        "P2": p2_pass,
        "p1": p1_pass,
        "p2": p2_pass,
    }
    return ticker_result


def main(argv=None) -> None:
    """CLI entrypoint for parity check."""
    parser = argparse.ArgumentParser(description="Alpaca vs Yahoo daily bar parity check")
    parser.add_argument(
        "--feed",
        required=True,
        choices=["iex", "sip"],
        help="Alpaca data feed (iex or sip)",
    )
    args = parser.parse_args(argv)

    key_id = os.environ.get("APCA_API_KEY_ID")
    secret_key = os.environ.get("APCA_API_SECRET_KEY")

    if not key_id:
        sys.stderr.write("Error: Missing required environment variable APCA_API_KEY_ID\n")
        sys.exit(1)
    if not secret_key:
        sys.stderr.write("Error: Missing required environment variable APCA_API_SECRET_KEY\n")
        sys.exit(1)

    sensitive_tokens = [key_id, secret_key]

    base_dir = Path(__file__).resolve().parent
    data_dir = base_dir / "data"
    manifest_path = data_dir / "MANIFEST.json"
    output_path = base_dir / "parity_metrics.json"

    tickers = ["SPY", "SHY"]
    metrics_by_ticker = {}

    try:
        for ticker in tickers:
            last_date = get_manifest_last_date(manifest_path, ticker)
            start_date = "1993-01-01"

            df_yahoo_raw, df_yahoo_adj = load_yahoo_data(data_dir, ticker)

            df_alpaca_raw = fetch_alpaca_bars(
                ticker=ticker,
                feed=args.feed,
                start_date=start_date,
                end_date=last_date,
                adjustment="raw",
                key_id=key_id,
                secret_key=secret_key,
            )

            df_alpaca_adj = fetch_alpaca_bars(
                ticker=ticker,
                feed=args.feed,
                start_date=start_date,
                end_date=last_date,
                adjustment="all",
                key_id=key_id,
                secret_key=secret_key,
            )

            result = compute_parity_for_ticker(
                ticker=ticker,
                feed=args.feed,
                df_yahoo_raw=df_yahoo_raw,
                df_yahoo_adj=df_yahoo_adj,
                df_alpaca_raw=df_alpaca_raw,
                df_alpaca_adj=df_alpaca_adj,
            )
            metrics_by_ticker[ticker] = result

        output_payload = {
            "generation_timestamp": datetime.now(timezone.utc).isoformat(),
            "feed": args.feed,
            "tickers": metrics_by_ticker,
            "SPY": metrics_by_ticker.get("SPY"),
            "SHY": metrics_by_ticker.get("SHY"),
        }

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output_payload, f, indent=2)

        for ticker, res in metrics_by_ticker.items():
            p1_str = "PASS" if res["P1"] else "FAIL"
            p2_str = "PASS" if res["P2"] else "FAIL"
            sys.stdout.write(f"{ticker}: P1={p1_str}, P2={p2_str} (overlap: {res['overlap_rows']} bars)\n")

    except Exception as exc:
        sanitized = sanitize_message(str(exc), sensitive_tokens)
        sys.stderr.write(f"Error: {sanitized}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
