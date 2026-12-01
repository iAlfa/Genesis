"""Second-vendor EOD & dividend parity auditor: Tiingo vs. Yahoo Finance.

Security guarantees:
- Reads TIINGO_API_KEY strictly from environment (or local gitignored `.env`).
- Fails closed if the token is missing, empty, or still set to a placeholder.
- Sends the token ONLY via HTTP `Authorization: Token <key>` header (never URL).
- Scrubs the token from any error message before raising or printing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
import yfinance as yf

DEFAULT_TICKERS: tuple[str, ...] = (
    "SPY",
    "SHY",
    "SGOV",
    "AGG",
    "IEF",
    "GLD",
    "TLT",
    "EFA",
    "IWM",
)
DEFAULT_RETURN_TOL_BPS: float = 5.0
DEFAULT_OPEN_RATIO_TOL: float = 1e-3
DEFAULT_DIV_DOLLAR_TOL: float = 0.005
DEFAULT_SPLIT_TOL: float = 1e-4

_PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "your_tiingo",
    "placeholder",
    "changeme",
    "replace_me",
    "example",
)


def sanitize_secret(text: str, secret: str) -> str:
    """Replace any occurrence of `secret` in `text` with `[REDACTED]`."""
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _read_key_from_dotenv(dotenv_path: Path, key_name: str) -> str | None:
    if not dotenv_path.is_file():
        return None
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() != key_name:
            continue
        val = v.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1].strip()
        return val
    return None


def get_tiingo_api_key(dotenv_path: Path | None = Path(".env")) -> str:
    """Resolve TIINGO_API_KEY from env (preferred) or local `.env`; fail closed."""
    token = (os.environ.get("TIINGO_API_KEY") or "").strip()
    if not token and dotenv_path is not None:
        token = (_read_key_from_dotenv(dotenv_path, "TIINGO_API_KEY") or "").strip()
    if not token:
        raise RuntimeError(
            "Missing TIINGO_API_KEY. Set it in your environment, GitHub Actions "
            "Secrets, or a local gitignored `.env` file (see `.env.example`)."
        )
    lowered = token.lower()
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        raise RuntimeError(
            "TIINGO_API_KEY is still set to a placeholder value. Replace it with "
            "your real token from https://api.tiingo.com/account/api/token."
        )
    return token


def fetch_tiingo_eod(
    ticker: str,
    start_date: str,
    end_date: str | None,
    api_key: str,
    session: Any | None = None,
    timeout: int = 30,
) -> pd.DataFrame:
    """Fetch dividend/split-adjusted EOD bars from Tiingo REST API."""
    clean_ticker = ticker.strip().upper()
    url = f"https://api.tiingo.com/tiingo/daily/{clean_ticker}/prices"
    params: dict[str, str] = {"startDate": start_date}
    if end_date:
        params["endDate"] = end_date
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Token {api_key}",
    }
    client = session if session is not None else requests.Session()
    try:
        resp = client.get(url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001 - sanitize before re-raising
        raise RuntimeError(
            f"Tiingo fetch failed for {clean_ticker}: {sanitize_secret(str(exc), api_key)}"
        ) from None

    if not isinstance(payload, list) or len(payload) == 0:
        raise ValueError(f"Tiingo returned empty EOD payload for {clean_ticker}")

    rows: list[dict[str, Any]] = []
    for item in payload:
        dt_str = str(item["date"])[:10]
        rows.append(
            {
                "date": dt_str,
                "adj_open": float(item["adjOpen"]),
                "adj_close": float(item["adjClose"]),
                "dividend": float(item.get("divCash", 0.0) or 0.0),
                "split_factor": float(item.get("splitFactor", 1.0) or 1.0),
            }
        )
    df = pd.DataFrame(rows).drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    return df


def fetch_yahoo_eod(
    ticker: str,
    start_date: str,
    end_date: str | None = None,
) -> pd.DataFrame:
    """Fetch Yahoo Finance EOD bars with explicit Adj Close, adj_open, Dividends, Splits."""
    clean_ticker = ticker.strip().upper()
    yf_end: str | None = None
    if end_date:
        end_dt = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
        yf_end = end_dt.strftime("%Y-%m-%d")

    hist = yf.Ticker(clean_ticker).history(
        start=start_date,
        end=yf_end,
        auto_adjust=False,
        actions=True,
    )
    if hist.empty:
        raise ValueError(f"Yahoo Finance returned empty EOD history for {clean_ticker}")

    idx = pd.to_datetime(hist.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    dates = idx.strftime("%Y-%m-%d")

    raw_open = hist["Open"].astype(float).to_numpy()
    raw_close = hist["Close"].astype(float).to_numpy()
    adj_close = hist["Adj Close"].astype(float).to_numpy()
    adj_open = raw_open * (adj_close / raw_close)

    divs = (
        hist["Dividends"].astype(float).to_numpy()
        if "Dividends" in hist.columns
        else np.zeros(len(hist), dtype=float)
    )
    raw_splits = (
        hist["Stock Splits"].astype(float).to_numpy()
        if "Stock Splits" in hist.columns
        else np.zeros(len(hist), dtype=float)
    )
    split_factor = np.where(raw_splits == 0.0, 1.0, raw_splits)

    df = pd.DataFrame(
        {
            "date": dates,
            "adj_open": adj_open,
            "adj_close": adj_close,
            "dividend": divs,
            "split_factor": split_factor,
        }
    )
    df = df.dropna(subset=["adj_open", "adj_close"])
    if end_date:
        df = df[df["date"] <= end_date]
    df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    return df


def compare_vendor_frames(
    ticker: str,
    yahoo_df: pd.DataFrame,
    tiingo_df: pd.DataFrame,
    return_tol_bps: float = DEFAULT_RETURN_TOL_BPS,
    open_ratio_tol: float = DEFAULT_OPEN_RATIO_TOL,
    div_dollar_tol: float = DEFAULT_DIV_DOLLAR_TOL,
    split_tol: float = DEFAULT_SPLIT_TOL,
) -> dict[str, Any]:
    """Run dual-vendor return, open-ratio, dividend, split, and date parity checks."""
    yh = yahoo_df.drop_duplicates(subset=["date"]).sort_values("date").set_index("date")
    ti = tiingo_df.drop_duplicates(subset=["date"]).sort_values("date").set_index("date")

    yh_dates = set(yh.index)
    ti_dates = set(ti.index)
    overlap_dates = sorted(yh_dates & ti_dates)

    if len(overlap_dates) < 2:
        return {
            "ticker": ticker,
            "status": "FAIL",
            "failure_reasons": [f"Insufficient overlapping dates ({len(overlap_dates)})"],
            "overlap_days": len(overlap_dates),
            "first_overlap_date": overlap_dates[0] if overlap_dates else None,
            "last_overlap_date": overlap_dates[-1] if overlap_dates else None,
            "yahoo_only_dates": sorted(yh_dates - ti_dates),
            "tiingo_only_dates": sorted(ti_dates - yh_dates),
            "return_corr": None,
            "median_ret_diff_bps": None,
            "p99_ret_diff_bps": None,
            "max_ret_diff_bps": None,
            "days_over_return_tol": 0,
            "worst_return_outliers": [],
            "max_adj_open_rel_diff": None,
            "matched_div_dates": 0,
            "tiingo_only_div_dates": [],
            "yahoo_only_div_dates": [],
            "div_amount_mismatches": [],
            "split_mismatches": [],
        }

    first_ov, last_ov = overlap_dates[0], overlap_dates[-1]
    yh_window_dates = {d for d in yh_dates if first_ov <= d <= last_ov}
    ti_window_dates = {d for d in ti_dates if first_ov <= d <= last_ov}
    yahoo_only_dates = sorted(yh_window_dates - ti_window_dates)
    tiingo_only_dates = sorted(ti_window_dates - yh_window_dates)
    # Also note tail/head gaps outside overlap if total date sets differ
    outside_yh = sorted(yh_dates - ti_dates - set(yahoo_only_dates))
    outside_ti = sorted(ti_dates - yh_dates - set(tiingo_only_dates))
    all_yh_only = sorted(set(yahoo_only_dates) | set(outside_yh))
    all_ti_only = sorted(set(tiingo_only_dates) | set(outside_ti))

    yh_ov = yh.loc[overlap_dates]
    ti_ov = ti.loc[overlap_dates]

    ret_yh = yh_ov["adj_close"].astype(float).pct_change().iloc[1:]
    ret_ti = ti_ov["adj_close"].astype(float).pct_change().iloc[1:]
    diff_bps = (ret_yh - ret_ti).abs() * 10000.0

    if float(ret_yh.std(ddof=1)) > 1e-12 and float(ret_ti.std(ddof=1)) > 1e-12:
        ret_corr = float(ret_yh.corr(ret_ti))
    else:
        ret_corr = 1.0 if float(diff_bps.max()) < 1e-9 else 0.0

    over_mask = diff_bps > return_tol_bps
    days_over = int(over_mask.sum())
    worst_idx = diff_bps.sort_values(ascending=False).head(5)
    worst_outliers = [
        {
            "date": str(dt),
            "yahoo_ret_bps": round(float(ret_yh.loc[dt]) * 10000.0, 4),
            "tiingo_ret_bps": round(float(ret_ti.loc[dt]) * 10000.0, 4),
            "abs_diff_bps": round(float(val), 4),
        }
        for dt, val in worst_idx.items()
        if float(val) > 0.0
    ]

    # Adjusted open-to-close ratio parity (independent check of A6 precondition)
    yh_oc = yh_ov["adj_open"].astype(float) / yh_ov["adj_close"].astype(float)
    ti_oc = ti_ov["adj_open"].astype(float) / ti_ov["adj_close"].astype(float)
    open_rel_diff = ((yh_oc - ti_oc).abs() / ti_oc.abs().clip(lower=1e-12)).max()
    max_adj_open_rel_diff = float(open_rel_diff)

    # Dividend ex-date & amount parity on overlapping calendar span
    yh_div_map = {
        str(dt): float(val)
        for dt, val in yh_ov["dividend"].astype(float).items()
        if float(val) > 1e-8
    }
    ti_div_map = {
        str(dt): float(val)
        for dt, val in ti_ov["dividend"].astype(float).items()
        if float(val) > 1e-8
    }
    matched_divs = sorted(set(yh_div_map) & set(ti_div_map))
    tiingo_only_divs = sorted(set(ti_div_map) - set(yh_div_map))
    yahoo_only_divs = sorted(set(yh_div_map) - set(ti_div_map))
    div_amount_mismatches = [
        {
            "date": dt,
            "yahoo_div": round(yh_div_map[dt], 6),
            "tiingo_div": round(ti_div_map[dt], 6),
            "abs_diff": round(abs(yh_div_map[dt] - ti_div_map[dt]), 6),
        }
        for dt in matched_divs
        if abs(yh_div_map[dt] - ti_div_map[dt]) > div_dollar_tol
    ]

    # Split parity on overlapping calendar span
    split_mismatches: list[dict[str, Any]] = []
    for dt in overlap_dates:
        ys = float(yh_ov.loc[dt, "split_factor"])
        ts = float(ti_ov.loc[dt, "split_factor"])
        if abs(ys - ts) > split_tol:
            split_mismatches.append({"date": str(dt), "yahoo_split": ys, "tiingo_split": ts})

    reasons: list[str] = []
    if all_yh_only:
        reasons.append(f"{len(all_yh_only)} Yahoo-only dates")
    if all_ti_only:
        reasons.append(f"{len(all_ti_only)} Tiingo-only dates")
    if days_over > 0:
        reasons.append(
            f"{days_over} days exceeded {return_tol_bps:.1f} bps return tol "
            f"(max {float(diff_bps.max()):.2f} bps)"
        )
    if not math.isfinite(max_adj_open_rel_diff) or max_adj_open_rel_diff > open_ratio_tol:
        reasons.append(
            f"max adj_open/adj_close rel diff {max_adj_open_rel_diff:.6f} > {open_ratio_tol}"
        )
    if tiingo_only_divs:
        reasons.append(f"{len(tiingo_only_divs)} Tiingo-only dividend ex-dates (missing in Yahoo)")
    if yahoo_only_divs:
        reasons.append(f"{len(yahoo_only_divs)} Yahoo-only dividend ex-dates")
    if div_amount_mismatches:
        reasons.append(f"{len(div_amount_mismatches)} dividend dollar mismatches > ${div_dollar_tol}")
    if split_mismatches:
        reasons.append(f"{len(split_mismatches)} split mismatches")

    return {
        "ticker": ticker,
        "status": "PASS" if not reasons else "FAIL",
        "failure_reasons": reasons,
        "overlap_days": len(overlap_dates),
        "first_overlap_date": first_ov,
        "last_overlap_date": last_ov,
        "yahoo_only_dates": all_yh_only,
        "tiingo_only_dates": all_ti_only,
        "return_corr": round(ret_corr, 8),
        "median_ret_diff_bps": round(float(diff_bps.median()), 4),
        "p99_ret_diff_bps": round(float(diff_bps.quantile(0.99)), 4),
        "max_ret_diff_bps": round(float(diff_bps.max()), 4),
        "days_over_return_tol": days_over,
        "worst_return_outliers": worst_outliers,
        "max_adj_open_rel_diff": round(max_adj_open_rel_diff, 8),
        "matched_div_dates": len(matched_divs),
        "tiingo_only_div_dates": tiingo_only_divs,
        "yahoo_only_div_dates": yahoo_only_divs,
        "div_amount_mismatches": div_amount_mismatches,
        "split_mismatches": split_mismatches,
    }


def render_parity_markdown(
    results: list[dict[str, Any]],
    start_date: str,
    end_date: str | None,
) -> str:
    """Render human-readable Markdown parity report (never contains secrets)."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    pass_count = sum(1 for r in results if r["status"] == "PASS")
    lines = [
        "# Genesis Data Foundation — Tiingo vs. Yahoo Finance Parity Report",
        "",
        f"- **Generated (UTC):** `{ts}`",
        f"- **Requested Window:** `{start_date}` to `{end_date or 'latest'}`",
        f"- **Summary:** `{pass_count}/{len(results)}` tickers `PASS`",
        "",
        "| Ticker | Status | Overlap Days | Span | Ret Corr | P99 Diff (bps) | Max Diff (bps) | Days > Tol | Max Open Rel Diff | Div Matched | Missing Yahoo Divs | Split Diffs |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        span = f"`{r['first_overlap_date']}..{r['last_overlap_date']}`"
        corr = f"{r['return_corr']:.6f}" if r["return_corr"] is not None else "N/A"
        p99 = f"{r['p99_ret_diff_bps']:.2f}" if r["p99_ret_diff_bps"] is not None else "N/A"
        mx = f"{r['max_ret_diff_bps']:.2f}" if r["max_ret_diff_bps"] is not None else "N/A"
        op = f"{r['max_adj_open_rel_diff']:.2e}" if r["max_adj_open_rel_diff"] is not None else "N/A"
        lines.append(
            f"| {r['ticker']} | **{r['status']}** | {r['overlap_days']} | {span} | "
            f"{corr} | {p99} | {mx} | {r['days_over_return_tol']} | {op} | "
            f"{r['matched_div_dates']} | {len(r['tiingo_only_div_dates'])} | {len(r['split_mismatches'])} |"
        )

    failures = [r for r in results if r["status"] != "PASS"]
    if failures:
        lines.extend(["", "## Discrepancy Diagnostics", ""])
        for r in failures:
            lines.append(f"### {r['ticker']} (`{r['status']}`)")
            for reason in r["failure_reasons"]:
                lines.append(f"- {reason}")
            if r["tiingo_only_div_dates"]:
                sample = ", ".join(r["tiingo_only_div_dates"][-10:])
                lines.append(f"- **Tiingo-only dividend ex-dates (up to 10 latest):** `{sample}`")
            if r["worst_return_outliers"]:
                top = r["worst_return_outliers"][0]
                lines.append(
                    f"- **Worst return outlier:** `{top['date']}` "
                    f"(Yahoo `{top['yahoo_ret_bps']:.2f} bps` vs Tiingo `{top['tiingo_ret_bps']:.2f} bps`, "
                    f"abs diff `{top['abs_diff_bps']:.2f} bps`)"
                )
            lines.append("")
    return "\n".join(lines) + "\n"


def run_parity_audit(
    tickers: list[str],
    start_date: str,
    end_date: str | None,
    out_dir: Path,
    return_tol_bps: float = DEFAULT_RETURN_TOL_BPS,
) -> list[dict[str, Any]]:
    """Run live Tiingo vs. Yahoo Finance parity audit and save JSON + Markdown reports."""
    api_key = get_tiingo_api_key()
    out_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    results: list[dict[str, Any]] = []
    for raw_ticker in tickers:
        ticker = raw_ticker.strip().upper()
        if not ticker:
            continue
        ti_df = fetch_tiingo_eod(ticker, start_date, end_date, api_key=api_key, session=session)
        yh_df = fetch_yahoo_eod(ticker, start_date, end_date)
        results.append(compare_vendor_frames(ticker, yh_df, ti_df, return_tol_bps=return_tol_bps))

    json_path = out_dir / "tiingo_parity_report.json"
    md_path = out_dir / "tiingo_parity_report.md"
    json_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_parity_markdown(results, start_date, end_date), encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Yahoo Finance vs. Tiingo EOD parity.")
    parser.add_argument(
        "--tickers",
        default=",".join(DEFAULT_TICKERS),
        help="Comma-separated ETF tickers (default: core + v5 candidates)",
    )
    parser.add_argument("--start-date", default="2006-01-01", help="Start date YYYY-MM-DD")
    parser.add_argument("--end-date", default="", help="Optional end date YYYY-MM-DD")
    parser.add_argument(
        "--out-dir",
        default="data_foundation/results",
        help="Output directory for JSON and Markdown parity reports",
    )
    parser.add_argument(
        "--return-tol-bps",
        type=float,
        default=DEFAULT_RETURN_TOL_BPS,
        help="Max allowed daily adjusted return discrepancy in bps (default: 5.0)",
    )
    args = parser.parse_args(argv)
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    results = run_parity_audit(
        tickers=tickers,
        start_date=args.start_date,
        end_date=args.end_date.strip() or None,
        out_dir=Path(args.out_dir),
        return_tol_bps=args.return_tol_bps,
    )
    passed = sum(1 for r in results if r["status"] == "PASS")
    print(f"Tiingo parity audit complete: {passed}/{len(results)} tickers PASS -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
