"""Genesis v5 Stage-1 fixed basket + Stage-2 zero-mean RMS volatility signal.

Implements SPEC_v5.0.md Section 2.1:
- Daily return of Stage-1 base basket: r_basket[s] = sum(w_base[k] * r_k[s]).
- Rolling N-day zero-mean RMS annualized vol of r_basket:
    sigma_basket[s] = sqrt(mean(r_basket[s-N+1..s]^2)) * sqrt(252)
- Fails closed on any active signal date with sigma_basket <= ZERO_STD_EPS (1e-12).
- Unlevered Stage-2 exposure scale: w_risky[s] = min(1.0, target_vol / sigma_basket[s]).
- Target asset weights: w*[k, s] = w_base[k] * w_risky[s], w*[cash, s] = 1.0 - w_risky[s].
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v5.validation import (
    ZERO_STD_EPS,
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_base_weights,
)


def compute_stage2_weights(
    risky_frames: dict[str, pd.DataFrame],
    base_weights: dict[str, float],
    target_vol: float,
    vol_window: int,
    cash_ticker: str = "BIL",
    first_signal_date: str | None = None,
) -> dict[str, Any]:
    """Compute Stage-2 portfolio-volatility-controlled target weights across risky + cash assets."""
    w_base = validate_base_weights(base_weights)
    tv = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True, max_val=2.0)
    win = require_int(vol_window, "vol_window", min_val=2)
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
    if n_obs <= win:
        raise ValueError(f"Need > {win} aligned observations for vol_window={win}, got {n_obs}")

    # Daily total returns of the fixed Stage-1 basket
    basket_ret = np.full(n_obs, np.nan, dtype=float)
    r_mat = np.zeros(n_obs, dtype=float)
    for t in ordered_tickers:
        closes = normed[t]["close"].to_numpy(dtype=float)
        rets_t = np.empty(n_obs, dtype=float)
        rets_t[0] = np.nan
        rets_t[1:] = (closes[1:] / closes[:-1]) - 1.0
        r_mat[1:] += w_base[t] * rets_t[1:]
    basket_ret[1:] = r_mat[1:]

    # Trailing N-day zero-mean RMS annualized volatility starting at idx = win
    basket_vol = np.full(n_obs, np.nan, dtype=float)
    sq_rets = basket_ret ** 2
    sqrt_252 = math.sqrt(252.0)
    for i in range(win, n_obs):
        win_sq = sq_rets[i - win + 1 : i + 1]
        rms_daily = math.sqrt(float(np.mean(win_sq)))
        basket_vol[i] = rms_daily * sqrt_252

    if first_signal_date is not None:
        check_indices = [i for i, d in enumerate(dates) if d >= first_signal_date]
        if not check_indices:
            raise ValueError(f"No dates on or after first_signal_date '{first_signal_date}'")
        if check_indices[0] < win:
            raise ValueError(
                f"first_signal_date '{first_signal_date}' (idx={check_indices[0]}) < vol_window={win}"
            )
    else:
        check_indices = list(range(win, n_obs))

    for i in check_indices:
        v = float(basket_vol[i])
        if not math.isfinite(v) or v <= ZERO_STD_EPS:
            raise ValueError(
                f"Basket volatility <= ZERO_STD_EPS ({ZERO_STD_EPS}) or non-finite on '{dates[i]}': {v}"
            )

    risky_scale = np.full(n_obs, np.nan, dtype=float)
    target_mat = np.full((n_obs, len(ordered_tickers) + 1), np.nan, dtype=float)
    base_vec = np.array([w_base[t] for t in ordered_tickers], dtype=float)

    for i in range(win, n_obs):
        v = float(basket_vol[i])
        if v <= ZERO_STD_EPS:
            # Pre-first_signal_date warm-up edge guard; fail-closed check above protects active signals
            scale = 0.0
        else:
            scale = min(1.0, tv / v)
        risky_scale[i] = scale
        target_mat[i, :-1] = base_vec * scale
        target_mat[i, -1] = 1.0 - scale

    idx = pd.Index(dates, name="date")
    cols = list(ordered_tickers) + [cash_ticker]
    return {
        "target_weights": pd.DataFrame(target_mat, index=idx, columns=cols, dtype=float),
        "basket_vol": pd.Series(basket_vol, index=idx, name="basket_vol", dtype=float),
        "risky_scale": pd.Series(risky_scale, index=idx, name="risky_scale", dtype=float),
        "basket_returns": pd.Series(basket_ret, index=idx, name="basket_returns", dtype=float),
        "base_weights": dict(w_base),
        "cash_ticker": cash_ticker,
    }
