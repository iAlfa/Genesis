"""Vectorized technical indicators: Wilder's RSI, ATR, Rolling Z-Score, IBS, and Macro Regime Filter."""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_wilders_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Calculate exact Wilder's smoothed Relative Strength Index (RSI).

    Formula:
        AvgGain_t = (AvgGain_{t-1} * (period - 1) + Gain_t) / period
        AvgLoss_t = (AvgLoss_{t-1} * (period - 1) + Loss_t) / period
        RS = AvgGain / AvgLoss
        RSI = 100 - (100 / (1 + RS))

    Args:
        close: Series of closing prices.
        period: Smoothing period (default 14).

    Returns:
        pd.Series: Calculated RSI values with matching index.
    """
    if len(close) < period + 1:
        return pd.Series(np.nan, index=close.index, dtype=float)

    delta = close.diff()
    gain = delta.clip(lower=0.0).to_numpy(dtype=float)
    loss = (-delta.clip(upper=0.0)).to_numpy(dtype=float)

    n = len(close)
    avg_gain = np.full(n, np.nan, dtype=float)
    avg_loss = np.full(n, np.nan, dtype=float)
    rsi = np.full(n, np.nan, dtype=float)

    # First average at index = period (using gains from index 1 to period)
    first_gain_avg = np.mean(gain[1 : period + 1])
    first_loss_avg = np.mean(loss[1 : period + 1])

    avg_gain[period] = first_gain_avg
    avg_loss[period] = first_loss_avg

    if first_loss_avg == 0.0:
        rsi[period] = 100.0 if first_gain_avg > 0 else 50.0
    else:
        rs = first_gain_avg / first_loss_avg
        rsi[period] = 100.0 - (100.0 / (1.0 + rs))

    alpha = 1.0 / period
    decay = (period - 1.0) / period

    for i in range(period + 1, n):
        cur_gain = (avg_gain[i - 1] * (period - 1) + gain[i]) / period
        cur_loss = (avg_loss[i - 1] * (period - 1) + loss[i]) / period

        avg_gain[i] = cur_gain
        avg_loss[i] = cur_loss

        if cur_loss == 0.0:
            rsi[i] = 100.0 if cur_gain > 0 else 50.0
        else:
            rs = cur_gain / cur_loss
            rsi[i] = 100.0 - (100.0 / (1.0 + rs))

    return pd.Series(rsi, index=close.index, dtype=float)


def compute_wilders_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Calculate exact Wilder's smoothed Average True Range (ATR).

    Formula:
        TR_t = max(H_t - L_t, |H_t - C_{t-1}|, |L_t - C_{t-1}|)
        ATR_t = (ATR_{t-1} * (period - 1) + TR_t) / period

    Args:
        high: High prices series.
        low: Low prices series.
        close: Close prices series.
        period: ATR period (default 14).

    Returns:
        pd.Series: ATR values with matching index.
    """
    n = len(close)
    if n < period:
        return pd.Series(np.nan, index=close.index, dtype=float)

    h = high.to_numpy(dtype=float)
    l = low.to_numpy(dtype=float)
    c = close.to_numpy(dtype=float)

    tr = np.zeros(n, dtype=float)
    tr[0] = h[0] - l[0]

    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))

    atr = np.full(n, np.nan, dtype=float)
    # First ATR at index = period - 1
    atr[period - 1] = np.mean(tr[:period])

    for i in range(period, n):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period

    return pd.Series(atr, index=close.index, dtype=float)


def compute_z_score(close: pd.Series, period: int = 20) -> pd.Series:
    """Calculate rolling price Z-score relative to N-period rolling mean and standard deviation.

    Formula:
        Z_t = (C_t - mu_{period}) / sigma_{period}

    Args:
        close: Close prices series.
        period: Rolling window length (default 20).

    Returns:
        pd.Series: Z-score values.
    """
    rolling_mean = close.rolling(window=period).mean()
    rolling_std = close.rolling(window=period).std(ddof=0)

    z = (close - rolling_mean) / rolling_std
    z = z.replace([np.inf, -np.inf], np.nan)
    # If std is 0, z is 0
    z = z.fillna(0.0)
    # Keep nan where there was not enough history
    z[rolling_mean.isna()] = np.nan
    return z


def compute_ibs(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """Calculate Internal Bar Strength (IBS).

    Formula:
        IBS_t = (C_t - L_t) / (H_t - L_t)
        Guarded: If H_t == L_t, IBS_t = 0.5

    Args:
        high: High prices series.
        low: Low prices series.
        close: Close prices series.

    Returns:
        pd.Series: IBS values in range [0.0, 1.0].
    """
    bar_range = high - low
    ibs = (close - low) / bar_range

    # Handle zero division when high == low
    ibs = ibs.where(bar_range > 1e-9, 0.5)
    return ibs.clip(lower=0.0, upper=1.0)


def compute_macro_regime(
    close: pd.Series,
    atr: pd.Series,
    sma_period: int = 200,
    sma_factor: float = 0.98,
    max_atr_ratio: float = 0.015,
) -> tuple[pd.Series, pd.Series]:
    """Compute Macro Regime SMA and regime permission boolean mask.

    Condition:
        close >= sma_factor * sma_200 AND (atr / close) <= max_atr_ratio

    Args:
        close: Close prices series.
        atr: Calculated ATR series.
        sma_period: Simple Moving Average period (default 200).
        sma_factor: Minimum fraction of SMA required (default 0.98 for close >= 0.98 * sma_200).
        max_atr_ratio: Maximum allowable ATR / close volatility ratio (default 0.015).

    Returns:
        tuple[pd.Series, pd.Series]: (sma_200, regime_ok)
    """
    sma_200 = close.rolling(window=sma_period).mean()
    volatility_ratio = atr / close

    regime_ok = (close >= (sma_factor * sma_200)) & (volatility_ratio <= max_atr_ratio)
    # If not enough history for SMA or ATR, regime is False
    regime_ok = regime_ok.fillna(False)

    return sma_200, regime_ok


def compute_all_indicators(
    df: pd.DataFrame,
    rsi_period: int = 14,
    atr_period: int = 14,
    zscore_period: int = 20,
    sma_period: int = 200,
    sma_factor: float = 0.98,
    max_atr_ratio: float = 0.015,
) -> pd.DataFrame:
    """Compute all indicators and append as columns to a copy of the dataframe.

    Columns added:
        - rsi_14
        - atr_14
        - z_score_20
        - ibs
        - sma_200
        - volatility_ratio
        - regime_ok

    Args:
        df: Input DataFrame containing 'high', 'low', 'close'.
        rsi_period: RSI period.
        atr_period: ATR period.
        zscore_period: Z-Score rolling window.
        sma_period: Macro SMA period.
        sma_factor: Macro SMA multiplier.
        max_atr_ratio: Max volatility ratio.

    Returns:
        pd.DataFrame: New DataFrame with computed indicators.
    """
    out = df.copy()
    high = out["high"]
    low = out["low"]
    close = out["close"]

    out["rsi_14"] = compute_wilders_rsi(close, period=rsi_period)
    out["atr_14"] = compute_wilders_atr(high, low, close, period=atr_period)
    out["z_score_20"] = compute_z_score(close, period=zscore_period)
    out["ibs"] = compute_ibs(high, low, close)

    sma_200, regime_ok = compute_macro_regime(
        close,
        out["atr_14"],
        sma_period=sma_period,
        sma_factor=sma_factor,
        max_atr_ratio=max_atr_ratio,
    )
    out["sma_200"] = sma_200
    out["volatility_ratio"] = out["atr_14"] / close
    out["regime_ok"] = regime_ok

    return out
