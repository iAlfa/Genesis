"""Genesis v3 volatility signal calculator (V3-DEC-12).

Computes trailing N-day annualized zero-mean RMS realized volatility of equity daily
adjusted close returns:
    sigma_t = sqrt(mean(r_{t-N+1..t}^2)) * sqrt(252)
and long-only unlevered target equity weight:
    w_t = min(1.0, target_vol / sigma_t),  w_shy_t = 1.0 - w_t.

An optional `demean=True` switch is retained strictly for the single informational
SPY bridge comparison against v2 Diagnostic C1a (SPEC_v3.0.md Section 5.5 #4).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from v3.validation import require_finite_float, require_int


def compute_realized_volatility(
    close_series: pd.Series,
    window: int,
    annualization_factor: float = 252.0,
    demean: bool = False,
) -> pd.Series:
    """Compute trailing N-day annualized realized volatility with zero look-ahead.

    Parameters
    ----------
    close_series : pd.Series
        Chronological series of strictly positive, finite adjusted closing prices.
    window : int
        Trailing daily return count N (must be >= 2; e.g., 20, 40, or 60).
    annualization_factor : float
        Trading days per year for annualization (default 252.0).
    demean : bool
        If False (default, SPEC_v3.0.md V3-DEC-12), computes zero-mean RMS volatility
        `sqrt(mean(r^2)) * sqrt(annualization_factor)`. If True, computes sample
        standard deviation (`ddof=1`, used only for the informational v2 bridge).
    """
    n_win = require_int(window, "window", min_val=2)
    ann = require_finite_float(
        annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True
    )
    if not isinstance(demean, bool):
        raise ValueError(f"demean must be bool, got {demean!r}")
    if not isinstance(close_series, pd.Series) or len(close_series) == 0:
        raise ValueError("close_series must be a non-empty pandas Series")
    if pd.api.types.is_bool_dtype(close_series.dtype):
        raise ValueError("close_series must not have boolean dtype")

    closes = close_series.astype(float)
    arr = closes.to_numpy(dtype=float)
    if not np.isfinite(arr).all():
        raise ValueError("close_series contains NaN or non-finite values")
    if not (arr > 0.0).all():
        raise ValueError("close_series must contain strictly positive prices (> 0)")

    daily_returns = closes.pct_change()
    if demean:
        vol_daily = daily_returns.rolling(window=n_win, min_periods=n_win).std(ddof=1)
    else:
        sq_returns = daily_returns * daily_returns
        vol_daily = np.sqrt(sq_returns.rolling(window=n_win, min_periods=n_win).mean())

    realized_vol = vol_daily * float(np.sqrt(ann))
    realized_vol.name = "realized_vol"
    return realized_vol


def compute_vol_target_weights(
    close_series: pd.Series,
    target_vol: float,
    window: int,
    annualization_factor: float = 252.0,
    demean: bool = False,
) -> pd.DataFrame:
    """Compute daily returns, realized vol, and long-only unlevered target weights at close t."""
    tv = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True)
    realized_vol = compute_realized_volatility(
        close_series,
        window=window,
        annualization_factor=annualization_factor,
        demean=demean,
    )
    closes = close_series.astype(float)
    daily_return = closes.pct_change()

    # Zero realized vol over all N days maps target_vol / 0 -> capped at 1.0 (unlevered).
    rv_arr = realized_vol.to_numpy(dtype=float)
    w_arr = np.full(len(rv_arr), np.nan, dtype=float)
    valid = np.isfinite(rv_arr)
    zero_mask = valid & (rv_arr <= 0.0)
    pos_mask = valid & (rv_arr > 0.0)
    w_arr[zero_mask] = 1.0
    w_arr[pos_mask] = np.clip(tv / rv_arr[pos_mask], 0.0, 1.0)

    target_eq = pd.Series(w_arr, index=closes.index, dtype=float)
    target_shy = 1.0 - target_eq

    return pd.DataFrame(
        {
            "close": closes,
            "daily_return": daily_return,
            "realized_vol": realized_vol,
            "target_eq_weight": target_eq,
            "target_shy_weight": target_shy,
        },
        index=closes.index,
    )
