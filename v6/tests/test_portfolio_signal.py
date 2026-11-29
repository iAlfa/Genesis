"""100%-synthetic TDD & property-based tests for v6 dual-horizon RMS signal."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from v6.portfolio_signal import compute_stage2_dual_weights
from v6.tests.conftest import (
    make_business_dates,
    make_synthetic_multi_asset_frames,
    make_synthetic_ohlcv,
)


def test_dual_horizon_hand_calculated_spike_and_aftershock_envelope() -> None:
    """Prove max(RMS_short, RMS_long) reacts fast to spikes and holds conservative through aftershocks."""
    dates = make_business_dates("2020-01-02", 12)
    # Construct single-asset 100% weight returns so basket_ret == asset_ret exactly
    # Days 1..6: calm +0.002; Day 7: crash -0.05; Days 8..11: calm +0.001
    rets = [0.0, 0.002, 0.002, 0.002, 0.002, 0.002, 0.002, -0.05, 0.001, 0.001, 0.001, 0.001]
    closes = [100.0]
    for r in rets[1:]:
        closes.append(closes[-1] * (1.0 + r))
    df = make_synthetic_ohlcv(dates, closes)

    res = compute_stage2_dual_weights(
        risky_frames={"EQ": df},
        base_weights={"EQ": 1.0},
        target_vol=0.08,
        vol_window_short=3,
        vol_window_long=6,
        cash_ticker="BIL",
    )

    # On day 7 (crash -5%): short window [5,6,7] has huge RMS > long window [2..7]
    rms_s_7 = math.sqrt(np.mean(np.array([0.002, 0.002, -0.05]) ** 2)) * math.sqrt(252.0)
    rms_l_7 = math.sqrt(np.mean(np.array([0.002, 0.002, 0.002, 0.002, 0.002, -0.05]) ** 2)) * math.sqrt(252.0)
    assert rms_s_7 > rms_l_7
    assert float(res["basket_vol"].iloc[7]) == pytest.approx(rms_s_7, abs=1e-12)
    assert float(res["risky_scale"].iloc[7]) == pytest.approx(min(1.0, 0.08 / rms_s_7), abs=1e-12)

    # On day 10 (3 calm days after crash): short window [8,9,10] is calm (0.001),
    # while long window [5..10] STILL remembers day 7 crash -> max() uses slow window!
    rms_s_10 = math.sqrt(np.mean(np.array([0.001, 0.001, 0.001]) ** 2)) * math.sqrt(252.0)
    rms_l_10 = math.sqrt(np.mean(np.array([0.002, 0.002, -0.05, 0.001, 0.001, 0.001]) ** 2)) * math.sqrt(252.0)
    assert rms_l_10 > rms_s_10
    assert float(res["basket_vol"].iloc[10]) == pytest.approx(rms_l_10, abs=1e-12)
    assert float(res["risky_scale"].iloc[10]) == pytest.approx(min(1.0, 0.08 / rms_l_10), abs=1e-12)

    # Warm-up dates < vol_window_long must be NaN
    assert res["basket_vol"].iloc[:6].isna().all()


def test_dual_horizon_prefix_invariance_zero_lookahead() -> None:
    _dates, risky, _ = make_synthetic_multi_asset_frames(n_days=90, seed=11)
    base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    full = compute_stage2_dual_weights(risky, base, target_vol=0.08, vol_window_short=15, vol_window_long=45)

    # Mutate all prices strictly after cutoff=65 -> signals through cutoff must stay bit-identical
    cutoff = 65
    shocked = {t: df.copy() for t, df in risky.items()}
    for df_s in shocked.values():
        df_s.iloc[cutoff + 1 :, :4] *= 0.40
    res_shocked = compute_stage2_dual_weights(shocked, base, target_vol=0.08, vol_window_short=15, vol_window_long=45)

    pd.testing.assert_frame_equal(
        full["target_weights"].iloc[45 : cutoff + 1],
        res_shocked["target_weights"].iloc[45 : cutoff + 1],
        atol=1e-15,
        rtol=0.0,
    )


def test_dual_horizon_rejects_bad_windows_and_flatline() -> None:
    dates = make_business_dates("2020-01-02", 60)
    flat_df = make_synthetic_ohlcv(dates, np.full(60, 100.0))
    with pytest.raises(ValueError, match="ZERO_STD_EPS"):
        compute_stage2_dual_weights({"SPY": flat_df}, {"SPY": 1.0}, 0.08, 10, 30)

    _, risky, _ = make_synthetic_multi_asset_frames(n_days=70, seed=5)
    base = {"SPY": 0.5, "IEF": 0.3, "GLD": 0.2}
    with pytest.raises(ValueError, match="vol_window_short"):
        compute_stage2_dual_weights(risky, base, 0.08, 45, 45)
    with pytest.raises(ValueError, match="vol_window_short"):
        compute_stage2_dual_weights(risky, base, 0.08, 60, 30)


@settings(max_examples=25, deadline=None)
@given(
    rets_spy=st.lists(st.floats(min_value=-0.08, max_value=0.08, allow_nan=False, allow_infinity=False), min_size=40, max_size=40),
    target_vol=st.floats(min_value=0.03, max_value=0.20, allow_nan=False, allow_infinity=False),
)
def test_hypothesis_dual_horizon_simplex_and_envelope_domination(rets_spy: list[float], target_vol: float) -> None:
    # Ensure non-flatline via tiny deterministic wiggle
    arr = np.array(rets_spy, dtype=float)
    if float(np.max(np.abs(arr))) < 1e-4:
        arr[0] = 0.005
    dates = make_business_dates("2020-01-02", 41)
    closes = [100.0]
    for r in arr:
        closes.append(closes[-1] * (1.0 + float(r)))
    df_a = make_synthetic_ohlcv(dates, closes)
    df_b = make_synthetic_ohlcv(dates, np.linspace(100.0, 104.0, 41))
    res = compute_stage2_dual_weights(
        {"A": df_a, "B": df_b},
        {"A": 0.6, "B": 0.4},
        target_vol=target_vol,
        vol_window_short=5,
        vol_window_long=15,
        cash_ticker="BIL",
    )
    tw = res["target_weights"].iloc[15:]
    assert (tw.to_numpy() >= -1e-12).all()
    assert (tw.to_numpy() <= 1.0 + 1e-12).all()
    np.testing.assert_allclose(tw.sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert (res["basket_vol"].iloc[15:] >= res["basket_vol_short"].iloc[15:] - 1e-15).all()
    assert (res["basket_vol"].iloc[15:] >= res["basket_vol_long"].iloc[15:] - 1e-15).all()
