"""Genesis v7 continuous multi-speed EWMAC + Two-Stage Portfolio Risk Parity signal (SPEC_v7.0.md §2.1-2.2)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v7.validation import (
    ZERO_STD_EPS,
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_pillar_weights,
)

IDM_FIXED: float = 2.0
EWMAC_CAP_Z: float = 2.0
FAST_EWMAC_PAIRS: tuple[tuple[int, int], ...] = ((8, 32), (16, 64), (32, 128))
CANONICAL_EWMAC_PAIRS: tuple[tuple[int, int], ...] = ((16, 64), (32, 128), (64, 256))
SLOW_EWMAC_PAIRS: tuple[tuple[int, int], ...] = ((24, 96), (48, 192), (96, 384))


def compute_ewmac_rw_std(fast_span: int, slow_span: int) -> float:
    """Exact closed-form unit-variance random-walk std of E_t(L_f) - E_t(L_s)."""
    lf = require_int(fast_span, "fast_span", min_val=2)
    ls = require_int(slow_span, "slow_span", min_val=3)
    if lf >= ls:
        raise ValueError(f"fast_span ({lf}) must be strictly less than slow_span ({ls})")
    qf = 1.0 - (2.0 / (lf + 1.0))
    qs = 1.0 - (2.0 / (ls + 1.0))
    var_rw = (1.0 / (1.0 - qs * qs)) + (1.0 / (1.0 - qf * qf)) - (2.0 / (1.0 - qf * qs))
    if not math.isfinite(var_rw) or var_rw <= 0.0:
        raise ValueError(f"Non-positive random-walk variance for ({lf}, {ls}): {var_rw}")
    return math.sqrt(var_rw)


def _causal_ema(arr: np.ndarray, span: int) -> np.ndarray:
    """Causal recursive EMA matching pandas ewm(span=span, adjust=False).mean()."""
    alpha = 2.0 / (float(span) + 1.0)
    one_m = 1.0 - alpha
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + one_m * out[i - 1]
    return out


def compute_v7_target_weights(
    risky_frames: dict[str, pd.DataFrame],
    pillar_weights: dict[str, float],
    target_vol: float = 0.08,
    ewmac_pairs: tuple[tuple[int, int], ...] = CANONICAL_EWMAC_PAIRS,
    vol_window: int = 40,
    cov_window: int = 60,
    idm: float = IDM_FIXED,
    cash_ticker: str = "SHV",
    first_signal_date: str | None = None,
) -> dict[str, Any]:
    """Compute causal continuous EWMAC forecasts, Stage-1 pillar risk parity, and Stage-2 cov vol cap."""
    p_w = validate_pillar_weights(pillar_weights)
    sig_tgt = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True, max_val=1.0)
    v_win = require_int(vol_window, "vol_window", min_val=2)
    c_win = require_int(cov_window, "cov_window", min_val=2)
    idm_val = require_finite_float(idm, "idm", min_val=0.0, min_exclusive=True, max_val=3.0)
    if not ewmac_pairs:
        raise ValueError("ewmac_pairs must be non-empty")

    rw_stds = [(require_int(lf, "lf", min_val=2), require_int(ls, "ls", min_val=3), compute_ewmac_rw_std(lf, ls)) for lf, ls in ewmac_pairs]
    ordered = tuple(p_w.keys())
    if set(risky_frames.keys()) != set(ordered):
        raise ValueError(f"risky_frames keys {sorted(risky_frames.keys())} != pillar_weights {sorted(ordered)}")
    if cash_ticker in risky_frames:
        raise ValueError(f"cash_ticker '{cash_ticker}' must not appear in risky_frames")

    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("close",)) for t in ordered}
    dates = assert_exact_date_alignment(normed)
    n_obs = len(dates)
    n_assets = len(ordered)
    min_req = max(v_win, c_win)
    if n_obs <= min_req:
        raise ValueError(f"Need > {min_req} observations, got {n_obs}")

    # Build close, simple return, and log-price matrices
    close_mat = np.column_stack([normed[t]["close"].to_numpy(dtype=float) for t in ordered])
    ret_mat = np.zeros((n_obs, n_assets), dtype=float)
    ret_mat[1:] = (close_mat[1:] / close_mat[:-1]) - 1.0
    log_p_mat = np.log(close_mat)
    sq_ret_mat = ret_mat**2
    sqrt_252 = math.sqrt(252.0)

    # Compute causal daily & annualized RMS vol (v_win)
    daily_vol = np.full((n_obs, n_assets), np.nan, dtype=float)
    ann_vol = np.full((n_obs, n_assets), np.nan, dtype=float)
    # Use cumulative sums for O(T*N) exact precision & speed
    cs_sq = np.vstack([np.zeros((1, n_assets), dtype=float), np.cumsum(sq_ret_mat, axis=0)])
    # Window for day i (i >= v_win) is ret_mat[i - v_win + 1 : i + 1] -> indices [i - v_win + 1, ..., i]
    for i in range(v_win, n_obs):
        ms = np.maximum(0.0, (cs_sq[i + 1] - cs_sq[i - v_win + 1]) / float(v_win))
        dv = np.sqrt(ms)
        daily_vol[i] = dv
        ann_vol[i] = dv * sqrt_252

    if first_signal_date is not None:
        check_indices = [i for i, d in enumerate(dates) if d >= first_signal_date]
        if not check_indices:
            raise ValueError(f"No dates on or after first_signal_date '{first_signal_date}'")
        if check_indices[0] < min_req:
            raise ValueError(f"first_signal_date '{first_signal_date}' (idx={check_indices[0]}) < min_req={min_req}")
    else:
        check_indices = list(range(min_req, n_obs))

    for i in check_indices:
        for j in range(n_assets):
            v = float(ann_vol[i, j])
            if not math.isfinite(v) or v <= ZERO_STD_EPS:
                raise ValueError(f"Asset '{ordered[j]}' vol <= ZERO_STD_EPS on '{dates[i]}': {v}")

    # Compute causal multi-speed EWMAC standardized z-scores & linear ramp f in [0, 1]
    z_sum = np.zeros((n_obs, n_assets), dtype=float)
    for lf, ls, s_rw in rw_stds:
        diff_mat = np.empty((n_obs, n_assets), dtype=float)
        for j in range(n_assets):
            diff_mat[:, j] = _causal_ema(log_p_mat[:, j], lf) - _causal_ema(log_p_mat[:, j], ls)
        with np.errstate(divide="ignore", invalid="ignore"):
            z_sum += diff_mat / (daily_vol * s_rw)
    z_avg = z_sum / float(len(rw_stds))
    forecasts = np.full((n_obs, n_assets), np.nan, dtype=float)
    forecasts[v_win:] = np.clip(z_avg[v_win:] / EWMAC_CAP_Z, 0.0, 1.0)

    # Stage 1 (Pillar Risk Parity * f * IDM) & Stage 2 (60d zero-mean cov vol cap + unlevered cap)
    p_vec = np.array([p_w[t] for t in ordered], dtype=float)
    tw_mat = np.full((n_obs, n_assets + 1), np.nan, dtype=float)
    stage2_scale = np.full(n_obs, np.nan, dtype=float)
    pre_cap_vol = np.full(n_obs, np.nan, dtype=float)
    post_cap_vol = np.full(n_obs, np.nan, dtype=float)
    ann_cov_factor = 252.0 / float(c_win)

    for i in range(min_req, n_obs):
        av = ann_vol[i]
        if not np.isfinite(av).all() or np.any(av <= ZERO_STD_EPS):
            continue
        f_vec = forecasts[i]
        w1 = idm_val * sig_tgt * (p_vec / av) * f_vec

        r_win = ret_mat[i - c_win + 1 : i + 1]
        cov_mat = ann_cov_factor * (r_win.T @ r_win)
        var_p1 = float(w1 @ cov_mat @ w1)
        vol_p1 = math.sqrt(max(0.0, var_p1))
        pre_cap_vol[i] = vol_p1

        c_vol = min(1.0, sig_tgt / vol_p1) if vol_p1 > ZERO_STD_EPS else 1.0
        w_vol = c_vol * w1
        s_tot = float(np.sum(w_vol))
        c_lev = (1.0 / s_tot) if s_tot > 1.0 else 1.0
        w_fin = c_lev * w_vol
        w_cash = max(0.0, 1.0 - float(np.sum(w_fin)))

        tw_mat[i, :-1] = w_fin
        tw_mat[i, -1] = w_cash
        stage2_scale[i] = c_vol * c_lev
        post_cap_vol[i] = math.sqrt(max(0.0, float(w_fin @ cov_mat @ w_fin)))

    idx = pd.Index(dates, name="date")
    return {
        "target_weights": pd.DataFrame(tw_mat, index=idx, columns=list(ordered) + [cash_ticker], dtype=float),
        "forecasts": pd.DataFrame(forecasts, index=idx, columns=list(ordered), dtype=float),
        "ann_vol": pd.DataFrame(ann_vol, index=idx, columns=list(ordered), dtype=float),
        "pre_cap_port_vol": pd.Series(pre_cap_vol, index=idx, name="pre_cap_port_vol"),
        "post_cap_port_vol": pd.Series(post_cap_vol, index=idx, name="post_cap_port_vol"),
        "stage2_vol_scale": pd.Series(stage2_scale, index=idx, name="stage2_vol_scale"),
    }
