"""Shared 100% synthetic test helpers for Genesis v8 Gate 1A tests."""

from __future__ import annotations

import numpy as np
import pandas as pd


def make_business_dates(start: str, n: int) -> list[str]:
    return [ts.strftime("%Y-%m-%d") for ts in pd.bdate_range(start=start, periods=n)]


def make_synthetic_ohlc(
    dates: list[str],
    closes: np.ndarray,
    open_ratio: float = 1.0,
    high_mult: float = 1.005,
    low_mult: float = 0.995,
) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = c * float(open_ratio)
    h = np.maximum(o, c) * float(high_mult)
    lo = np.minimum(o, c) * float(low_mult)
    return pd.DataFrame(
        {
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": np.full(len(dates), 100000.0, dtype=float),
        },
        index=pd.Index(dates, name="date"),
    )


def make_gbm_basket(
    tickers: tuple[str, ...],
    cash_ticker: str,
    dates: list[str],
    seed: int = 101,
    drift_override: dict[str, float] | None = None,
    vol_override: dict[str, float] | None = None,
) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    n = len(dates)
    out: dict[str, pd.DataFrame] = {}
    drifts = drift_override or {}
    vols = vol_override or {}
    mkt = rng.normal(0.0, 0.008, size=n)
    for idx, t in enumerate(tickers):
        mu = drifts.get(t, 0.00025 + 0.00003 * (idx % 4))
        sig = vols.get(t, 0.006 + 0.002 * (idx % 4))
        rets = mu + 0.4 * mkt + rng.normal(0.0, sig, size=n)
        rets[0] = 0.0
        c = 100.0 * np.cumprod(1.0 + np.clip(rets, -0.25, 0.25))
        out[t] = make_synthetic_ohlc(dates, c)
    cash_rets = np.full(n, 0.015 / 252.0, dtype=float)
    cash_rets[0] = 0.0
    out[cash_ticker] = make_synthetic_ohlc(dates, 100.0 * np.cumprod(1.0 + cash_rets), high_mult=1.0005, low_mult=0.9995)
    return out
