"""TDD tests for Stage-1 fixed basket + Stage-2 zero-mean RMS vol signal."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from v5.portfolio_signal import compute_stage2_weights
from v5.tests.conftest import make_business_dates, make_synthetic_ohlcv


def test_stage2_hand_calculated_zero_mean_rms_and_cap() -> None:
    """Verify exact basket return, zero-mean RMS formula, min(1, tgt/vol) cap, and causal NaNs."""
    dates = make_business_dates("2020-01-02", 6)
    # SPY (50%), IEF (30%), GLD (20%); cash BIL
    # Construct known daily returns for days 1..5:
    # SPY rets: +0.02, -0.02, +0.02, -0.02, +0.002
    # IEF rets: +0.00,  0.00,  0.00,  0.00, +0.002
    # GLD rets: +0.00,  0.00,  0.00,  0.00, +0.002
    # Basket daily rets: +0.01, -0.01, +0.01, -0.01, +0.002
    def _from_rets(rets: list[float]) -> list[float]:
        px = [100.0]
        for r in rets:
            px.append(px[-1] * (1.0 + r))
        return px

    risky = {
        "SPY": make_synthetic_ohlcv(dates, _from_rets([0.02, -0.02, 0.02, -0.02, 0.002])),
        "IEF": make_synthetic_ohlcv(dates, _from_rets([0.0, 0.0, 0.0, 0.0, 0.002])),
        "GLD": make_synthetic_ohlcv(dates, _from_rets([0.0, 0.0, 0.0, 0.0, 0.002])),
    }
    base_weights = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}

    sig = compute_stage2_weights(
        risky_frames=risky,
        base_weights=base_weights,
        target_vol=0.08,
        vol_window=3,
        cash_ticker="BIL",
    )

    # First 3 bars (idx 0, 1, 2) must be NaN for window=3 (needs 3 daily returns: idx 1, 2, 3)
    assert sig["target_weights"].iloc[:3].isna().all().all()

    # At idx=3 (dates[3]): basket rets in window = [0.01, -0.01, 0.01]
    # zero-mean RMS daily = 0.01, ann_vol = 0.01 * sqrt(252) = 0.15874507866
    expected_vol_3 = 0.01 * math.sqrt(252.0)
    expected_scale_3 = min(1.0, 0.08 / expected_vol_3)
    assert float(sig["basket_vol"].iloc[3]) == pytest.approx(expected_vol_3, rel=1e-12)
    assert float(sig["risky_scale"].iloc[3]) == pytest.approx(expected_scale_3, rel=1e-12)
    assert float(sig["target_weights"].loc[dates[3], "SPY"]) == pytest.approx(0.50 * expected_scale_3, rel=1e-12)
    assert float(sig["target_weights"].loc[dates[3], "IEF"]) == pytest.approx(0.30 * expected_scale_3, rel=1e-12)
    assert float(sig["target_weights"].loc[dates[3], "GLD"]) == pytest.approx(0.20 * expected_scale_3, rel=1e-12)
    assert float(sig["target_weights"].loc[dates[3], "BIL"]) == pytest.approx(1.0 - expected_scale_3, rel=1e-12)

    # At idx=5 with high target_vol=0.20 -> triggers cap=1.0
    # window rets = [-0.01, +0.01, +0.002] -> rms = sqrt((0.0001+0.0001+0.000004)/3)*sqrt(252) ~ 0.1310
    sig_capped = compute_stage2_weights(
        risky_frames=risky,
        base_weights=base_weights,
        target_vol=0.20,
        vol_window=3,
        cash_ticker="BIL",
    )
    assert float(sig_capped["risky_scale"].iloc[5]) == pytest.approx(1.0, abs=1e-12)
    assert float(sig_capped["target_weights"].loc[dates[5], "BIL"]) == pytest.approx(0.0, abs=1e-12)
    assert float(sig_capped["target_weights"].loc[dates[5], "SPY"]) == pytest.approx(0.50, abs=1e-12)


def test_stage2_prefix_invariance_zero_lookahead(synthetic_multi_asset_frames=None) -> None:
    from v5.tests.conftest import make_synthetic_multi_asset_frames

    dates, risky, _ = make_synthetic_multi_asset_frames(n_days=80, seed=7)
    base_weights = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    sig_a = compute_stage2_weights(risky, base_weights, target_vol=0.08, vol_window=20)

    # Corrupt all prices strictly after index 50
    risky_b = {t: df.copy() for t, df in risky.items()}
    for df in risky_b.values():
        df.iloc[51:] = df.iloc[51:] * 5.0
    sig_b = compute_stage2_weights(risky_b, base_weights, target_vol=0.08, vol_window=20)

    pd.testing.assert_frame_equal(
        sig_a["target_weights"].iloc[:51],
        sig_b["target_weights"].iloc[:51],
        check_exact=True,
    )
    pd.testing.assert_series_equal(
        sig_a["basket_vol"].iloc[:51],
        sig_b["basket_vol"].iloc[:51],
        check_exact=True,
    )


def test_stage2_rejects_flatline_zero_vol_and_bad_weights() -> None:
    dates = make_business_dates("2020-01-02", 10)
    flat = make_synthetic_ohlcv(dates, [100.0] * 10)
    risky = {"SPY": flat, "IEF": flat.copy(), "GLD": flat.copy()}
    with pytest.raises(ValueError, match="ZERO_STD_EPS|vol"):
        compute_stage2_weights(
            risky_frames=risky,
            base_weights={"SPY": 0.50, "IEF": 0.30, "GLD": 0.20},
            target_vol=0.08,
            vol_window=4,
            first_signal_date=dates[5],
        )

    # Bad base_weights sum != 1.0
    with pytest.raises(ValueError, match="sum"):
        compute_stage2_weights(
            risky_frames=risky,
            base_weights={"SPY": 0.50, "IEF": 0.30, "GLD": 0.10},
            target_vol=0.08,
            vol_window=4,
        )
