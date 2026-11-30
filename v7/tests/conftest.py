"""Shared 100%-synthetic test helpers for Genesis v7 (SPEC_v7.0.md)."""

from __future__ import annotations

import numpy as np
import pandas as pd

SYNTH_PRIMARY_TICKERS: tuple[str, ...] = (
    "SPY", "VGK", "EEM",
    "IEF", "TIP", "MBB",
    "HYG", "LQD", "VNQ",
    "GLD", "SLV", "XLE",
)
SYNTH_PRIMARY_PILLAR_WEIGHTS: dict[str, float] = {t: 1.0 / 12.0 for t in SYNTH_PRIMARY_TICKERS}


def make_business_dates(start: str = "2018-01-02", n_days: int = 120) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, periods=n_days)]


def make_synthetic_ohlcv(
    dates: list[str],
    closes: list[float] | np.ndarray,
    opens: list[float] | np.ndarray | None = None,
) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = c.copy() if opens is None else np.asarray(opens, dtype=float)
    hi = np.maximum(o, c) * 1.002
    lo = np.minimum(o, c) * 0.998
    return pd.DataFrame(
        {
            "open": o,
            "high": hi,
            "low": lo,
            "close": c,
            "volume": np.full(len(dates), 100000.0, dtype=float),
        },
        index=pd.Index(dates, name="date"),
    )


def make_synthetic_12asset_frames(
    n_days: int = 360,
    seed: int = 42,
    start: str = "2018-01-02",
    tickers: tuple[str, ...] = SYNTH_PRIMARY_TICKERS,
) -> tuple[list[str], dict[str, pd.DataFrame], pd.DataFrame]:
    rng = np.random.default_rng(seed)
    dates = make_business_dates(start, n_days)
    common_factor = rng.normal(0.0002, 0.006, size=n_days)
    risky: dict[str, pd.DataFrame] = {}
    for idx, t in enumerate(tickers):
        vol = 0.005 if idx in (3, 4, 5) else 0.011
        drift = 0.00025 if idx % 2 == 0 else 0.00015
        rets = drift + 0.35 * common_factor + rng.normal(0.0, vol, size=n_days)
        opens, closes = np.empty(n_days), np.empty(n_days)
        px = 100.0
        for i in range(n_days):
            ov = 0.35 * rets[i]
            intra = (1.0 + rets[i]) / (1.0 + ov) - 1.0
            opens[i] = px * (1.0 + ov)
            closes[i] = opens[i] * (1.0 + intra)
            px = closes[i]
        risky[t] = make_synthetic_ohlcv(dates, closes, opens)

    cash_rets = np.full(n_days, 0.00012, dtype=float)
    c_opens, c_closes = np.empty(n_days), np.empty(n_days)
    px = 100.0
    for i in range(n_days):
        c_opens[i] = px
        c_closes[i] = px * (1.0 + cash_rets[i])
        px = c_closes[i]
    cash = make_synthetic_ohlcv(dates, c_closes, c_opens)
    return dates, risky, cash
