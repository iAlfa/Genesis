"""Shared performance and cost utilities for Genesis Track A/B/C stress tests."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR: float = 252.0


def apply_annual_drag(returns: pd.Series, annual_drag_rate: float) -> pd.Series:
    """Apply an annualized compound drag (e.g. TER, borrow, or tax drag) across 252 days/yr."""
    if annual_drag_rate <= 0.0:
        return returns.copy()
    daily_factor = (1.0 - annual_drag_rate) ** (1.0 / TRADING_DAYS_PER_YEAR)
    net = (1.0 + returns.astype(float)) * daily_factor - 1.0
    net.name = returns.name
    return net


def compute_perf_metrics(returns: pd.Series, rf: pd.Series) -> dict[str, float | int]:
    """Compute CAGR, annualized volatility, Max DD, Excess Sharpe, and Sortino."""
    if len(returns) == 0:
        raise ValueError("returns must be non-empty")
    arr = returns.to_numpy(dtype=float)
    rf_arr = rf.reindex(returns.index).ffill().bfill().to_numpy(dtype=float)
    n = len(arr)

    nav = np.cumprod(1.0 + arr)
    cagr = float(nav[-1] ** (TRADING_DAYS_PER_YEAR / float(n)) - 1.0)
    ann_vol = float(np.std(arr, ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR)) if n >= 2 else 0.0

    peaks = np.maximum(1.0, np.maximum.accumulate(nav))
    max_dd = float(np.max((peaks - nav) / peaks))

    excess = arr - rf_arr
    ex_mean = float(np.mean(excess))
    ex_std = float(np.std(excess, ddof=1)) if n >= 2 else 0.0
    excess_sharpe = (
        float((ex_mean / ex_std) * math.sqrt(TRADING_DAYS_PER_YEAR)) if ex_std > 1e-12 else 0.0
    )
    downside = float(np.sqrt(np.mean(np.minimum(excess, 0.0) ** 2)))
    sortino = (
        float((ex_mean / downside) * math.sqrt(TRADING_DAYS_PER_YEAR))
        if downside > 1e-12
        else 0.0
    )
    calmar = float(cagr / max_dd) if max_dd > 1e-12 else 0.0

    return {
        "days": int(n),
        "cagr": cagr,
        "ann_vol": ann_vol,
        "max_dd": max_dd,
        "excess_sharpe": excess_sharpe,
        "sortino": sortino,
        "calmar": calmar,
    }


def slice_metrics(
    returns: pd.Series,
    rf: pd.Series,
    start_date: str,
    end_date: str,
) -> dict[str, float | int] | None:
    """Compute performance metrics over a [start_date, end_date] slice if >= 20 rows exist."""
    idx_str = returns.index.astype(str)
    mask = (idx_str >= start_date) & (idx_str <= end_date)
    sub = returns.loc[mask]
    if len(sub) < 20:
        return None
    return compute_perf_metrics(sub, rf.loc[sub.index])


def parse_ken_french_first_table(csv_text: str) -> pd.DataFrame:
    """Parse first value-weighted daily table from a Ken French CSV, handling missing sentinels."""
    lines = csv_text.splitlines()
    header_idx: int | None = None
    for i in range(len(lines) - 1):
        nxt = lines[i + 1].strip()
        if lines[i].lstrip().startswith(",") and len(nxt) >= 8 and nxt[:8].isdigit():
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("Missing Ken French header/data block")
    cols = [c.strip() for c in lines[header_idx].split(",")[1:]]
    dates: list[str] = []
    rows: list[list[float]] = []
    for ln in lines[header_idx + 1 :]:
        s = ln.strip()
        if not s or len(s) < 8 or not s[:8].isdigit():
            break
        parts = [p.strip() for p in s.split(",")]
        vals: list[float] = []
        for tok in parts[1 : 1 + len(cols)]:
            v = float(tok)
            vals.append(float("nan") if (abs(v + 99.99) < 1e-6 or abs(v + 999.0) < 1e-6) else v / 100.0)
        dates.append(f"{parts[0][:4]}-{parts[0][4:6]}-{parts[0][6:8]}")
        rows.append(vals)
    df = pd.DataFrame(rows, index=dates, columns=cols, dtype=float)
    return df[~df.index.duplicated(keep="first")].sort_index()


def fetch_yahoo_closes(
    tickers: list[str],
    start_date: str,
    cache_path: Any,
    retries: int = 3,
) -> pd.DataFrame:
    """Download auto-adjusted Yahoo closes via v8 chart API with retry and CSV caching."""
    import time
    from datetime import datetime, timezone
    from pathlib import Path
    import requests

    p = Path(cache_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    series_map: dict[str, pd.Series] = {}
    if p.exists():
        cached = pd.read_csv(p, index_col=0)
        for t in tickers:
            if t in cached.columns and not cached[t].dropna().empty:
                series_map[t] = cached[t].dropna()

    p1 = int(datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    p2 = int(datetime.now(timezone.utc).timestamp()) + 86400
    session = requests.Session()
    headers = {"User-Agent": "Mozilla/5.0"}

    for t in tickers:
        if t in series_map:
            continue
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                resp = session.get(
                    f"https://query1.finance.yahoo.com/v8/finance/chart/{t}",
                    params={"period1": p1, "period2": p2, "interval": "1d"},
                    headers=headers,
                    timeout=15,
                )
                resp.raise_for_status()
                res = resp.json()["chart"]["result"][0]
                tz = res["meta"].get("exchangeTimezoneName", "UTC")
                ts = res["timestamp"]
                adj = res["indicators"]["adjclose"][0]["adjclose"]
                idx = pd.to_datetime(ts, unit="s", utc=True).tz_convert(tz).strftime("%Y-%m-%d")
                s = pd.Series(adj, index=idx, dtype=float).dropna()
                s = s[~s.index.duplicated(keep="last")]
                if not s.empty:
                    s.index.name = "date"
                    series_map[t] = s
                    break
                last_err = RuntimeError(f"Empty Yahoo v8 response for {t}")
            except Exception as exc:
                last_err = exc
            time.sleep(1.0 * (attempt + 1))
        if t not in series_map:
            raise RuntimeError(f"Failed to download {t} after {retries} attempts: {last_err}")

    out = pd.DataFrame(series_map).sort_index()
    out.index.name = "date"
    out.to_csv(p)
    return out[tickers]


