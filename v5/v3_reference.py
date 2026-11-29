"""Self-contained Genesis v3 SPY (8%/40d) reference recomputation (zero v3 imports).

Verifies exact SHA-256 hashes against frozen v3/data/MANIFEST.json and enforces
parity to frozen v3 Gate 2 metrics (CAGR 0.071557926707, Max DD 0.143759499947)
before comparing v3 vs. v5 head-to-head over the overlapping sample.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v5.validation import ZERO_STD_EPS, assert_exact_date_alignment, normalize_price_df, sha256_file

FROZEN_V3_SPY_SHA256 = "1677615cea69692646410e1503aea23061dde4952906347a818f8089838710bd"
FROZEN_V3_SHY_SHA256 = "ae521e42ef054f462abe22cbdc5c8534551d0db16dc8cede61fa40da12804ab0"
FROZEN_V3_SPY_CAGR = 0.071557926707
FROZEN_V3_SPY_MAX_DD = 0.143759499947
REBALANCE_EPS = 1e-12


def run_v3_spy_reference(
    spy_csv_path: Path | str,
    shy_csv_path: Path | str,
    start_date: str = "2002-08-01",
    target_vol: float = 0.08,
    vol_window: int = 40,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
) -> dict[str, Any]:
    """Recompute frozen v3 SPY (8%/40d) identically and assert <= 1e-6 Gate 2 parity."""
    spy_p = Path(spy_csv_path)
    shy_p = Path(shy_csv_path)
    if sha256_file(spy_p) != FROZEN_V3_SPY_SHA256:
        raise ValueError("v3 reference SPY CSV SHA-256 mismatch vs frozen v3 manifest")
    if sha256_file(shy_p) != FROZEN_V3_SHY_SHA256:
        raise ValueError("v3 reference SHY CSV SHA-256 mismatch vs frozen v3 manifest")

    spy_df = normalize_price_df(pd.read_csv(spy_p), name="ref_spy", required_cols=("open", "close"))
    shy_df = normalize_price_df(pd.read_csv(shy_p), name="ref_shy", required_cols=("open", "close"))
    shy_first = str(shy_df.index[0])
    assert_exact_date_alignment({"SPY_active": spy_df.loc[spy_df.index >= shy_first], "SHY": shy_df})

    dates = list(spy_df.index.astype(str))
    spy_o = spy_df["open"].to_numpy(dtype=float)
    spy_c = spy_df["close"].to_numpy(dtype=float)
    shy_o = shy_df["open"].reindex(spy_df.index).to_numpy(dtype=float)
    shy_c = shy_df["close"].reindex(spy_df.index).to_numpy(dtype=float)

    rets = np.empty(len(dates), dtype=float)
    rets[0] = np.nan
    rets[1:] = (spy_c[1:] / spy_c[:-1]) - 1.0
    sq = rets ** 2
    sqrt_252 = math.sqrt(252.0)

    target_w = np.full(len(dates), np.nan, dtype=float)
    for i in range(vol_window, len(dates)):
        v = math.sqrt(float(np.mean(sq[i - vol_window + 1 : i + 1]))) * sqrt_252
        target_w[i] = 0.0 if v <= ZERO_STD_EPS else min(1.0, target_vol / v)

    first_idx = next(i for i, d in enumerate(dates) if d >= start_date)
    if first_idx < 1 or not np.isfinite(shy_o[first_idx:]).all() or not np.isfinite(shy_c[first_idx - 1 :]).all():
        raise ValueError(f"v3 reference SHY history missing prices needed at/before start_date '{start_date}'")
    n_active = len(dates) - first_idx
    close_eq = np.empty(n_active, dtype=float)
    traded_notional_arr = np.empty(n_active, dtype=float)
    open_pre_arr = np.empty(n_active, dtype=float)

    prev_eq_val = 0.0
    prev_shy_val = 0.0
    for step_idx, d_idx in enumerate(range(first_idx, len(dates))):
        tw_eq = float(target_w[d_idx - 1])
        tw_shy = 1.0 - tw_eq
        if step_idx == 0:
            open_pre = 1.0
            traded_notional = 1.0
            open_post = 1.0 - cost_rate * traded_notional
            w_eq, w_shy = tw_eq, tw_shy
        else:
            eq_pre = prev_eq_val * (spy_o[d_idx] / spy_c[d_idx - 1])
            shy_pre = prev_shy_val * (shy_o[d_idx] / shy_c[d_idx - 1])
            open_pre = eq_pre + shy_pre
            w_pre = eq_pre / open_pre
            if abs(tw_eq - w_pre) > rebalance_buffer + REBALANCE_EPS:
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
        prev_eq_val = c_eq_val
        prev_shy_val = c_shy_val
        close_eq[step_idx] = c_tot
        traded_notional_arr[step_idx] = traded_notional
        open_pre_arr[step_idx] = open_pre

    cagr = float(close_eq[-1] ** (252.0 / float(n_active)) - 1.0)
    peaks = np.maximum(1.0, np.maximum.accumulate(close_eq))
    max_dd = float(np.max((peaks - close_eq) / peaks))
    if abs(cagr - FROZEN_V3_SPY_CAGR) > 1e-6 or abs(max_dd - FROZEN_V3_SPY_MAX_DD) > 1e-6:
        raise ValueError(
            f"v3 reference parity failure: cagr={cagr:.9f} (exp {FROZEN_V3_SPY_CAGR:.9f}), "
            f"max_dd={max_dd:.9f} (exp {FROZEN_V3_SPY_MAX_DD:.9f})"
        )

    eq_ser = pd.Series(close_eq, index=pd.Index(dates[first_idx:], name="date"), name="v3_close_equity")
    shy_close_ser = pd.Series(shy_c[first_idx:], index=eq_ser.index, name="shy_close")
    prev_eq_ser = eq_ser.shift(1).fillna(1.0)
    daily_rets = (eq_ser / prev_eq_ser) - 1.0
    shy_rets = (shy_close_ser / pd.Series(shy_c[first_idx - 1 : -1], index=eq_ser.index)) - 1.0
    return {
        "cagr": cagr,
        "max_dd": max_dd,
        "annualized_turnover": float(np.mean(traded_notional_arr / open_pre_arr) * 252.0),
        "close_equity": eq_ser,
        "daily_returns": daily_rets,
        "cash_returns": shy_rets,
    }
