"""Self-contained Genesis v3 SPY (8%/40d) reference recomputation (zero v3 imports)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v7.validation import (
    ZERO_STD_EPS,
    assert_exact_date_alignment,
    normalize_price_df,
    sha256_file,
)

FROZEN_V3_SPY_SHA256 = "1677615cea69692646410e1503aea23061dde4952906347a818f8089838710bd"
FROZEN_V3_SHY_SHA256 = "ae521e42ef054f462abe22cbdc5c8534551d0db16dc8cede61fa40da12804ab0"
FROZEN_V3_SPY_CAGR = 0.071557926707
FROZEN_V3_SPY_MAX_DD = 0.143759499947
FROZEN_V3_START = "2002-08-01"


def run_v3_spy_reference(
    ref_spy_path: Path | str,
    ref_shy_path: Path | str,
    target_vol: float = 0.08,
    vol_window: int = 40,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
) -> dict[str, Any]:
    """Recompute frozen Genesis v3 SPY (8%/40d) + SHY benchmark directly from SHA-verified CSVs."""
    p_spy, p_shy = Path(ref_spy_path), Path(ref_shy_path)
    if sha256_file(p_spy) != FROZEN_V3_SPY_SHA256:
        raise ValueError(f"Frozen v3 SPY SHA-256 mismatch: {sha256_file(p_spy)}")
    if sha256_file(p_shy) != FROZEN_V3_SHY_SHA256:
        raise ValueError(f"Frozen v3 SHY SHA-256 mismatch: {sha256_file(p_shy)}")

    spy_full = normalize_price_df(pd.read_csv(p_spy), name="ref_spy", required_cols=("open", "close"))
    shy_df = normalize_price_df(pd.read_csv(p_shy), name="ref_shy", required_cols=("open", "close"))

    spy_full_closes = spy_full["close"].to_numpy(dtype=float)
    spy_full_rets = np.zeros(len(spy_full_closes), dtype=float)
    spy_full_rets[1:] = (spy_full_closes[1:] / spy_full_closes[:-1]) - 1.0
    sqrt_252 = math.sqrt(252.0)
    full_tw = np.full(len(spy_full_closes), np.nan, dtype=float)
    for i in range(vol_window, len(spy_full_closes)):
        rms = math.sqrt(float(np.mean(spy_full_rets[i - vol_window + 1 : i + 1] ** 2))) * sqrt_252
        full_tw[i] = 1.0 if rms <= ZERO_STD_EPS else min(1.0, target_vol / rms)
    tw_full_ser = pd.Series(full_tw, index=spy_full.index)

    common_dates = [d for d in shy_df.index if d in spy_full.index]
    spy_df = spy_full.loc[common_dates]
    shy_df = shy_df.loc[common_dates]
    dates = assert_exact_date_alignment({"SPY": spy_df, "SHY": shy_df})
    first_idx = next((i for i, d in enumerate(dates) if d >= FROZEN_V3_START), -1)
    if first_idx < 1:
        raise ValueError(f"FROZEN_V3_START '{FROZEN_V3_START}' requires >= 1 prior bar, got first_idx={first_idx}")

    spy_o = spy_df["open"].to_numpy(dtype=float)
    spy_c = spy_df["close"].to_numpy(dtype=float)
    shy_o = shy_df["open"].to_numpy(dtype=float)
    shy_c = shy_df["close"].to_numpy(dtype=float)
    tw_eq_arr = tw_full_ser.loc[dates].to_numpy(dtype=float)

    n_active = len(dates) - first_idx
    close_eq = np.empty(n_active, dtype=float)
    traded_notional_arr = np.empty(n_active, dtype=float)
    open_pre_arr = np.empty(n_active, dtype=float)
    prev_eq_val, prev_shy_val = 0.0, 0.0

    for step_idx, d_idx in enumerate(range(first_idx, len(dates))):
        tw_eq = float(tw_eq_arr[d_idx - 1])
        if not math.isfinite(tw_eq):
            raise ValueError(f"Non-finite v3 target weight on signal date '{dates[d_idx - 1]}'")
        tw_shy = 1.0 - tw_eq
        if step_idx == 0:
            open_pre = 1.0
            traded_notional = 1.0
            open_post = open_pre - cost_rate * traded_notional
            w_eq, w_shy = tw_eq, tw_shy
        else:
            op_eq = prev_eq_val * (spy_o[d_idx] / spy_c[d_idx - 1])
            op_shy = prev_shy_val * (shy_o[d_idx] / shy_c[d_idx - 1])
            open_pre = op_eq + op_shy
            w_pre = op_eq / open_pre
            if abs(w_pre - tw_eq) > rebalance_buffer + 1e-12:
                traded_notional = open_pre * (abs(tw_eq - w_pre) + abs(tw_shy - (1.0 - w_pre)))
                open_post = open_pre - cost_rate * traded_notional
                w_eq, w_shy = tw_eq, tw_shy
            else:
                traded_notional = 0.0
                open_post = open_pre
                w_eq, w_shy = w_pre, 1.0 - w_pre

        c_eq_val = (open_post * w_eq) * (spy_c[d_idx] / spy_o[d_idx])
        c_shy_val = (open_post * w_shy) * (shy_c[d_idx] / shy_o[d_idx])
        c_tot = c_eq_val + c_shy_val
        prev_eq_val, prev_shy_val = c_eq_val, c_shy_val
        close_eq[step_idx] = c_tot
        traded_notional_arr[step_idx] = traded_notional
        open_pre_arr[step_idx] = open_pre

    cagr = float(close_eq[-1] ** (252.0 / float(n_active)) - 1.0)
    peaks = np.maximum(1.0, np.maximum.accumulate(close_eq))
    max_dd = float(np.max((peaks - close_eq) / peaks))
    if (
        not math.isfinite(cagr)
        or not math.isfinite(max_dd)
        or abs(cagr - FROZEN_V3_SPY_CAGR) > 1e-6
        or abs(max_dd - FROZEN_V3_SPY_MAX_DD) > 1e-6
    ):
        raise ValueError(
            f"v3 reference parity failure: cagr={cagr:.9f} (exp {FROZEN_V3_SPY_CAGR:.9f}), "
            f"max_dd={max_dd:.9f} (exp {FROZEN_V3_SPY_MAX_DD:.9f})"
        )

    eq_ser = pd.Series(close_eq, index=pd.Index(dates[first_idx:], name="date"), name="v3_close_equity")
    shy_close_ser = pd.Series(shy_c[first_idx:], index=eq_ser.index, name="shy_close")
    daily_rets = (eq_ser / eq_ser.shift(1).fillna(1.0)) - 1.0
    shy_rets = (shy_close_ser / pd.Series(shy_c[first_idx - 1 : -1], index=eq_ser.index)) - 1.0
    return {
        "cagr": cagr,
        "max_dd": max_dd,
        "annualized_turnover": float(np.sum(traded_notional_arr / open_pre_arr) * (252.0 / float(n_active))),
        "close_equity": eq_ser,
        "daily_returns": daily_rets,
        "cash_returns": shy_rets,
    }
