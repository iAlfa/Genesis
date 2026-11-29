"""Genesis v6 Stage-1 fixed basket + Stage-2 dual-horizon conservative RMS volatility dial.

Implements SPEC_v6.0.md Section 2.1:
- Daily return of Stage-1 base basket: r_basket[s] = sum(w_base[k] * r_k[s]).
- Dual-horizon conservative realized volatility for s >= vol_window_long:
    sigma_short[s] = sqrt(mean(r_basket[s - N_short + 1 .. s]^2)) * sqrt(252)
    sigma_long[s]  = sqrt(mean(r_basket[s - N_long  + 1 .. s]^2)) * sqrt(252)
    sigma_basket[s] = max(sigma_short[s], sigma_long[s])
- Fails closed on any active signal date with sigma_basket <= ZERO_STD_EPS (1e-12).
- Unlevered Stage-2 exposure scale: w_risky[s] = min(1.0, target_vol / sigma_basket[s]).
- Target asset weights: w*[k, s] = w_base[k] * w_risky[s], w*[cash, s] = 1.0 - w_risky[s].
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v6.validation import (
    ZERO_STD_EPS,
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_base_weights,
)


def compute_stage2_dual_weights(
    risky_frames: dict[str, pd.DataFrame],
    base_weights: dict[str, float],
    target_vol: float,
    vol_window_short: int,
    vol_window_long: int,
    cash_ticker: str = "BIL",
    first_signal_date: str | None = None,
) -> dict[str, Any]:
    """Compute Stage-2 dual-horizon max(RMS_short, RMS_long) target weights across risky + cash assets."""
    w_base = validate_base_weights(base_weights)
    tv = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True, max_val=2.0)
    win_s = require_int(vol_window_short, "vol_window_short", min_val=2)
    win_l = require_int(vol_window_long, "vol_window_long", min_val=3)
    if win_s >= win_l:
        raise ValueError(
            f"vol_window_short ({win_s}) must be strictly less than vol_window_long ({win_l})"
        )
    if not isinstance(cash_ticker, str) or not cash_ticker.strip():
        raise ValueError("cash_ticker must be a non-empty string")
    if cash_ticker in w_base:
        raise ValueError(f"cash_ticker '{cash_ticker}' must not overlap with base_weights")
    if set(risky_frames.keys()) != set(w_base.keys()):
        raise ValueError(
            f"risky_frames keys {sorted(risky_frames)} must match base_weights keys {sorted(w_base)}"
        )

    ordered_tickers = tuple(w_base.keys())
    normed = {t: normalize_price_df(risky_frames[t], name=t, required_cols=("close",)) for t in ordered_tickers}
    dates = assert_exact_date_alignment(normed)
    n_obs = len(dates)
    if n_obs <= win_l:
        raise ValueError(f"Need > {win_l} aligned observations for vol_window_long={win_l}, got {n_obs}")

    basket_ret = np.full(n_obs, np.nan, dtype=float)
    r_mat = np.zeros(n_obs, dtype=float)
    for t in ordered_tickers:
        closes = normed[t]["close"].to_numpy(dtype=float)
        rets_t = (closes[1:] / closes[:-1]) - 1.0
        r_mat[1:] += w_base[t] * rets_t
    basket_ret[1:] = r_mat[1:]

    vol_short = np.full(n_obs, np.nan, dtype=float)
    vol_long = np.full(n_obs, np.nan, dtype=float)
    basket_vol = np.full(n_obs, np.nan, dtype=float)
    sq_rets = basket_ret ** 2
    sqrt_252 = math.sqrt(252.0)

    for i in range(win_l, n_obs):
        vs = math.sqrt(float(np.mean(sq_rets[i - win_s + 1 : i + 1]))) * sqrt_252
        vl = math.sqrt(float(np.mean(sq_rets[i - win_l + 1 : i + 1]))) * sqrt_252
        vol_short[i] = vs
        vol_long[i] = vl
        basket_vol[i] = max(vs, vl)

    if first_signal_date is not None:
        check_indices = [i for i, d in enumerate(dates) if d >= first_signal_date]
        if not check_indices:
            raise ValueError(f"No dates on or after first_signal_date '{first_signal_date}'")
        if check_indices[0] < win_l:
            raise ValueError(
                f"first_signal_date '{first_signal_date}' (idx={check_indices[0]}) < vol_window_long={win_l}"
            )
    else:
        check_indices = list(range(win_l, n_obs))

    for i in check_indices:
        v = float(basket_vol[i])
        if not math.isfinite(v) or v <= ZERO_STD_EPS:
            raise ValueError(
                f"Basket volatility <= ZERO_STD_EPS ({ZERO_STD_EPS}) or non-finite on '{dates[i]}': {v}"
            )

    risky_scale = np.full(n_obs, np.nan, dtype=float)
    target_mat = np.full((n_obs, len(ordered_tickers) + 1), np.nan, dtype=float)
    base_vec = np.array([w_base[t] for t in ordered_tickers], dtype=float)

    for i in range(win_l, n_obs):
        v = float(basket_vol[i])
        scale = 0.0 if (not math.isfinite(v) or v <= ZERO_STD_EPS) else min(1.0, tv / v)
        risky_scale[i] = scale
        target_mat[i, :-1] = base_vec * scale
        target_mat[i, -1] = max(0.0, 1.0 - scale)

    idx = pd.Index(dates, name="date")
    cols = list(ordered_tickers) + [cash_ticker]
    return {
        "target_weights": pd.DataFrame(target_mat, index=idx, columns=cols, dtype=float),
        "basket_vol": pd.Series(basket_vol, index=idx, name="basket_vol", dtype=float),
        "basket_vol_short": pd.Series(vol_short, index=idx, name="basket_vol_short", dtype=float),
        "basket_vol_long": pd.Series(vol_long, index=idx, name="basket_vol_long", dtype=float),
        "risky_scale": pd.Series(risky_scale, index=idx, name="risky_scale", dtype=float),
        "basket_returns": pd.Series(basket_ret, index=idx, name="basket_return", dtype=float),
    }
