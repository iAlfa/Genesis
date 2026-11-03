"""Deterministic mathematical verification unit tests for technical indicators."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.indicators import (
    compute_all_indicators,
    compute_ibs,
    compute_macro_regime,
    compute_wilders_atr,
    compute_wilders_rsi,
    compute_z_score,
)


class TestWildersRSI:
    """Test suite for exact Wilder's smoothed Relative Strength Index."""

    def test_constant_prices_returns_flat_or_nan(self):
        """Constant prices have 0 gain and 0 loss, producing RSI=50 after warmup."""
        close = pd.Series([100.0] * 30)
        rsi = compute_wilders_rsi(close, period=14)
        assert np.isnan(rsi.iloc[:14]).all()
        # With zero gains and zero losses, RSI evaluates to 50.0
        assert pytest.approx(rsi.iloc[14], abs=1e-5) == 50.0
        assert pytest.approx(rsi.iloc[-1], abs=1e-5) == 50.0

    def test_strictly_increasing_prices_returns_100(self):
        """Monotonically increasing prices produce RSI = 100."""
        close = pd.Series(range(100, 140), dtype=float)
        rsi = compute_wilders_rsi(close, period=14)
        assert pytest.approx(rsi.iloc[-1], abs=1e-4) == 100.0

    def test_strictly_decreasing_prices_returns_0(self):
        """Monotonically decreasing prices produce RSI = 0."""
        close = pd.Series(range(140, 100, -1), dtype=float)
        rsi = compute_wilders_rsi(close, period=14)
        assert pytest.approx(rsi.iloc[-1], abs=1e-4) == 0.0

    def test_wilders_rsi_known_sequence(self):
        """Verify RSI against standard known Wilder calculation values."""
        # 15 closing prices: index 0 to 14
        prices = [
            44.34, 44.09, 44.15, 43.61, 44.33,
            44.83, 45.10, 45.42, 45.84, 46.08,
            45.89, 46.03, 45.61, 46.28, 46.28,
        ]
        close = pd.Series(prices)
        rsi = compute_wilders_rsi(close, period=14)

        # First RSI value is at index 14
        assert not np.isnan(rsi.iloc[14])
        # Calculate manual gains and losses
        diffs = np.diff(prices)
        gains = [max(d, 0.0) for d in diffs]
        losses = [max(-d, 0.0) for d in diffs]

        avg_gain = np.mean(gains[:14])
        avg_loss = np.mean(losses[:14])
        rs = avg_gain / avg_loss
        expected_rsi = 100.0 - (100.0 / (1.0 + rs))

        assert pytest.approx(rsi.iloc[14], abs=1e-4) == expected_rsi


class TestWildersATR:
    """Test suite for Average True Range."""

    def test_atr_single_bar_true_range(self):
        """First bar true range is H - L."""
        high = pd.Series([105.0] * 20)
        low = pd.Series([95.0] * 20)
        close = pd.Series([100.0] * 20)

        atr = compute_wilders_atr(high, low, close, period=14)
        # All TRs are exactly 10.0, so ATR must be exactly 10.0
        assert pytest.approx(atr.iloc[-1], abs=1e-5) == 10.0

    def test_atr_gap_handling(self):
        """Gap bar where gap exceeds high-low range."""
        high = pd.Series([100.0] * 14 + [120.0])
        low = pd.Series([98.0] * 14 + [118.0])
        close = pd.Series([99.0] * 14 + [119.0])

        # Previous close is 99, new high is 120, low is 118
        # TR for the gap bar: max(120-118, |120-99|, |118-99|) = max(2, 21, 19) = 21
        atr = compute_wilders_atr(high, low, close, period=14)
        prev_atr = 2.0  # prior bars had TR = 2
        expected_atr = (prev_atr * 13 + 21.0) / 14
        assert pytest.approx(atr.iloc[-1], abs=1e-4) == expected_atr


class TestRollingZScore:
    """Test suite for rolling price Z-score."""

    def test_flat_prices_zscore_zero(self):
        """Flat prices standard deviation is 0, so Z-Score must return 0.0 (no division by zero)."""
        close = pd.Series([100.0] * 30)
        z = compute_z_score(close, period=20)
        assert pytest.approx(z.iloc[-1], abs=1e-5) == 0.0

    def test_known_z_score(self):
        """Test Z-score calculation with known mean and std."""
        # 19 values of 100, then one value of 120
        vals = [100.0] * 19 + [120.0]
        close = pd.Series(vals)
        z = compute_z_score(close, period=20)

        mean_val = np.mean(vals)
        std_val = np.std(vals, ddof=0)
        expected_z = (120.0 - mean_val) / std_val

        assert pytest.approx(z.iloc[-1], abs=1e-4) == expected_z


class TestInternalBarStrength:
    """Test suite for Internal Bar Strength."""

    def test_close_at_high_ibs_is_one(self):
        high = pd.Series([110.0])
        low = pd.Series([100.0])
        close = pd.Series([110.0])
        ibs = compute_ibs(high, low, close)
        assert pytest.approx(ibs.iloc[0], abs=1e-5) == 1.0

    def test_close_at_low_ibs_is_zero(self):
        high = pd.Series([110.0])
        low = pd.Series([100.0])
        close = pd.Series([100.0])
        ibs = compute_ibs(high, low, close)
        assert pytest.approx(ibs.iloc[0], abs=1e-5) == 0.0

    def test_close_at_midpoint_ibs_is_half(self):
        high = pd.Series([110.0])
        low = pd.Series([100.0])
        close = pd.Series([105.0])
        ibs = compute_ibs(high, low, close)
        assert pytest.approx(ibs.iloc[0], abs=1e-5) == 0.5

    def test_zero_range_bar_division_by_zero_guard(self):
        """When high == low, IBS must safely default to 0.5 without exception."""
        high = pd.Series([100.0])
        low = pd.Series([100.0])
        close = pd.Series([100.0])
        ibs = compute_ibs(high, low, close)
        assert pytest.approx(ibs.iloc[0], abs=1e-5) == 0.5


class TestMacroRegimeFilter:
    """Test suite for 200-SMA and Volatility ratio filter (close >= 0.98 * sma_200 and atr / close <= 0.015)."""

    def test_uptrend_low_volatility_passes(self):
        prices = [500.0] * 210
        close = pd.Series(prices)
        atr = pd.Series([5.0] * len(prices))  # atr / close = 5 / 500 = 0.010 <= 0.015
        sma, regime_ok = compute_macro_regime(close, atr, sma_period=200, sma_factor=0.98, max_atr_ratio=0.015)
        assert bool(regime_ok.iloc[-1]) is True

    def test_pullback_above_98_percent_sma_passes(self):
        # SMA is 500, price pulls back to 492 (492 >= 0.98 * 500 = 490)
        prices = [500.0] * 200 + [492.0] * 10
        close = pd.Series(prices)
        atr = pd.Series([5.0] * len(prices))
        sma, regime_ok = compute_macro_regime(close, atr, sma_period=200, sma_factor=0.98, max_atr_ratio=0.015)
        assert bool(regime_ok.iloc[-1]) is True

    def test_drop_below_98_percent_sma_fails(self):
        # SMA is ~500, price drops to 485 (485 < 0.98 * 500 = 490)
        prices = [500.0] * 200 + [485.0] * 10
        close = pd.Series(prices)
        atr = pd.Series([5.0] * len(prices))
        sma, regime_ok = compute_macro_regime(close, atr, sma_period=200, sma_factor=0.98, max_atr_ratio=0.015)
        assert bool(regime_ok.iloc[-1]) is False

    def test_excessive_volatility_fails(self):
        prices = [500.0] * 210
        close = pd.Series(prices)
        atr = pd.Series([10.0] * len(prices))  # atr / close = 10 / 500 = 0.020 > 0.015
        sma, regime_ok = compute_macro_regime(close, atr, sma_period=200, sma_factor=0.98, max_atr_ratio=0.015)
        assert bool(regime_ok.iloc[-1]) is False
