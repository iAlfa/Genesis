"""Deterministic Gate 1B data fetcher for Genesis v5 (SPEC_v5.0.md Section 3).

Fetches:
- MAIN US ETFs (SPY, IEF, GLD, BIL, SHY, SGOV) from Tiingo EOD REST API (primary)
  + Yahoo Finance secondary parity & dividend check -> v5/data/tiingo_vs_yahoo_parity_summary.json
- UCITS Mirror USD LSE ETFs (CSPX.L, IDTM.L, IGLN.L, IB01.L) from Yahoo Finance (XLON)
  -> aligned by inner date intersection with summary in v5/data/ucits_alignment_summary.json
- 45-Year Pre-ETF OOS series (FRED DGS10, DTB3 + Ken French F-F Daily) via curl_cffi
- Frozen v3 reference copies (ref_spy_daily_adj.csv, ref_shy_daily_adj.csv) verified via SHA-256
- Unified SHA-256 MANIFEST.json (ZERO strategy computations or peeking)
"""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any
import zipfile

from curl_cffi import requests as cf_requests
import exchange_calendars as xcals
import numpy as np
import pandas as pd
import yfinance as yf

from v5.v3_reference import FROZEN_V3_SHY_SHA256, FROZEN_V3_SPY_SHA256
from v5.validation import atomic_write_text, sha256_file

MAIN_TICKERS: tuple[str, ...] = ("SPY", "IEF", "GLD", "BIL", "SHY")
SGOV_TICKER: str = "SGOV"
MAIN_START: str = "2007-05-30"
SGOV_START: str = "2020-06-01"
END_DATE: str = "2026-11-27"
YF_END_EXCLUSIVE: str = "2026-11-28"

UCITS_TICKERS: tuple[str, ...] = ("CSPX.L", "IDTM.L", "IGLN.L", "IB01.L")
UCITS_START: str = "2019-02-20"

PRE_ETF_START: str = "1962-01-02"
PRE_ETF_END: str = "2007-12-31"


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
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Token {api_key}",
    }
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, headers=headers, timeout=30)
            resp.raise_for_status()
            records = resp.json()
            if not isinstance(records, list) or not records:
                raise RuntimeError(f"Empty Tiingo response for {ticker}")
            rows = []
            for rec in records:
                iso_d = str(rec["date"])[:10]
                rows.append(
                    {
                        "date": iso_d,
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
                )
            df = pd.DataFrame(rows).sort_values("date").drop_duplicates("date")
            return df.reset_index(drop=True)
        except Exception as exc:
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
            except Exception:
                currency = ""
            if not currency:
                try:
                    currency = str(t_obj.info.get("currency") or "")
                except Exception:
                    currency = ""
            hist = t_obj.history(
                start=start_date,
                end=end_exclusive,
                interval="1d",
                auto_adjust=True,
                actions=True,
            )
            if hist is None or hist.empty:
                raise RuntimeError(f"Empty Yahoo history for {ticker}")
            out = hist.copy()
            idx_dates = [pd.Timestamp(x).strftime("%Y-%m-%d") for x in out.index]
            out = pd.DataFrame(
                {
                    "date": idx_dates,
                    "open": out["Open"].astype(float).to_numpy(dtype=float),
                    "high": out["High"].astype(float).to_numpy(dtype=float),
                    "low": out["Low"].astype(float).to_numpy(dtype=float),
                    "close": out["Close"].astype(float).to_numpy(dtype=float),
                    "volume": out["Volume"].astype(float).to_numpy(dtype=float),
                    "div_cash": out["Dividends"].astype(float).to_numpy(dtype=float)
                    if "Dividends" in out.columns
                    else np.zeros(len(out), dtype=float),
                    "split_factor": np.where(
                        out["Stock Splits"].astype(float).to_numpy(dtype=float) > 0.0,
                        out["Stock Splits"].astype(float).to_numpy(dtype=float),
                        1.0,
                    )
                    if "Stock Splits" in out.columns
                    else np.ones(len(out), dtype=float),
                }
            )
            # Filter out invalid/out-of-window bars BEFORE deduplicating dates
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
            return out, currency
        except Exception as exc:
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
        "tiingo_only_dates": sorted(set(t_idx.index) - set(y_idx.index)),
        "yahoo_only_dates": sorted(set(y_idx.index) - set(t_idx.index)),
        "return_diff_p50_bps": round(float(np.quantile(abs_diff_bps, 0.50)), 4),
        "return_diff_p95_bps": round(float(np.quantile(abs_diff_bps, 0.95)), 4),
        "return_diff_p99_bps": round(float(np.quantile(abs_diff_bps, 0.99)), 4),
        "return_diff_max_bps": round(float(np.max(abs_diff_bps)), 4),
        "return_diff_max_date": common[max_pos + 1],
        "tiingo_dividend_events": len(t_divs),
        "yahoo_dividend_events": len(y_divs),
        "tiingo_only_dividend_dates": sorted(t_divs - y_divs),
        "yahoo_only_dividend_dates": sorted(y_divs - t_divs),
    }


def _fetch_fred_series(session: cf_requests.Session, series_id: str, value_col: str) -> pd.DataFrame:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    last_err: Exception | None = None
    for attempt in range(4):
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            date_col = "observation_date" if "observation_date" in df.columns else "DATE"
            df = df[[date_col, series_id]].rename(columns={date_col: "date", series_id: value_col})
            df["date"] = df["date"].astype(str).str.slice(0, 10)
            df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
            df = df.dropna(subset=[value_col])
            df = df[(df["date"] >= PRE_ETF_START) & (df["date"] <= PRE_ETF_END)]
            df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if len(df) < 10000:
                raise RuntimeError(f"Unexpectedly short FRED {series_id}: {len(df)} rows")
            return df
        except Exception as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch FRED {series_id}: {last_err}") from last_err


def _fetch_ken_french_daily(session: cf_requests.Session) -> pd.DataFrame:
    url = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"
    last_err: Exception | None = None
    for attempt in range(4):
        try:
            resp = session.get(url, timeout=45)
            resp.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                if not csv_names:
                    raise RuntimeError("No CSV found in Ken French ZIP")
                raw_text = zf.read(csv_names[0]).decode("utf-8", errors="replace")

            rows = []
            for line in raw_text.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 5 and len(parts[0]) == 8 and parts[0].isdigit():
                    raw_d = parts[0]
                    iso_d = f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]}"
                    if PRE_ETF_START <= iso_d <= PRE_ETF_END:
                        mkt_rf = float(parts[1])
                        rf = float(parts[4])
                        rows.append(
                            {
                                "date": iso_d,
                                "mkt_rf_pct": mkt_rf,
                                "rf_pct": rf,
                                "eq_total_return": (mkt_rf + rf) / 100.0,
                            }
                        )
            df = pd.DataFrame(rows).sort_values("date").drop_duplicates("date").reset_index(drop=True)
            if len(df) < 10000:
                raise RuntimeError(f"Unexpectedly short Ken French daily CSV: {len(df)} rows")
            return df
        except Exception as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch Ken French daily factors: {last_err}") from last_err


def fetch_all_v5_data(data_dir: Path, v3_data_dir: Path) -> dict[str, Any]:
    api_key = os.environ.get("TIINGO_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError("TIINGO_API_KEY environment variable is required for Gate 1B fetch")

    data_dir.mkdir(parents=True, exist_ok=True)
    session = cf_requests.Session(impersonate="chrome")

    xnys = xcals.get_calendar("XNYS")
    expected_xnys = [
        ts.strftime("%Y-%m-%d")
        for ts in xnys.sessions_in_range(pd.Timestamp(MAIN_START), pd.Timestamp(END_DATE))
    ]
    expected_xnys_set = set(expected_xnys)

    xlon = xcals.get_calendar("XLON")
    expected_xlon = [
        ts.strftime("%Y-%m-%d")
        for ts in xlon.sessions_in_range(pd.Timestamp(UCITS_START), pd.Timestamp(END_DATE))
    ]

    parity_summary: dict[str, Any] = {
        "schema_version": "1.0",
        "window": f"{MAIN_START}..{END_DATE}",
        "tickers": {},
    }

    written_csvs: list[Path] = []

    # 1. Fetch MAIN US ETFs (Tiingo primary + Yahoo parity)
    for ticker in MAIN_TICKERS + (SGOV_TICKER,):
        s_date = SGOV_START if ticker == SGOV_TICKER else MAIN_START
        t_df = _fetch_tiingo_eod(session, ticker, s_date, END_DATE, api_key)
        t_df = t_df[t_df["date"].isin(expected_xnys_set)].sort_values("date").reset_index(drop=True)
        y_df, y_curr = _fetch_yahoo_history(ticker, s_date, YF_END_EXCLUSIVE)
        p_info = _compute_tiingo_yahoo_parity(t_df, y_df, ticker)
        p_info["yahoo_currency"] = y_curr
        parity_summary["tickers"][ticker] = p_info

        csv_path = data_dir / f"{ticker.lower()}_daily_adj.csv"
        atomic_write_text(csv_path, t_df.to_csv(index=False))
        written_csvs.append(csv_path)

    # 2. Fetch USD Ireland UCITS Mirror ETFs via Yahoo Finance
    ucits_raw: dict[str, pd.DataFrame] = {}
    ucits_currencies: dict[str, str] = {}
    ucits_div_counts: dict[str, int] = {}
    for ticker in UCITS_TICKERS:
        y_df, y_curr = _fetch_yahoo_history(ticker, UCITS_START, YF_END_EXCLUSIVE, END_DATE)
        if y_curr != "USD":
            raise ValueError(f"UCITS ticker {ticker} reported currency '{y_curr}', expected 'USD'")
        ucits_raw[ticker] = y_df
        ucits_currencies[ticker] = y_curr
        ucits_div_counts[ticker] = int((y_df["div_cash"] > 0.0).sum())

    common_ucits_dates = sorted(set.intersection(*(set(df["date"]) for df in ucits_raw.values())))
    common_ucits_set = set(common_ucits_dates)
    for ticker, raw_df in ucits_raw.items():
        aligned_df = (
            raw_df[raw_df["date"].isin(common_ucits_set)]
            .sort_values("date")
            .drop_duplicates("date")
            .reset_index(drop=True)
        )
        safe_name = ticker.lower().replace(".", "_")
        csv_path = data_dir / f"{safe_name}_daily_adj.csv"
        atomic_write_text(csv_path, aligned_df.to_csv(index=False))
        written_csvs.append(csv_path)

    ucits_alignment = {
        "schema_version": "1.0",
        "window": f"{UCITS_START}..{END_DATE}",
        "xlon_expected_sessions": len(expected_xlon),
        "aligned_common_sessions": len(common_ucits_dates),
        "dropped_vs_xlon": sorted(set(expected_xlon) - common_ucits_set),
        "extra_vs_xlon": sorted(common_ucits_set - set(expected_xlon)),
        "currencies": ucits_currencies,
        "dividend_events_count": ucits_div_counts,
        "per_ticker_raw_rows": {t: int(len(df)) for t, df in ucits_raw.items()},
    }

    # 3. Fetch 45-year Pre-ETF OOS series (FRED + Ken French)
    dgs10_df = _fetch_fred_series(session, "DGS10", "dgs10_pct")
    dtb3_df = _fetch_fred_series(session, "DTB3", "dtb3_pct")
    kf_df = _fetch_ken_french_daily(session)

    for fname, df in (
        ("fred_dgs10.csv", dgs10_df),
        ("fred_dtb3.csv", dtb3_df),
        ("kf_daily_factors.csv", kf_df),
    ):
        csv_path = data_dir / fname
        atomic_write_text(csv_path, df.to_csv(index=False))
        written_csvs.append(csv_path)

    # 4. Copy frozen v3 reference CSVs cleanly and assert exact SHA-256
    for src_name, dst_name, expected_sha in (
        ("spy_daily_adj.csv", "ref_spy_daily_adj.csv", FROZEN_V3_SPY_SHA256),
        ("shy_daily_adj.csv", "ref_shy_daily_adj.csv", FROZEN_V3_SHY_SHA256),
    ):
        src_p = v3_data_dir / src_name
        dst_p = data_dir / dst_name
        if not src_p.is_file():
            raise FileNotFoundError(f"Frozen v3 reference CSV missing: {src_p}")
        shutil.copy2(src_p, dst_p)
        actual_sha = sha256_file(dst_p)
        if actual_sha != expected_sha:
            raise ValueError(f"{dst_name} SHA-256 mismatch: {actual_sha} != {expected_sha}")
        written_csvs.append(dst_p)

    # Write parity & UCITS summary JSONs before hashing
    parity_path = data_dir / "tiingo_vs_yahoo_parity_summary.json"
    ucits_align_path = data_dir / "ucits_alignment_summary.json"
    atomic_write_text(parity_path, json.dumps(parity_summary, indent=2) + "\n")
    atomic_write_text(ucits_align_path, json.dumps(ucits_alignment, indent=2) + "\n")

    # 5. Build unified SHA-256 MANIFEST.json
    manifest_files: dict[str, dict[str, Any]] = {}
    for p in sorted(written_csvs, key=lambda x: x.name):
        df_check = pd.read_csv(p)
        dates_col = df_check["date"].astype(str)
        manifest_files[p.name] = {
            "sha256": sha256_file(p),
            "row_count": int(len(df_check)),
            "first_date": str(dates_col.iloc[0]),
            "last_date": str(dates_col.iloc[-1]),
        }

    manifest = {
        "schema_version": "1.0",
        "spec_version": "SPEC_v5.0.md",
        "files": manifest_files,
        "metadata_files": {
            parity_path.name: {"sha256": sha256_file(parity_path)},
            ucits_align_path.name: {"sha256": sha256_file(ucits_align_path)},
        },
    }
    manifest_path = data_dir / "MANIFEST.json"
    atomic_write_text(manifest_path, json.dumps(manifest, indent=2) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Genesis v5 Gate 1B deterministic data fetcher")
    parser.add_argument("--data-dir", type=Path, default=Path("v5/data"))
    parser.add_argument("--v3-data-dir", type=Path, default=Path("v3/data"))
    args = parser.parse_args()

    manifest = fetch_all_v5_data(args.data_dir, args.v3_data_dir)
    print(f"Locked {len(manifest['files'])} CSV files into {args.data_dir / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
