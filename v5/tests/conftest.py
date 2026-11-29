"""Shared 100%-synthetic DataFrame builders for Genesis v5 tests (no real data)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def make_business_dates(start: str = "2020-01-02", periods: int = 120) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start=start, periods=periods)]


def make_synthetic_ohlcv(
    dates: list[str],
    closes: list[float] | np.ndarray,
    opens: list[float] | np.ndarray | None = None,
) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = np.asarray(opens, dtype=float) if opens is not None else c.copy()
    hi = np.maximum(o, c) * 1.002
    lo = np.minimum(o, c) * 0.998
    return pd.DataFrame(
        {
            "open": o,
            "high": hi,
            "low": lo,
            "close": c,
            "volume": np.full(len(dates), 100000, dtype=int),
        },
        index=pd.Index(dates, name="date"),
    )


def make_synthetic_multi_asset_frames(
    n_days: int = 160,
    seed: int = 123,
    start: str = "2020-01-02",
) -> tuple[list[str], dict[str, pd.DataFrame], pd.DataFrame]:
    """Generate aligned synthetic SPY, IEF, GLD risk frames + BIL cash frame."""
    dates = make_business_dates(start=start, periods=n_days)
    rng = np.random.default_rng(seed)

    # Distinct synthetic return dynamics so cross-asset correlations and drifts test cleanly
    eq_ret = rng.normal(0.0004, 0.011, size=n_days)
    bd_ret = -0.25 * eq_ret + rng.normal(0.00015, 0.0045, size=n_days)
    gd_ret = 0.05 * eq_ret + rng.normal(0.0002, 0.009, size=n_days)
    cash_ret = np.full(n_days, 0.04 / 252.0)

    def _to_df(rets: np.ndarray, start_px: float) -> pd.DataFrame:
        closes = np.empty(n_days, dtype=float)
        opens = np.empty(n_days, dtype=float)
        prev_c = start_px
        for i in range(n_days):
            overnight = 0.4 * rets[i]
            intraday = (1.0 + rets[i]) / (1.0 + overnight) - 1.0
            opens[i] = prev_c * (1.0 + overnight)
            closes[i] = opens[i] * (1.0 + intraday)
            prev_c = closes[i]
        return make_synthetic_ohlcv(dates, closes, opens=opens)

    risky = {
        "SPY": _to_df(eq_ret, 100.0),
        "IEF": _to_df(bd_ret, 100.0),
        "GLD": _to_df(gd_ret, 100.0),
    }
    cash_df = _to_df(cash_ret, 100.0)
    return dates, risky, cash_df
