"""Genesis v4 multi-asset excess-over-cash trend and zero-mean RMS inverse-vol signal.

Implements SPEC_v4.0.md Section 2.1 (V4-DEC-2, V4-DEC-4, V4-DEC-6):
- Trailing N-day annualized zero-mean RMS realized volatility (fail-closed if sigma <= 1e-12).
- Baseline unmasked inverse-volatility risk parity weights: w_tilde_i = (1/sigma_i) / sum(1/sigma_j).
- Binary excess-over-cash L-day cumulative return trend mask: s_i = 1 if R_L(i) - R_L(cash) > 1e-12 else 0.
- Un-renormalized target weights: w_i = s_i * w_tilde_i, w_cash = 1 - sum(w_i).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from v4.validation import (
    require_finite_float,
    require_int,
    validate_aligned_price_frames,
)

TREND_EPS: float = 1e-12
MIN_VALID_RMS_VOL: float = 1e-12


def compute_zero_mean_rms_vol(
    close_series: pd.Series,
    vol_window: int,
    annualization_factor: float = 252.0,
) -> pd.Series:
    """Compute trailing N-day annualized zero-mean RMS volatility (close-to-close, zero look-ahead)."""
    n_win = require_int(vol_window, "vol_window", min_val=2)
    ann = require_finite_float(annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True)

    closes = close_series.astype(float).to_numpy(dtype=float)
    if len(closes) == 0 or not np.isfinite(closes).all() or not (closes > 0.0).all():
        raise ValueError("close_series must contain strictly positive finite prices")

    rets = np.empty(len(closes), dtype=float)
    rets[0] = np.nan
    rets[1:] = (closes[1:] / closes[:-1]) - 1.0

    r_sq = pd.Series(rets ** 2, index=close_series.index, dtype=float)
    mean_r_sq = r_sq.rolling(window=n_win, min_periods=n_win).mean()
    rms_vol = np.sqrt(mean_r_sq) * math.sqrt(ann)
    rms_vol.name = f"rms_vol_{n_win}"
    return rms_vol


def _compute_unmasked_from_normalized(
    norm_frames: dict[str, pd.DataFrame],
    dates: list[str],
    risky_tickers: tuple[str, ...],
    vol_window: int,
    ann: float,
    min_active_idx: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    idx = pd.Index(dates, name="date")
    vols_df = pd.DataFrame(
        {t: compute_zero_mean_rms_vol(norm_frames[t]["close"], vol_window, ann) for t in risky_tickers},
        index=idx,
        dtype=float,
    )
    check_start = max(vol_window, min_active_idx)
    inv_vols = pd.DataFrame(np.nan, index=idx, columns=list(risky_tickers), dtype=float)
    active_mask = (np.arange(len(dates)) >= check_start) & vols_df.notna().all(axis=1).to_numpy()
    if active_mask.any():
        v_valid = vols_df.loc[active_mask].to_numpy(dtype=float)
        if not np.isfinite(v_valid).all() or (v_valid <= MIN_VALID_RMS_VOL).any():
            raise ValueError(
                f"Degenerate zero or non-finite realized volatility (<= {MIN_VALID_RMS_VOL}) "
                f"detected in vol_window={vol_window}; failing closed"
            )
        inv_arr = 1.0 / v_valid
        inv_vols.loc[active_mask] = inv_arr / inv_arr.sum(axis=1, keepdims=True)
    return vols_df, inv_vols


def compute_unmasked_inverse_vol_weights(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    vol_window: int,
    annualization_factor: float = 252.0,
    min_active_idx: int | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute trailing zero-mean RMS vols and unmasked inverse-vol weights across risky tickers."""
    n_win = require_int(vol_window, "vol_window", min_val=2)
    ann = require_finite_float(annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True)
    if not risky_tickers:
        raise ValueError("risky_tickers must be non-empty")
    if cash_ticker in risky_tickers:
        raise ValueError(f"cash_ticker '{cash_ticker}' must not overlap risky_tickers")

    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    norm_frames, dates = validate_aligned_price_frames(price_frames, all_tickers, required_cols=("close",))
    return _compute_unmasked_from_normalized(
        norm_frames, dates, risky_tickers, n_win, ann, n_win if min_active_idx is None else min_active_idx
    )


def _assemble_masked_weights(
    norm_frames: dict[str, pd.DataFrame],
    dates: list[str],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    signal_score_cols: dict[str, pd.Series],
    warmup: int,
    vol_window: int,
    ann: float,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Shared un-renormalized trend-mask + inverse-vol target assembly (Finding #9)."""
    idx = pd.Index(dates, name="date")
    vols_df, unmasked_df = _compute_unmasked_from_normalized(
        norm_frames, dates, risky_tickers, vol_window, ann, min_active_idx=warmup
    )

    mask_cols: dict[str, pd.Series] = {}
    for t in risky_tickers:
        score = signal_score_cols[t]
        s_t = pd.Series(np.nan, index=idx, dtype=float)
        valid = score.notna()
        s_t.loc[valid] = (score.loc[valid] > TREND_EPS).astype(float)
        mask_cols[t] = s_t

    trend_mask_df = pd.DataFrame(mask_cols, index=idx, dtype=float)
    unmasked_out = unmasked_df.copy()
    trend_mask_df.iloc[:warmup] = np.nan
    unmasked_out.iloc[:warmup] = np.nan

    target_weights = pd.DataFrame(np.nan, index=idx, columns=list(risky_tickers) + [cash_ticker], dtype=float)
    valid_both = trend_mask_df.notna().all(axis=1) & unmasked_out.notna().all(axis=1)
    if valid_both.any():
        risky_w = trend_mask_df.loc[valid_both].to_numpy(dtype=float) * unmasked_out.loc[valid_both].to_numpy(dtype=float)
        cash_w = 1.0 - risky_w.sum(axis=1)
        cash_w = np.clip(cash_w, 0.0, 1.0)
        target_weights.loc[valid_both, list(risky_tickers)] = risky_w
        target_weights.loc[valid_both, cash_ticker] = cash_w

    return vols_df, unmasked_out, trend_mask_df, target_weights


def compute_multi_asset_trend_weights(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    lookback: int = 189,
    vol_window: int = 40,
    annualization_factor: float = 252.0,
) -> dict[str, pd.DataFrame]:
    """Compute unmasked inverse-vol weights, binary excess-trend mask, and un-renormalized targets."""
    lb = require_int(lookback, "lookback", min_val=2)
    n_win = require_int(vol_window, "vol_window", min_val=2)
    ann = require_finite_float(annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True)
    if not risky_tickers or cash_ticker in risky_tickers:
        raise ValueError("risky_tickers must be non-empty and must not contain cash_ticker")

    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    norm_frames, dates = validate_aligned_price_frames(price_frames, all_tickers, required_cols=("close",))
    cash_close = norm_frames[cash_ticker]["close"].astype(float)
    cash_ret_l = (cash_close / cash_close.shift(lb)) - 1.0

    excess_ret_cols = {
        t: ((norm_frames[t]["close"].astype(float) / norm_frames[t]["close"].astype(float).shift(lb)) - 1.0) - cash_ret_l
        for t in risky_tickers
    }
    vols_df, unmasked_out, trend_mask_df, target_weights = _assemble_masked_weights(
        norm_frames, dates, risky_tickers, cash_ticker, excess_ret_cols, max(lb, n_win), n_win, ann
    )
    return {
        "rms_vol": vols_df,
        "unmasked_weights": unmasked_out,
        "excess_lookback_returns": pd.DataFrame(excess_ret_cols, index=pd.Index(dates, name="date"), dtype=float),
        "trend_mask": trend_mask_df,
        "target_weights": target_weights,
    }


def compute_expanding_mean_trend_weights(
    price_frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str = "BIL",
    min_periods: int = 189,
    vol_window: int = 40,
    annualization_factor: float = 252.0,
) -> dict[str, pd.DataFrame]:
    """Diagnostic V4-D6: Huang, Li, Wang & Zhou (2020) strictly causal expanding-mean-sign ablation."""
    mp = require_int(min_periods, "min_periods", min_val=2)
    n_win = require_int(vol_window, "vol_window", min_val=2)
    ann = require_finite_float(annualization_factor, "annualization_factor", min_val=0.0, min_exclusive=True)
    if not risky_tickers or cash_ticker in risky_tickers:
        raise ValueError("risky_tickers must be non-empty and must not contain cash_ticker")

    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    norm_frames, dates = validate_aligned_price_frames(price_frames, all_tickers, required_cols=("close",))
    cash_ret = norm_frames[cash_ticker]["close"].astype(float).pct_change()
    exp_mean_cols = {
        t: (norm_frames[t]["close"].astype(float).pct_change() - cash_ret).expanding(min_periods=mp).mean()
        for t in risky_tickers
    }
    vols_df, unmasked_out, trend_mask_df, target_weights = _assemble_masked_weights(
        norm_frames, dates, risky_tickers, cash_ticker, exp_mean_cols, max(mp, n_win), n_win, ann
    )
    return {
        "rms_vol": vols_df,
        "unmasked_weights": unmasked_out,
        "expanding_mean_excess_return": pd.DataFrame(exp_mean_cols, index=pd.Index(dates, name="date"), dtype=float),
        "trend_mask": trend_mask_df,
        "target_weights": target_weights,
    }
