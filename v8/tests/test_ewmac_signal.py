"""Synthetic & Hypothesis property-based tests for v8/ewmac_signal.py (TDD RED phase)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from v8.ewmac_signal import (
    SPEED_TRIADS,
    compute_ewmac_rw_std,
    compute_v8_target_weights,
)
from v8.tests.conftest import make_business_dates, make_synthetic_ohlc


def test_closed_form_rw_std_and_asymmetric_max_40_126_vol() -> None:
    # Exact closed-form random-walk std for (24, 96)
    kf, ks = 1.0 - 2.0 / 25.0, 1.0 - 2.0 / 97.0
    expected = math.sqrt(kf**2 / (1 - kf**2) + ks**2 / (1 - ks**2) - 2 * kf * ks / (1 - kf * ks))
    assert compute_ewmac_rw_std(24, 96) == pytest.approx(expected, rel=1e-12)
    assert SPEED_TRIADS["slow"] == ((24, 96), (48, 192), (96, 384))
    assert SPEED_TRIADS["medium"] == ((16, 64), (32, 128), (64, 256))
    assert SPEED_TRIADS["very_slow"] == ((32, 128), (64, 256), (128, 512))

    # Construct 300-day series: high vol during days 1..190, then calm lull days 191..299
    # Asymmetric max(40d, 126d) vol MUST remain elevated (dominated by 126d) vs plain 40d RMS!
    dates = make_business_dates("2018-01-02", 300)
    rets = np.zeros(300, dtype=float)
    for t in range(1, 190):
        rets[t] = 0.002 + (0.025 if t % 2 == 0 else -0.021)
    for t in range(190, 300):
        rets[t] = 0.002 + (0.001 if t % 2 == 0 else -0.0005)
    closes = 100.0 * np.cumprod(1.0 + rets)
    frames = {"A": make_synthetic_ohlc(dates, closes)}
    p_w = {"A": 1.0}

    out_asym = compute_v8_target_weights(
        frames, ("A",), "CASH", p_w, sigma_target=0.08, speed_name="slow",
        first_signal_date=dates[260], use_asymmetric_vol=True,
    )
    out_40 = compute_v8_target_weights(
        frames, ("A",), "CASH", p_w, sigma_target=0.08, speed_name="slow",
        first_signal_date=dates[260], use_asymmetric_vol=False,
    )
    # On day 260 (70 days after high-vol burst ended), 40d vol is tiny while 126d vol still sees the burst!
    assert float(out_asym["sizing_vol"].loc[dates[260], "A"]) > 2.0 * float(out_40["sizing_vol"].loc[dates[260], "A"])
    # Therefore asymmetric sizing weight must be strictly smaller (no chasing calm lulls!)
    assert float(out_asym["target_weights"].loc[dates[260], "A"]) < float(out_40["target_weights"].loc[dates[260], "A"])


def test_asymmetric_stage2_cov_cap_max_60_126_and_causal_prefix_invariance() -> None:
    dates = make_business_dates("2018-01-02", 310)
    rng = np.random.default_rng(7)
    base = 0.004 + rng.normal(0.0, 0.015, size=310)
    base[0] = 0.0
    frames = {}
    for k, t in enumerate(("A", "B", "C")):
        r = base + rng.normal(0.0, 0.002, size=310)
        r[0] = 0.0
        frames[t] = make_synthetic_ohlc(dates, 100.0 * np.cumprod(1.0 + r))
    p_w = {"A": 1.0 / 3.0, "B": 1.0 / 3.0, "C": 1.0 / 3.0}

    full = compute_v8_target_weights(
        frames, ("A", "B", "C"), "CASH", p_w, sigma_target=0.08, speed_name="slow",
        first_signal_date=dates[260], use_asymmetric_vol=True,
    )
    # Stage-2 cap must hold both 60d and 126d portfolio vol <= sigma_target + 1e-10
    assert float(full["stage2_capped_port_vol"].loc[dates[260]:].max()) <= 0.08 + 1e-10

    # Strict causal prefix invariance: mutating future prices after day 280 cannot affect day 280 weights
    mutated = {k: v.copy() for k, v in frames.items()}
    for t in ("A", "B", "C"):
        mutated[t].iloc[281:, mutated[t].columns.get_loc("close")] *= 0.25
    full_mut = compute_v8_target_weights(
        mutated, ("A", "B", "C"), "CASH", p_w, sigma_target=0.08, speed_name="slow",
        first_signal_date=dates[260], use_asymmetric_vol=True,
    )
    pd.testing.assert_frame_equal(
        full["target_weights"].loc[:dates[280]],
        full_mut["target_weights"].loc[:dates[280]],
        atol=1e-12,
        rtol=0.0,
    )

    # Flatline zero-vol window must fail closed
    flat = make_synthetic_ohlc(dates, np.full(310, 100.0))
    with pytest.raises(ValueError, match="flatline|zero|ZERO_STD_EPS"):
        compute_v8_target_weights(
            {"A": flat}, ("A",), "CASH", {"A": 1.0}, sigma_target=0.08, speed_name="slow",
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
    res = compute_v8_target_weights(
        frames, ("X", "Y"), "SHV", {"X": 0.5, "Y": 0.5}, sigma_target=sigma_t, speed_name="slow",
        first_signal_date=dates[260],
    )
    tw = res["target_weights"].loc[dates[260]:]
    assert (tw.to_numpy() >= -1e-12).all()
    assert np.allclose(tw.sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert float(res["stage2_capped_port_vol"].loc[dates[260]:].max()) <= sigma_t + 1e-10
