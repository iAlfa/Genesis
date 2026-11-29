"""Self-contained zero-import Genesis v3 SPY (8%/40) reference leg for Criterion 3 & V4-D7.

Implements SPEC_v4.0.md Section 2.5:
- Recomputes v3 SPY centre (target_vol=0.08, N=40 zero-mean RMS vol, daily + 5 pp buffer,
  3 bps/side, SHY cash sleeve) over 2002-08-01..2026-11-05 without importing a single line
  from frozen v3/.
- Enforces mandatory <= 1e-6 parity assertion against v3's published frozen metrics
  (CAGR=0.071557926707, Max DD=0.143759499947) before returning aligned daily returns.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v4.metrics import compute_cagr, compute_daily_returns, compute_max_drawdown
from v4.trend_signal import compute_zero_mean_rms_vol
from v4.validation import normalize_price_df, require_finite_float

V3_FROZEN_SPY_CAGR: float = 0.07155792670675432
V3_FROZEN_SPY_MAX_DD: float = 0.14375949994701506
V3_PARITY_TOL: float = 1e-6


def run_v3_spy_reference(
    spy_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    start_date: str = "2002-08-01",
    target_vol: float = 0.08,
    vol_window: int = 40,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    expected_cagr: float | None = V3_FROZEN_SPY_CAGR,
    expected_max_dd: float | None = V3_FROZEN_SPY_MAX_DD,
    parity_tol: float = V3_PARITY_TOL,
) -> dict[str, Any]:
    """Recompute v3 SPY (8%/40) daily ledger from verbatim SPY/SHY frames and verify parity."""
    spy = normalize_price_df(spy_df, "spy_df", required_cols=("open", "close"))
    shy = normalize_price_df(shy_df, "shy_df", required_cols=("open", "close"))

    t_vol = require_finite_float(target_vol, "target_vol", min_val=0.0, min_exclusive=True)
    buf = require_finite_float(rebalance_buffer, "rebalance_buffer", min_val=0.0, max_val=1.0)
    c_rate = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.5, max_exclusive=True)
    v0 = require_finite_float(initial_equity, "initial_equity", min_val=0.0, min_exclusive=True)

    # Compute trailing zero-mean RMS vol on full SPY history (supports pre-2002-08-01 warm-up)
    rms_vol = compute_zero_mean_rms_vol(spy["close"], vol_window=vol_window, annualization_factor=252.0)
    target_eq_w = pd.Series(np.nan, index=spy.index, dtype=float)
    valid = rms_vol.notna()
    v_vals = rms_vol.loc[valid].to_numpy(dtype=float)
    w_vals = np.where(v_vals == 0.0, 1.0, np.minimum(1.0, t_vol / v_vals))
    target_eq_w.loc[valid] = w_vals

    # Align SPY and SHY on overlapping window through end
    common_first = max(str(spy.index[0]), str(shy.index[0]))
    common_last = min(str(spy.index[-1]), str(shy.index[-1]))
    spy_sub = spy.loc[(spy.index >= common_first) & (spy.index <= common_last)]
    shy_sub = shy.loc[(shy.index >= common_first) & (shy.index <= common_last)]
    dates = list(spy_sub.index.astype(str))
    if dates != list(shy_sub.index.astype(str)):
        raise ValueError("SPY and SHY dates do not align 1-to-1 over overlapping window")

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches or start_matches[0] < 1:
        raise ValueError(f"Insufficient SPY/SHY history before start_date='{start_date}'")
    first_idx = start_matches[0]

    spy_o = spy_sub["open"].to_numpy(dtype=float)
    spy_c = spy_sub["close"].to_numpy(dtype=float)
    shy_o = shy_sub["open"].to_numpy(dtype=float)
    shy_c = shy_sub["close"].to_numpy(dtype=float)
    w_sig_series = target_eq_w.loc[dates].to_numpy(dtype=float)

    n_steps = len(dates) - first_idx
    close_eq = np.empty(n_steps, dtype=float)
    open_pre_eq = np.empty(n_steps, dtype=float)
    traded_notional = np.zeros(n_steps, dtype=float)
    traded_flags = np.zeros(n_steps, dtype=bool)

    prev_eq_val = 0.0
    prev_shy_val = 0.0

    for step in range(n_steps):
        d_idx = first_idx + step
        w_t = float(w_sig_series[d_idx - 1])
        if not math.isfinite(w_t):
            raise ValueError(f"Missing v3 target weight on signal date {dates[d_idx - 1]}")
        if step == 0:
            pre_eq = v0
            t_flag = True
            t_not = 1.0 * v0
            post_eq = pre_eq - c_rate * t_not
            post_w_eq = w_t
        else:
            eq_pre = prev_eq_val * (spy_o[d_idx] / spy_c[d_idx - 1])
            shy_pre = prev_shy_val * (shy_o[d_idx] / shy_c[d_idx - 1])
            pre_eq = eq_pre + shy_pre
            drift_w = eq_pre / pre_eq
            w_diff = abs(w_t - drift_w)
            if w_diff > buf + 1e-12:
                t_flag = True
                t_not = 2.0 * w_diff * pre_eq
                post_eq = pre_eq - c_rate * t_not
                post_w_eq = w_t
            else:
                t_flag = False
                t_not = 0.0
                post_eq = pre_eq
                post_w_eq = drift_w

        c_eq_val = (post_eq * post_w_eq) * (spy_c[d_idx] / spy_o[d_idx])
        c_shy_val = (post_eq * (1.0 - post_w_eq)) * (shy_c[d_idx] / shy_o[d_idx])
        prev_eq_val, prev_shy_val = c_eq_val, c_shy_val
        open_pre_eq[step] = pre_eq
        traded_flags[step] = t_flag
        traded_notional[step] = t_not
        close_eq[step] = c_eq_val + c_shy_val

    ledger = pd.DataFrame(
        {
            "open_pre_equity": open_pre_eq,
            "traded": traded_flags,
            "traded_notional": traded_notional,
            "close_equity": close_eq,
        },
        index=pd.Index(dates[first_idx:], name="date"),
    )
    cagr = compute_cagr(ledger, initial_equity=v0)
    max_dd = compute_max_drawdown(ledger, initial_peak=v0)

    if expected_cagr is not None and abs(cagr - expected_cagr) > parity_tol:
        raise ValueError(
            f"v3 reference leg CAGR parity check failed: got {cagr:.9f}, "
            f"expected {expected_cagr:.9f} (tol={parity_tol})"
        )
    if expected_max_dd is not None and abs(max_dd - expected_max_dd) > parity_tol:
        raise ValueError(
            f"v3 reference leg Max DD parity check failed: got {max_dd:.9f}, "
            f"expected {expected_max_dd:.9f} (tol={parity_tol})"
        )

    return {
        "ledger": ledger,
        "daily_returns": compute_daily_returns(ledger, initial_equity=v0),
        "cagr": cagr,
        "max_dd": max_dd,
        "parity_verified": bool(expected_cagr is not None and expected_max_dd is not None),
    }
