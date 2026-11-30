"""Continuous Multi-Speed EWMAC Signal & Symmetric 50/50 Blended Vol Two-Stage RP (SPEC_v9.0.md)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v9.validation import (
    ZERO_STD_EPS,
    require_finite_float,
    require_int,
    validate_pillar_weights,
)

IDM_FIXED: float = 2.0
FORECAST_SATURATION: float = 2.0
SIGNAL_VOL_WINDOW: int = 40
LONG_VOL_WINDOW: int = 126
COV_SHORT_WINDOW: int = 60
COV_LONG_WINDOW: int = 126

# V9-DEC-3: Restores v7's winning 3x3 speed grid with Canonical (16/64, 32/128, 64/256) as sole Centre
SPEED_TRIADS: dict[str, tuple[tuple[int, int], ...]] = {
    "fast": ((8, 32), (16, 64), (32, 128)),
    "canonical": ((16, 64), (32, 128), (64, 256)),
    "slow": ((24, 96), (48, 192), (96, 384)),
}
SIGMA_GRID: tuple[float, ...] = (0.06, 0.08, 0.10)
CENTRE_SIGMA: float = 0.08
CENTRE_SPEED: str = "canonical"


def compute_ewmac_rw_std(fast_span: int, slow_span: int) -> float:
    """Closed-form unit-variance random-walk std of (EMA_fast - EMA_slow) on log prices."""
    lf = require_int(fast_span, "fast_span", min_val=2)
    ls = require_int(slow_span, "slow_span", min_val=lf + 1)
    kf = 1.0 - 2.0 / (lf + 1.0)
    ks = 1.0 - 2.0 / (ls + 1.0)
    var = (kf * kf) / (1.0 - kf * kf) + (ks * ks) / (1.0 - ks * ks) - (2.0 * kf * ks) / (1.0 - kf * ks)
    if var <= 0.0 or not math.isfinite(var):
        raise ValueError(f"Non-positive RW variance for ({lf}, {ls}): {var}")
    return math.sqrt(var)


def _rolling_zero_mean_rms_daily(rets_2d: np.ndarray, window: int) -> np.ndarray:
    """Causal trailing W-day zero-mean daily RMS return volatility (shape T x N, NaN for t < W)."""
    t_len, n_assets = rets_2d.shape
    out = np.full((t_len, n_assets), np.nan, dtype=float)
    sq = rets_2d * rets_2d
    csum = np.zeros((t_len + 1, n_assets), dtype=float)
    csum[1:] = np.cumsum(sq, axis=0)
    if t_len > window:
        # For index t >= window, sum over k in [t - window + 1, t] (exactly `window` valid returns since r[0]=0)
        win_sum = csum[window + 1 :] - csum[1 : t_len - window + 1]
        out[window:] = np.sqrt(np.maximum(0.0, win_sum / float(window)))
    return out


def compute_sizing_vol_matrix(
    close_mat: np.ndarray,
    use_blended_vol: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (rets_2d, daily_vol_40d, ann_sizing_vol) for shape (T, N) close matrix.

    V9-DEC-2: When use_blended_vol=True, ann_sizing_vol = 0.50 * vol_40d + 0.50 * vol_126d.
    """
    rets = np.zeros_like(close_mat, dtype=float)
    rets[1:] = (close_mat[1:] / close_mat[:-1]) - 1.0
    daily_v40 = _rolling_zero_mean_rms_daily(rets, SIGNAL_VOL_WINDOW)
    sqrt_252 = math.sqrt(252.0)
    ann_v40 = daily_v40 * sqrt_252
    if not use_blended_vol:
        return rets, daily_v40, ann_v40
    daily_v126 = _rolling_zero_mean_rms_daily(rets, LONG_VOL_WINDOW)
    ann_v126 = daily_v126 * sqrt_252
    ann_size = 0.50 * ann_v40 + 0.50 * ann_v126
    return rets, daily_v40, ann_size


def compute_v9_target_weights(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    pillar_weights: dict[str, float],
    sigma_target: float,
    speed_name: str = CENTRE_SPEED,
    first_signal_date: str | None = None,
    use_blended_vol: bool = True,
    constant_forecast_one: bool = False,
    idm: float = IDM_FIXED,
) -> dict[str, Any]:
    """Compute causal daily target weights per SPEC_v9.0.md Section 2.1."""
    sigma_t = require_finite_float(sigma_target, "sigma_target", min_val=0.0, strict_min=True, max_val=1.0)
    idm_val = require_finite_float(idm, "idm", min_val=0.0, strict_min=True)
    if speed_name not in SPEED_TRIADS:
        raise ValueError(f"Unknown speed_name '{speed_name}'; expected one of {tuple(SPEED_TRIADS)}")
    if cash_ticker in risky_tickers:
        raise ValueError(f"cash_ticker '{cash_ticker}' collides with risky_tickers")

    p_vec = validate_pillar_weights(risky_tickers, pillar_weights)
    ref_idx = frames[risky_tickers[0]].index
    for t in risky_tickers[1:]:
        if not frames[t].index.equals(ref_idx):
            raise ValueError(f"Date alignment mismatch on ticker {t}")

    dates = ref_idx.astype(str).tolist()
    t_len = len(dates)
    n_assets = len(risky_tickers)
    min_req_idx = LONG_VOL_WINDOW if use_blended_vol else COV_SHORT_WINDOW
    if t_len <= min_req_idx:
        raise ValueError(f"Insufficient history ({t_len} rows) for vol/cov warm-up ({min_req_idx})")

    close_mat = np.column_stack([frames[t]["close"].to_numpy(dtype=float) for t in risky_tickers])
    if not np.isfinite(close_mat).all() or (close_mat <= 0.0).any():
        raise ValueError("Non-finite or non-positive close prices in risky_tickers")

    rets, daily_v40, ann_size_vol = compute_sizing_vol_matrix(close_mat, use_blended_vol=use_blended_vol)

    if first_signal_date is not None:
        sig_indices = [i for i, d in enumerate(dates) if d >= first_signal_date]
        if not sig_indices:
            raise ValueError(f"first_signal_date '{first_signal_date}' after last available date '{dates[-1]}'")
        first_sig_idx = sig_indices[0]
        if first_sig_idx < min_req_idx:
            raise ValueError(f"first_signal_date '{first_signal_date}' (idx {first_sig_idx}) < warm-up {min_req_idx}")
    else:
        first_sig_idx = min_req_idx

    # Causal recursive log-price EMAs (adjust=False)
    log_p = np.log(close_mat)
    triad = SPEED_TRIADS[speed_name]
    emas: dict[int, np.ndarray] = {}
    for lf, ls in triad:
        for span in (lf, ls):
            if span not in emas:
                alpha = 2.0 / (span + 1.0)
                ema_arr = np.empty((t_len, n_assets), dtype=float)
                ema_arr[0] = log_p[0]
                for t in range(1, t_len):
                    ema_arr[t] = alpha * log_p[t] + (1.0 - alpha) * ema_arr[t - 1]
                emas[span] = ema_arr

    rw_stds = [(lf, ls, compute_ewmac_rw_std(lf, ls)) for lf, ls in triad]
    forecasts = np.full((t_len, n_assets), np.nan, dtype=float)
    w_star = np.zeros((t_len, n_assets + 1), dtype=float)
    w_star[:, -1] = 1.0
    stage2_raw_vol = np.full(t_len, np.nan, dtype=float)
    stage2_capped_vol = np.full(t_len, np.nan, dtype=float)
    sqrt_252 = math.sqrt(252.0)

    for t in range(min_req_idx, t_len):
        dv40 = daily_v40[t]
        sv = ann_size_vol[t]
        if t >= first_sig_idx:
            if not np.isfinite(dv40).all() or (dv40 <= ZERO_STD_EPS).any():
                raise ValueError(f"Flatline 40d RMS vol <= ZERO_STD_EPS on {dates[t]}")
            if not np.isfinite(sv).all() or (sv <= ZERO_STD_EPS).any():
                raise ValueError(f"Flatline sizing vol <= ZERO_STD_EPS on {dates[t]}")
        elif (
            not np.isfinite(dv40).all()
            or (dv40 <= ZERO_STD_EPS).any()
            or not np.isfinite(sv).all()
            or (sv <= ZERO_STD_EPS).any()
        ):
            continue

        if constant_forecast_one:
            f_t = np.ones(n_assets, dtype=float)
        else:
            z_sum = np.zeros(n_assets, dtype=float)
            for lf, ls, s_rw in rw_stds:
                z_sum += (emas[lf][t] - emas[ls][t]) / (dv40 * s_rw)
            z_avg = z_sum / float(len(rw_stds))
            f_t = np.clip(z_avg / FORECAST_SATURATION, 0.0, 1.0)
        forecasts[t] = f_t

        # Stage 1: Equal-risk pillar RP * forecast * fixed IDM
        w1 = idm_val * sigma_t * (p_vec / sv) * f_t

        # Stage 2: Symmetric 50/50 blended (60d, 126d) zero-mean sample covariance vol cap
        r60 = rets[t - COV_SHORT_WINDOW + 1 : t + 1]
        p60 = r60 @ w1
        vol60 = math.sqrt(float(np.mean(p60 * p60))) * sqrt_252
        if use_blended_vol:
            r126 = rets[t - COV_LONG_WINDOW + 1 : t + 1]
            p126 = r126 @ w1
            vol126 = math.sqrt(float(np.mean(p126 * p126))) * sqrt_252
            pvol = 0.50 * vol60 + 0.50 * vol126
        else:
            pvol = vol60
        stage2_raw_vol[t] = pvol

        c_vol = min(1.0, sigma_t / pvol) if pvol > ZERO_STD_EPS else 1.0
        w2 = c_vol * w1
        s_w2 = float(np.sum(w2))
        if s_w2 > 1.0:
            w_final = w2 / s_w2
            eff_scale = c_vol / s_w2
        else:
            w_final = w2
            eff_scale = c_vol
        stage2_capped_vol[t] = pvol * eff_scale

        w_star[t, :n_assets] = w_final
        w_star[t, n_assets] = max(0.0, 1.0 - float(np.sum(w_final)))

    idx = pd.Index(dates, name="date")
    cols = [*list(risky_tickers), cash_ticker]
    return {
        "target_weights": pd.DataFrame(w_star, index=idx, columns=cols),
        "forecasts": pd.DataFrame(forecasts, index=idx, columns=list(risky_tickers)),
        "sizing_vol": pd.DataFrame(ann_size_vol, index=idx, columns=list(risky_tickers)),
        "stage2_raw_port_vol": pd.Series(stage2_raw_vol, index=idx, name="stage2_raw_port_vol"),
        "stage2_capped_port_vol": pd.Series(stage2_capped_vol, index=idx, name="stage2_capped_port_vol"),
    }
