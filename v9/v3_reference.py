"""Self-contained frozen v3 (SPEC_v3.0.md: 8% VT / 40d RMS / 5% band on SPY+SHY) replay for C5 complementarity."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v9.validation import ZERO_STD_EPS

FROZEN_V3_SPY_SHA256: str = "1677615cea69692646410e1503aea23061dde4952906347a818f8089838710bd"
FROZEN_V3_SHY_SHA256: str = "ae521e42ef054f462abe22cbdc5c8534551d0db16dc8cede61fa40da12804ab0"


def replay_frozen_v3_on_overlap(
    spy_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    overlap_dates: pd.Index,
    sigma_target: float = 0.08,
    vol_window: int = 40,
    band: float = 0.05,
    cost_rate: float = 0.0003,
) -> dict[str, Any]:
    """Replay frozen SPEC_v3.0.md (pure 8% VT / 40d zero-mean RMS / 5% band on SPY + SHY) and slice to overlap."""
    if len(spy_df) < vol_window + 5:
        raise ValueError("Insufficient SPY history for frozen v3 40d vol warm-up")

    # Compute SPY 40d RMS vol & target weights on FULL spy_df BEFORE aligning to shy_df (SPEC_v3.0.md Section 2.1)
    spy_full_c = spy_df["close"].to_numpy(dtype=float)
    rets_full = np.zeros(len(spy_full_c), dtype=float)
    rets_full[1:] = (spy_full_c[1:] / spy_full_c[:-1]) - 1.0
    tw_full = np.full(len(spy_full_c), np.nan, dtype=float)
    sqrt_252 = math.sqrt(252.0)
    for t in range(vol_window, len(spy_full_c)):
        v = math.sqrt(float(np.mean(rets_full[t - vol_window + 1 : t + 1] ** 2))) * sqrt_252
        tw_full[t] = min(1.0, sigma_target / v) if v > ZERO_STD_EPS else 1.0
    tw_ser = pd.Series(tw_full, index=spy_df.index, name="tw_spy")

    common = spy_df.index.intersection(shy_df.index)
    if len(common) < 5:
        raise ValueError("Insufficient SPY/SHY overlap for frozen v3 replay")
    spy = spy_df.loc[common]
    shy = shy_df.loc[common]
    tw_aligned = tw_ser.loc[common].to_numpy(dtype=float)
    dates = common.astype(str).tolist()
    n = len(dates)

    spy_o = spy["open"].to_numpy(dtype=float)
    spy_c = spy["close"].to_numpy(dtype=float)
    shy_o = shy["open"].to_numpy(dtype=float)
    shy_c = shy["close"].to_numpy(dtype=float)

    ov_list = overlap_dates.astype(str).tolist()
    if len(ov_list) < 2:
        raise ValueError("overlap_dates must have at least 2 dates")
    if ov_list[0] not in common:
        raise ValueError(f"overlap start {ov_list[0]} not found in SPY/SHY common dates")

    v3_start_target = "2002-08-01"
    start_candidates = [
        i for i, d in enumerate(dates)
        if d >= v3_start_target and i >= 1 and math.isfinite(float(tw_aligned[i - 1]))
    ]
    if not start_candidates:
        first_idx = dates.index(ov_list[0])
    else:
        first_idx = min(start_candidates[0], dates.index(ov_list[0]))

    if first_idx < 1 or not math.isfinite(float(tw_aligned[first_idx - 1])):
        raise ValueError(f"Insufficient warm-up before first_idx={first_idx}")

    eq_arr = np.full(n, np.nan, dtype=float)
    equity = 1.0
    w_spy, w_shy = 0.0, 1.0

    for t in range(first_idx, n):
        tw = float(tw_aligned[t - 1])
        if not math.isfinite(tw) or tw < 0.0 or tw > 1.0:
            raise ValueError(f"Invalid frozen v3 target weight {tw} at idx {t - 1}")
        if t == first_idx:
            open_pre = 1.0
            new_spy = tw
            new_shy = 1.0 - new_spy
            # DEC-3 / DEC-7: Day-1 enters from USD cash -> one-side notional = 1.0
            trn = 1.0
        else:
            on_spy = w_spy * (spy_o[t] / spy_c[t - 1])
            on_shy = w_shy * (shy_o[t] / shy_c[t - 1])
            port_on = on_spy + on_shy
            open_pre = equity * port_on
            wp_spy, wp_shy = on_spy / port_on, on_shy / port_on
            # DEC-9: strict band + 1e-12 numerical guard
            new_spy = tw if abs(tw - wp_spy) > band + 1e-12 else wp_spy
            new_shy = 1.0 - new_spy
            trn = abs(new_spy - wp_spy) + abs(new_shy - wp_shy)

        open_post = open_pre * (1.0 - cost_rate * trn) if trn > ZERO_STD_EPS else open_pre
        in_spy = new_spy * (spy_c[t] / spy_o[t])
        in_shy = new_shy * (shy_c[t] / shy_o[t])
        port_in = in_spy + in_shy
        equity = open_post * port_in
        w_spy, w_shy = in_spy / port_in, in_shy / port_in
        eq_arr[t] = equity

    full_eq = pd.Series(eq_arr, index=common, name="v3_equity").dropna()
    ov_idx = pd.Index(ov_list, name="date")
    if not ov_idx.isin(full_eq.index).all():
        raise ValueError("Not all overlap_dates covered by frozen v3 replay")
    sliced = full_eq.loc[ov_idx]
    rebased = sliced / float(sliced.iloc[0])
    return {"equity": rebased, "full_equity": full_eq}
