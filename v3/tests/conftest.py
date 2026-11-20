"""Shared 100% synthetic test fixtures for Genesis v3 (never reads real CSVs)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def make_synthetic_ohlc(
    daily_returns: list[float] | np.ndarray,
    start_date: str = "2002-01-02",
    initial_close: float = 100.0,
    overnight_fraction: float = 0.4,
) -> pd.DataFrame:
    """Build a valid business-day adjusted OHLCV DataFrame from exact close-to-close returns."""
    rets = np.asarray(daily_returns, dtype=float)
    n_days = len(rets) + 1
    dates = pd.bdate_range(start=start_date, periods=n_days).strftime("%Y-%m-%d").tolist()

    closes = np.empty(n_days, dtype=float)
    opens = np.empty(n_days, dtype=float)
    highs = np.empty(n_days, dtype=float)
    lows = np.empty(n_days, dtype=float)

    closes[0] = float(initial_close)
    opens[0] = float(initial_close)
    highs[0] = float(initial_close) * 1.005
    lows[0] = float(initial_close) * 0.995

    for idx, r in enumerate(rets, start=1):
        prev_c = closes[idx - 1]
        c_val = prev_c * (1.0 + float(r))
        o_val = prev_c * (1.0 + float(r) * overnight_fraction)
        closes[idx] = c_val
        opens[idx] = o_val
        highs[idx] = max(o_val, c_val) * 1.002
        lows[idx] = min(o_val, c_val) * 0.998

    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": np.full(n_days, 1_000_000, dtype=int),
        }
    )
