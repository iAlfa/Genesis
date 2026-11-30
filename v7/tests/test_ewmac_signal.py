"""100%-synthetic TDD & Hypothesis property tests for v7 EWMAC + Two-Stage Risk Parity signal."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from v7.ewmac_signal import (
    CANONICAL_EWMAC_PAIRS,
    IDM_FIXED,
    compute_ewmac_rw_std,
    compute_v7_target_weights,
)
from v7.tests.conftest import (
    SYNTH_PRIMARY_PILLAR_WEIGHTS,
    make_business_dates,
    make_synthetic_12asset_frames,
    make_synthetic_ohlcv,
)


def test_closed_form_rw_std_and_hand_calculated_ewmac_ramp() -> None:
    # Closed-form RW std must match direct finite-sum truncation of geometric series
    lf, ls = 16, 64
    qf, qs = 1.0 - 2.0 / (lf + 1.0), 1.0 - 2.0 / (ls + 1.0)
    direct = math.sqrt(sum(((qs**k) - (qf**k)) ** 2 for k in range(5000)))
    assert compute_ewmac_rw_std(lf, ls) == pytest.approx(direct, rel=1e-12, abs=1e-12)
    with pytest.raises(ValueError):
        compute_ewmac_rw_std(64, 16)

    # Strong steady uptrend -> f approaches 1.0; strong steady downtrend -> f == 0.0
    dates = make_business_dates("2020-01-02", 140)
    up_closes = 100.0 * (1.003 ** np.arange(140))
    dn_closes = 100.0 * (0.997 ** np.arange(140))
    # Add tiny alternating wiggle so daily vol is well above ZERO_STD_EPS
    wiggle = np.where(np.arange(140) % 2 == 0, 1.001, 0.999)
    res = compute_v7_target_weights(
        risky_frames={
            "UP": make_synthetic_ohlcv(dates, up_closes * wiggle),
            "DN": make_synthetic_ohlcv(dates, dn_closes * wiggle),
        },
        pillar_weights={"UP": 0.5, "DN": 0.5},
        target_vol=0.08,
        ewmac_pairs=((8, 32), (16, 64), (32, 128)),
        vol_window=40,
        cov_window=60,
        cash_ticker="SHV",
    )
    # After 120 days, UP must have strong positive forecast & weight; DN must have 0.0 forecast & weight
    assert float(res["forecasts"].loc[dates[-1], "UP"]) > 0.80
    assert float(res["forecasts"].loc[dates[-1], "DN"]) == 0.0
    assert float(res["target_weights"].loc[dates[-1], "DN"]) == 0.0
    assert float(res["target_weights"].loc[dates[-1], "UP"]) > 0.0
    assert float(res["target_weights"].loc[dates[-1]].sum()) == pytest.approx(1.0, abs=1e-12)


def test_stage2_covariance_vol_cap_scales_down_correlated_assets() -> None:
    """When two assets are 100% correlated and both trending up, Stage-2 cov cap must keep port vol <= target_vol."""
    dates = make_business_dates("2020-01-02", 160)
    rng = np.random.default_rng(7)
    base_rets = 0.005 + rng.normal(0.0, 0.010, size=160)
    closes = [100.0]
    for r in base_rets[1:]:
        closes.append(closes[-1] * (1.0 + float(r)))
    df_a = make_synthetic_ohlcv(dates, closes)
    df_b = make_synthetic_ohlcv(dates, np.array(closes) * 1.1)  # identical daily returns -> corr = 1.0

    target_vol = 0.08
    res = compute_v7_target_weights(
        risky_frames={"A": df_a, "B": df_b},
        pillar_weights={"A": 0.5, "B": 0.5},
        target_vol=target_vol,
        ewmac_pairs=((8, 32), (16, 64), (32, 128)),
        vol_window=40,
        cov_window=60,
        cash_ticker="SHV",
    )
    # On valid dates >= 60, realized ex-ante portfolio vol of final target risky weights must never exceed target_vol + eps
    assert IDM_FIXED == pytest.approx(2.0)
    assert (res["post_cap_port_vol"].iloc[60:] <= target_vol + 1e-10).all()
    # Because IDM=2.0 with corr=1.0 creates stage1 port vol ~ 2*target_vol*f, stage2 cap must actively fire
    assert float(res["stage2_vol_scale"].iloc[60:].min()) < 0.75


def test_causal_prefix_invariance_and_flatline_guard() -> None:
    dates, risky, _ = make_synthetic_12asset_frames(n_days=140, seed=19)
    full = compute_v7_target_weights(
        risky_frames=risky,
        pillar_weights=SYNTH_PRIMARY_PILLAR_WEIGHTS,
        target_vol=0.08,
        ewmac_pairs=CANONICAL_EWMAC_PAIRS,
        cash_ticker="SHV",
    )

    cutoff = 100
    shocked = {t: df.copy() for t, df in risky.items()}
    for df_s in shocked.values():
        df_s.iloc[cutoff + 1 :, :4] *= 0.35
    res_shocked = compute_v7_target_weights(
        risky_frames=shocked,
        pillar_weights=SYNTH_PRIMARY_PILLAR_WEIGHTS,
        target_vol=0.08,
        ewmac_pairs=CANONICAL_EWMAC_PAIRS,
        cash_ticker="SHV",
    )
    pd.testing.assert_frame_equal(
        full["target_weights"].iloc[60 : cutoff + 1],
        res_shocked["target_weights"].iloc[60 : cutoff + 1],
        atol=1e-15,
        rtol=0.0,
    )

    flat_df = make_synthetic_ohlcv(dates[:80], np.full(80, 100.0))
    with pytest.raises(ValueError, match="ZERO_STD_EPS"):
        compute_v7_target_weights(
            risky_frames={"FLAT": flat_df},
            pillar_weights={"FLAT": 1.0},
            target_vol=0.08,
            ewmac_pairs=((8, 32),),
            vol_window=40,
            cov_window=60,
        )


@settings(max_examples=20, deadline=None)
@given(
    rets_a=st.lists(st.floats(min_value=-0.06, max_value=0.06, allow_nan=False, allow_infinity=False), min_size=75, max_size=75),
    target_vol=st.floats(min_value=0.04, max_value=0.18, allow_nan=False, allow_infinity=False),
)
def test_hypothesis_simplex_bounds_and_port_vol_cap(rets_a: list[float], target_vol: float) -> None:
    arr = np.asarray(rets_a, dtype=float) + np.where(np.arange(75) % 2 == 0, 2e-4, -2e-4)
    dates = make_business_dates("2020-01-02", 76)
    closes_a = [100.0]
    for r in arr:
        closes_a.append(closes_a[-1] * (1.0 + float(r)))
    closes_b = 100.0 * (1.001 ** np.arange(76)) * np.where(np.arange(76) % 2 == 0, 1.002, 0.998)
    res = compute_v7_target_weights(
        risky_frames={"A": make_synthetic_ohlcv(dates, closes_a), "B": make_synthetic_ohlcv(dates, closes_b)},
        pillar_weights={"A": 0.5, "B": 0.5},
        target_vol=target_vol,
        ewmac_pairs=((8, 32), (16, 64)),
        vol_window=20,
        cov_window=30,
        cash_ticker="SHV",
    )
    tw = res["target_weights"].iloc[30:]
    fc = res["forecasts"].iloc[30:]
    assert (fc.to_numpy() >= -1e-12).all()
    assert (fc.to_numpy() <= 1.0 + 1e-12).all()
    assert (tw.to_numpy() >= -1e-12).all()
    assert (tw.to_numpy() <= 1.0 + 1e-12).all()
    np.testing.assert_allclose(tw.sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert (res["post_cap_port_vol"].iloc[30:] <= target_vol + 1e-10).all()
