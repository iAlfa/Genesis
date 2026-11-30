"""Synthetic & Hypothesis property-based tests for v9/ewmac_signal.py (50/50 blended vol, TDD RED phase)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from v9.ewmac_signal import (
    CENTRE_SPEED,
    SPEED_TRIADS,
    compute_ewmac_rw_std,
    compute_v9_target_weights,
)
from v9.tests.conftest import make_business_dates, make_synthetic_ohlc


def test_closed_form_rw_std_canonical_centre_and_blended_50_50_vol() -> None:
    kf, ks = 1.0 - 2.0 / 17.0, 1.0 - 2.0 / 65.0
    expected = math.sqrt(kf**2 / (1 - kf**2) + ks**2 / (1 - ks**2) - 2 * kf * ks / (1 - kf * ks))
    assert compute_ewmac_rw_std(16, 64) == pytest.approx(expected, rel=1e-12)
    assert CENTRE_SPEED == "canonical"
    assert SPEED_TRIADS["fast"] == ((8, 32), (16, 64), (32, 128))
    assert SPEED_TRIADS["canonical"] == ((16, 64), (32, 128), (64, 256))
    assert SPEED_TRIADS["slow"] == ((24, 96), (48, 192), (96, 384))

    # Construct 300-day series: high vol days 1..190, calm days 191..299
    # Symmetric 50/50 blended vol MUST equal exact midpoint 0.5*v40 + 0.5*v126 (strictly between v40 and v126)!
    dates = make_business_dates("2018-01-02", 300)
    rets = np.zeros(300, dtype=float)
    for t in range(1, 190):
        rets[t] = 0.002 + (0.025 if t % 2 == 0 else -0.021)
    for t in range(190, 300):
        rets[t] = 0.002 + (0.001 if t % 2 == 0 else -0.0005)
    closes = 100.0 * np.cumprod(1.0 + rets)
    frames = {"A": make_synthetic_ohlc(dates, closes)}

    out_blend = compute_v9_target_weights(
        frames, ("A",), "CASH", {"A": 1.0}, sigma_target=0.08, speed_name="canonical",
        first_signal_date=dates[260], use_blended_vol=True,
    )
    out_40 = compute_v9_target_weights(
        frames, ("A",), "CASH", {"A": 1.0}, sigma_target=0.08, speed_name="canonical",
        first_signal_date=dates[260], use_blended_vol=False,
    )
    v40_hand = math.sqrt(float(np.mean(rets[221:261] ** 2))) * math.sqrt(252.0)
    v126_hand = math.sqrt(float(np.mean(rets[135:261] ** 2))) * math.sqrt(252.0)
    v_blend_hand = 0.5 * v40_hand + 0.5 * v126_hand
    assert float(out_blend["sizing_vol"].loc[dates[260], "A"]) == pytest.approx(v_blend_hand, rel=1e-12)
    assert float(out_40["sizing_vol"].loc[dates[260], "A"]) == pytest.approx(v40_hand, rel=1e-12)
    assert v40_hand < float(out_blend["sizing_vol"].loc[dates[260], "A"]) < v126_hand


def test_blended_stage2_cov_cap_and_causal_prefix_invariance() -> None:
    dates = make_business_dates("2018-01-02", 310)
    rng = np.random.default_rng(7)
    base = 0.004 + rng.normal(0.0, 0.015, size=310)
    base[0] = 0.0
    frames = {}
    for t in ("A", "B", "C"):
        r = base + rng.normal(0.0, 0.002, size=310)
        r[0] = 0.0
        frames[t] = make_synthetic_ohlc(dates, 100.0 * np.cumprod(1.0 + r))
    p_w = {"A": 1.0 / 3.0, "B": 1.0 / 3.0, "C": 1.0 / 3.0}

    full = compute_v9_target_weights(
        frames, ("A", "B", "C"), "CASH", p_w, sigma_target=0.08, speed_name="canonical",
        first_signal_date=dates[260], use_blended_vol=True,
    )
    assert float(full["stage2_capped_port_vol"].loc[dates[260]:].max()) <= 0.08 + 1e-10

    mutated = {k: v.copy() for k, v in frames.items()}
    for t in ("A", "B", "C"):
        mutated[t].iloc[281:, mutated[t].columns.get_loc("close")] *= 0.25
    full_mut = compute_v9_target_weights(
        mutated, ("A", "B", "C"), "CASH", p_w, sigma_target=0.08, speed_name="canonical",
        first_signal_date=dates[260], use_blended_vol=True,
    )
    pd.testing.assert_frame_equal(
        full["target_weights"].loc[:dates[280]],
        full_mut["target_weights"].loc[:dates[280]],
        atol=1e-12,
        rtol=0.0,
    )

    flat = make_synthetic_ohlc(dates, np.full(310, 100.0))
    with pytest.raises(ValueError, match="Flatline|ZERO_STD_EPS"):
        compute_v9_target_weights(
            {"A": flat}, ("A",), "CASH", {"A": 1.0}, sigma_target=0.08, speed_name="canonical",
            first_signal_date=dates[260],
        )


@settings(max_examples=20, deadline=None)
@given(
    drift=st.floats(min_value=-0.004, max_value=0.008),
    vol=st.floats(min_value=0.003, max_value=0.03),
    sigma_t=st.sampled_from([0.06, 0.08, 0.10]),
)
def test_hypothesis_simplex_bounds_and_stage2_vol_cap(drift: float, vol: float, sigma_t: float) -> None:
    dates = make_business_dates("2019-01-02", 290)
    rng = np.random.default_rng(19)
    frames = {}
    for t in ("X", "Y"):
        wiggle = np.where(np.arange(290) % 2 == 0, 2e-4, -2e-4)
        r = np.clip(drift + rng.normal(0.0, vol, size=290) + wiggle, -0.2, 0.2)
        r[0] = 0.0
        frames[t] = make_synthetic_ohlc(dates, 100.0 * np.cumprod(1.0 + r))
    res = compute_v9_target_weights(
        frames, ("X", "Y"), "SHV", {"X": 0.5, "Y": 0.5}, sigma_target=sigma_t, speed_name="canonical",
        first_signal_date=dates[260],
    )
    tw = res["target_weights"].loc[dates[260]:]
    assert (tw.to_numpy() >= -1e-12).all()
    assert np.allclose(tw.sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert float(res["stage2_capped_port_vol"].loc[dates[260]:].max()) <= sigma_t + 1e-10
