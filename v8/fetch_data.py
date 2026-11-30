"""Deterministic Gate 1B data fetcher for Genesis v8 Sleeve 2 (SPEC_v8.0.md).

Fetches:
- PRIMARY 12 multi-asset non-K1 ETFs (SPY, VGK, EEM, IEF, TIP, MBB, HYG, LQD, VNQ, GLD, SLV, XLE) + SHV + SGOV
- Sealed OOS_V8_GLOBAL 12 completely untouched ETFs (IJR, EWL, EWY, TLH, BLV, BIV, IGIB, PFF, IYR, IXC, MXI, PHO)
  from Tiingo EOD REST API (primary, 26 total calls <= 50/hr quota) + Yahoo Finance secondary parity check
- 12 USD Accumulating LSE UCITS Multi-Asset Mirror ETFs (CSPX.L, IWDA.L, EIMI.L, CBU0.L, IDTP.L, DTLA.L,
  LQDA.L, IHYA.L, IGLN.L, ISLN.L, IUES.L, IB01.L) from Yahoo Finance (2019-02-20..2026-11-27)
- Frozen v3 reference copies (ref_spy_daily_adj.csv, ref_shy_daily_adj.csv) verified via SHA-256 BEFORE copying
- Unified SHA-256 MANIFEST.json (ZERO strategy computations or peeking)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import yfinance as yf
from curl_cffi import requests as cf_requests

from v8.data_loader import ticker_to_filename
from v8.v3_reference import FROZEN_V3_SHY_SHA256, FROZEN_V3_SPY_SHA256
from v8.validation import atomic_write_text, sanitize_json, sha256_file

PRIMARY_TICKERS: tuple[str, ...] = (
    "SPY", "VGK", "EEM",
    "IEF", "TIP", "MBB",
    "HYG", "LQD", "VNQ",
    "GLD", "SLV", "XLE",
)
OOS_V8_TICKERS: tuple[str, ...] = (
    "IJR", "EWL", "EWY",
    "TLH", "BLV", "BIV",
    "IGIB", "PFF", "IYR",
    "IXC", "MXI", "PHO",
)
CASH_TICKER: str = "SHV"
SGOV_TICKER: str = "SGOV"

UCITS_RISKY_TICKERS: tuple[str, ...] = (
    "CSPX.L", "IWDA.L", "EIMI.L",
    "CBU0.L", "IDTP.L", "DTLA.L",
    "LQDA.L", "IHYA.L",
    "IGLN.L", "ISLN.L", "IUES.L",
)
UCITS_CASH_TICKER: str = "IB01.L"
UCITS_ALL_TICKERS: tuple[str, ...] = (*UCITS_RISKY_TICKERS, UCITS_CASH_TICKER)

PRIMARY_PILLAR_WEIGHTS: dict[str, float] = {t: 1.0 / 12.0 for t in PRIMARY_TICKERS}
OOS_V8_PILLAR_WEIGHTS: dict[str, float] = {t: 1.0 / 12.0 for t in OOS_V8_TICKERS}
UCITS_PILLAR_WEIGHTS: dict[str, float] = {
    "CSPX.L": 1.0 / 12.0, "IWDA.L": 1.0 / 12.0, "EIMI.L": 1.0 / 12.0,
    "CBU0.L": 1.0 / 12.0, "IDTP.L": 1.0 / 12.0, "DTLA.L": 1.0 / 12.0,
    "LQDA.L": 1.0 / 8.0,  "IHYA.L": 1.0 / 8.0,
    "IGLN.L": 1.0 / 12.0, "ISLN.L": 1.0 / 12.0, "IUES.L": 1.0 / 12.0,
}

START_DATE: str = "2007-04-11"
SGOV_START: str = "2020-06-01"
UCITS_START: str = "2019-02-20"
END_DATE: str = "2026-11-27"
YF_END_EXCLUSIVE: str = "2026-11-28"

_FETCH_RETRY_ERRORS = (OSError, RuntimeError, ValueError, KeyError, TypeError, cf_requests.RequestsError)
_METADATA_ERRORS = (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError)


def ucits_filename(ticker: str) -> str:
    return ticker_to_filename(ticker)


def _fetch_tiingo_eod(
    session: cf_requests.Session,
    ticker: str,
    start_date: str,
    end_date: str,
    api_key: str,
    retries: int = 4,
) -> pd.DataFrame:
    url = f"https://api.tiingo.com/tiingo/daily/{ticker}/prices"
    params = {"startDate": start_date, "endDate": end_date, "format": "json"}
    headers = {"Content-Type": "application/json", "Authorization": f"Token {api_key}"}
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, headers=headers, timeout=30)
            resp.raise_for_status()
            records = resp.json()
            if not isinstance(records, list) or not records:
                raise RuntimeError(f"Empty Tiingo response for {ticker}")
            rows = [
                {
                    "date": str(rec["date"])[:10],
                    "open": float(rec["adjOpen"]),
                    "high": float(rec["adjHigh"]),
                    "low": float(rec["adjLow"]),
                    "close": float(rec["adjClose"]),
                    "volume": float(rec["adjVolume"]),
                    "raw_open": float(rec["open"]),
                    "raw_high": float(rec["high"]),
                    "raw_low": float(rec["low"]),
                    "raw_close": float(rec["close"]),
                    "div_cash": float(rec.get("divCash", 0.0)),
                    "split_factor": float(rec.get("splitFactor", 1.0)),
                }
                for rec in records
            ]
            return pd.DataFrame(rows).sort_values("date").drop_duplicates("date").reset_index(drop=True)
        except _FETCH_RETRY_ERRORS as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch Tiingo EOD for {ticker}: {last_err}") from last_err


def _fetch_yahoo_history(
    ticker: str,
    start_date: str,
    end_exclusive: str,
    end_inclusive: str = END_DATE,
    retries: int = 3,
) -> tuple[pd.DataFrame, str]:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            t_obj = yf.Ticker(ticker)
            currency = ""
            try:
                currency = str(t_obj.fast_info.get("currency") or "")
            except _METADATA_ERRORS:
                currency = ""
            if not currency:
                try:
                    currency = str(t_obj.info.get("currency") or "")
                except _METADATA_ERRORS:
                    currency = ""
            hist = t_obj.history(start=start_date, end=end_exclusive, interval="1d", auto_adjust=True, actions=True)
            if hist is None or hist.empty:
                raise RuntimeError(f"Empty Yahoo history for {ticker}")
            idx_dates = [pd.Timestamp(x).strftime("%Y-%m-%d") for x in hist.index]
            out = pd.DataFrame(
                {
                    "date": idx_dates,
                    "open": hist["Open"].astype(float).to_numpy(dtype=float),
                    "high": hist["High"].astype(float).to_numpy(dtype=float),
                    "low": hist["Low"].astype(float).to_numpy(dtype=float),
                    "close": hist["Close"].astype(float).to_numpy(dtype=float),
                    "volume": hist["Volume"].astype(float).to_numpy(dtype=float),
                    "div_cash": hist["Dividends"].astype(float).to_numpy(dtype=float)
                    if "Dividends" in hist.columns
                    else np.zeros(len(hist), dtype=float),
                    "split_factor": np.where(
                        hist["Stock Splits"].astype(float).to_numpy(dtype=float) > 0.0,
                        hist["Stock Splits"].astype(float).to_numpy(dtype=float),
                        1.0,
                    )
                    if "Stock Splits" in hist.columns
                    else np.ones(len(hist), dtype=float),
                }
            )
            valid_mask = (
                (out["date"] >= start_date)
                & (out["date"] <= end_inclusive)
                & np.isfinite(out["open"])
                & np.isfinite(out["high"])
                & np.isfinite(out["low"])
                & np.isfinite(out["close"])
                & (out["open"] > 0.0)
                & (out["high"] > 0.0)
                & (out["low"] > 0.0)
                & (out["close"] > 0.0)
            )
            out = out.loc[valid_mask].sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if out.empty:
                raise RuntimeError(f"Yahoo history for {ticker} had zero valid OHLC rows")
            return out, currency
        except _FETCH_RETRY_ERRORS as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch Yahoo history for {ticker}: {last_err}") from last_err


def _compute_tiingo_yahoo_parity(tiingo_df: pd.DataFrame, yahoo_df: pd.DataFrame, ticker: str) -> dict[str, Any]:
    t_idx = tiingo_df.set_index("date")
    y_idx = yahoo_df.set_index("date")
    common = sorted(set(t_idx.index) & set(y_idx.index))
    if len(common) < 20:
        raise ValueError(f"Insufficient Tiingo-vs-Yahoo overlap for {ticker}: {len(common)}")

    tc = t_idx.loc[common, "close"].astype(float).to_numpy(dtype=float)
    yc = y_idx.loc[common, "close"].astype(float).to_numpy(dtype=float)
    tr = (tc[1:] / tc[:-1]) - 1.0
    yr = (yc[1:] / yc[:-1]) - 1.0
    abs_diff_bps = np.abs(tr - yr) * 10000.0
    max_pos = int(np.argmax(abs_diff_bps))

    t_divs = {d for d in common if float(t_idx.loc[d, "div_cash"]) > 0.0}
    y_divs = {d for d in common if float(y_idx.loc[d, "div_cash"]) > 0.0}

    return {
        "ticker": ticker,
        "common_rows": len(common),
        "first_common_date": common[0],
        "last_common_date": common[-1],
        "return_diff_p50_bps": round(float(np.quantile(abs_diff_bps, 0.50)), 4),
        "return_diff_p95_bps": round(float(np.quantile(abs_diff_bps, 0.95)), 4),
        "return_diff_p99_bps": round(float(np.quantile(abs_diff_bps, 0.99)), 4),
        "return_diff_max_bps": round(float(np.max(abs_diff_bps)), 4),
        "return_diff_max_date": common[max_pos + 1],
        "tiingo_dividend_events": len(t_divs),
        "yahoo_dividend_events": len(y_divs),
    }


def fetch_all_v8_data(data_dir: Path, v3_data_dir: Path) -> dict[str, Any]:
    api_key = os.environ.get("TIINGO_API_KEY", "").strip()
    if not api_key:
        raise OSError("TIINGO_API_KEY environment variable is required for Gate 1B fetch")

    data_dir.mkdir(parents=True, exist_ok=True)
    xnys = xcals.get_calendar("XNYS")
    expected_xnys_set = {ts.strftime("%Y-%m-%d") for ts in xnys.sessions_in_range(pd.Timestamp(START_DATE), pd.Timestamp(END_DATE))}

    parity_summary: dict[str, Any] = {"schema_version": "1.0", "window": f"{START_DATE}..{END_DATE}", "tickers": {}}
    written_csvs: list[Path] = []

    all_us = PRIMARY_TICKERS + OOS_V8_TICKERS + (CASH_TICKER, SGOV_TICKER)
    with cf_requests.Session(impersonate="chrome") as session:
        for ticker in all_us:
            t_start = SGOV_START if ticker == SGOV_TICKER else START_DATE
            t_df = _fetch_tiingo_eod(session, ticker, t_start, END_DATE, api_key)
            t_df = t_df[t_df["date"].isin(expected_xnys_set)].sort_values("date").drop_duplicates("date").reset_index(drop=True)
            y_df, y_curr = _fetch_yahoo_history(ticker, t_start, YF_END_EXCLUSIVE, END_DATE)
            p_info = _compute_tiingo_yahoo_parity(t_df, y_df, ticker)
            p_info["yahoo_currency"] = y_curr
            parity_summary["tickers"][ticker] = p_info

            csv_path = data_dir / ticker_to_filename(ticker)
            atomic_write_text(csv_path, t_df.to_csv(index=False))
            written_csvs.append(csv_path)
            time.sleep(0.15)

    # Fetch 12 USD Accumulating LSE UCITS Mirror ETFs via Yahoo Finance
    ucits_summary: dict[str, Any] = {"schema_version": "1.0", "window": f"{UCITS_START}..{END_DATE}", "tickers": {}}
    for ut in UCITS_ALL_TICKERS:
        u_df, u_curr = _fetch_yahoo_history(ut, UCITS_START, YF_END_EXCLUSIVE, END_DATE)
        div_events = int((u_df["div_cash"].to_numpy(dtype=float) > 0.0).sum())
        ucits_summary["tickers"][ut] = {
            "currency": u_curr,
            "dividend_events": div_events,
            "row_count": len(u_df),
            "first_date": str(u_df["date"].iloc[0]),
            "last_date": str(u_df["date"].iloc[-1]),
        }
        csv_path = data_dir / ucits_filename(ut)
        atomic_write_text(csv_path, u_df.to_csv(index=False))
        written_csvs.append(csv_path)
        time.sleep(0.15)

    # Verify frozen v3 reference CSVs SHA-256 BEFORE copying
    for src_name, dst_name, expected_sha in (
        ("spy_daily_adj.csv", "ref_spy_daily_adj.csv", FROZEN_V3_SPY_SHA256),
        ("shy_daily_adj.csv", "ref_shy_daily_adj.csv", FROZEN_V3_SHY_SHA256),
    ):
        src_p = v3_data_dir / src_name
        dst_p = data_dir / dst_name
        if not src_p.is_file():
            raise FileNotFoundError(f"Frozen v3 reference CSV missing: {src_p}")
        if sha256_file(src_p) != expected_sha:
            raise ValueError(f"{dst_name} SHA-256 mismatch vs frozen v3 manifest")
        shutil.copy2(src_p, dst_p)
        written_csvs.append(dst_p)

    parity_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    atomic_write_text(parity_path, json.dumps(sanitize_json(parity_summary), indent=2, allow_nan=False) + "\n")
    ucits_path = data_dir / "ucits_mirror_summary.json"
    atomic_write_text(ucits_path, json.dumps(sanitize_json(ucits_summary), indent=2, allow_nan=False) + "\n")

    manifest_files: dict[str, dict[str, Any]] = {}
    for p in sorted(written_csvs, key=lambda x: x.name):
        df_check = pd.read_csv(p)
        dates_col = df_check["date"].astype(str)
        manifest_files[p.name] = {
            "sha256": sha256_file(p),
            "row_count": len(df_check),
            "first_date": str(dates_col.iloc[0]),
            "last_date": str(dates_col.iloc[-1]),
        }

    manifest = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v8.0.md",
        "start_date": START_DATE,
        "end_date": END_DATE,
        "files": manifest_files,
        "metadata_files": {
            parity_path.name: {"sha256": sha256_file(parity_path)},
            ucits_path.name: {"sha256": sha256_file(ucits_path)},
        },
    }
    atomic_write_text(data_dir / "MANIFEST.json", json.dumps(sanitize_json(manifest), indent=2, allow_nan=False) + "\n")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Genesis v8 Gate 1B deterministic data fetcher.")
    parser.add_argument("--data-dir", type=Path, default=Path("v8/data"))
    parser.add_argument("--v3-data-dir", type=Path, default=Path("v3/data"))
    args = parser.parse_args()
    manifest = fetch_all_v8_data(args.data_dir, args.v3_data_dir)
    print(f"Genesis v8 Gate 1B fetched and locked {len(manifest['files'])} CSV files in {args.data_dir}")


if __name__ == "__main__":
    main()
