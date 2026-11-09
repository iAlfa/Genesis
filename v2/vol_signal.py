"""Building Block B2: Volatility signal calculator.

Computes trailing annualized realized volatility of SPY daily returns on adjusted close
(sample standard deviation ddof=1 over the last N trading days up to and including day t,
multiplied by sqrt(252)) and the target SPY weight w_t = min(1, target_vol / realized_vol_t).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_realized_volatility(
    close_series: pd.Series,
    window: int,
    annualization_factor: float = 252.0,
) -> pd.Series:
    """Compute trailing N-day annualized realized volatility of daily close returns.

    Follows Decision D3: sample standard deviation (ddof=1) of the last N daily returns
    on adjusted close, including day t, multiplied by sqrt(252). Uses only data up to
    and including day t (zero look-ahead).

    Parameters
    ----------
    close_series : pd.Series
        Chronological series of positive adjusted closing prices.
    window : int
        Number of daily returns N in the trailing window (e.g., 20, 40, or 60).
    annualization_factor : float
        Trading days per year for annualization (default 252.0).

    Returns
    -------
    pd.Series
        Annualized realized volatility series indexed identically to close_series.
        The first `window` entries (1 initial close with no return + window - 1 returns)
        are NaN.
    """
    if window < 2:
        raise ValueError(f"window must be >= 2 for sample std (ddof=1), got {window}")
    if annualization_factor <= 0:
        raise ValueError(f"annualization_factor must be > 0, got {annualization_factor}")
    if len(close_series) == 0:
        raise ValueError("close_series cannot be empty")

    closes = close_series.astype(float)
    if closes.isna().any():
        raise ValueError("close_series contains NaN values")
    if not (closes > 0).all():
        raise ValueError("close_series must contain strictly positive prices (> 0)")

    daily_returns = closes.pct_change()
    rolling_std = daily_returns.rolling(window=window, min_periods=window).std(ddof=1)
    realized_vol = rolling_std * float(np.sqrt(annualization_factor))
    realized_vol.name = "realized_vol"
    return realized_vol


def compute_vol_target_weights(
    close_series: pd.Series,
    target_vol: float,
    window: int,
    annualization_factor: float = 252.0,
) -> pd.DataFrame:
    """Compute daily returns, realized volatility, and target SPY/SHY weights at close t.

    Follows Frozen Spec and D3:
      w_t = min(1.0, target_vol / realized_vol_t)
      shy_weight_t = 1.0 - w_t
    No leverage (w_t <= 1.0) and no shorts (w_t >= 0.0).

    Parameters
    ----------
    close_series : pd.Series
        Chronological series of positive SPY adjusted closing prices.
    target_vol : float
        Annualized target volatility as a decimal (e.g., 0.08, 0.10, or 0.12).
    window : int
        Trailing return window length N (e.g., 20, 40, or 60).
    annualization_factor : float
        Trading days per year (default 252.0).

    Returns
    -------
    pd.DataFrame
        DataFrame indexed like close_series with columns:
        ['close', 'daily_return', 'realized_vol', 'target_spy_weight', 'target_shy_weight'].
    """
    if target_vol <= 0:
        raise ValueError(f"target_vol must be > 0, got {target_vol}")

    closes = close_series.astype(float)
    daily_return = closes.pct_change()
    realized_vol = compute_realized_volatility(
        closes, window=window, annualization_factor=annualization_factor
    )

    # ASSUMPTION: If realized_vol is 0.0 (zero variance across all N daily returns),
    # target_vol / realized_vol approaches +infinity and is capped at 1.0 by min(1, ...).
    valid_mask = realized_vol.notna()
    target_spy = pd.Series(np.nan, index=closes.index, dtype=float)

    for idx in closes.index[valid_mask]:
        rv = float(realized_vol.loc[idx])
        if rv <= 0.0:
            w = 1.0
        else:
            w = min(1.0, max(0.0, float(target_vol) / rv))
        target_spy.loc[idx] = w

    target_shy = 1.0 - target_spy

    return pd.DataFrame(
        {
            "close": closes,
            "daily_return": daily_return,
            "realized_vol": realized_vol,
            "target_spy_weight": target_spy,
            "target_shy_weight": target_shy,
        },
        index=closes.index,
    )
