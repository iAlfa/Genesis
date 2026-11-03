"""Unit tests for the RiskEngine, circuit breakers, kill switch, and position sizing."""

from __future__ import annotations

import math
import pandas as pd
import pytest

from config.settings import IndicatorConfig, RiskConfig
from core.risk_engine import RiskEngine
from core.strategy import SignalType, StrategyEngine, calculate_active_stop_price


class TestRiskEngineCircuitBreakers:
    """Test suite for Intraday Daily Loss Circuit Breaker and Drawdown Kill Switch."""

    def setup_method(self):
        self.config = RiskConfig(
            daily_loss_limit_pct=0.03,  # 3.0%
            max_drawdown_limit_pct=0.10,  # 10.0%
            max_risk_per_trade_pct=0.01,
            max_cash_allocation_pct=0.95,
        )
        self.engine = RiskEngine(self.config)

    def test_daily_circuit_breaker_triggers_at_3_percent_drop(self):
        """Verify that a >= 3.0% intraday drop from last_equity trips DAILY_CIRCUIT_BREAKER."""
        last_equity = 100_000.0
        # Exactly 3.0% drop -> equity drops to 97,000.0
        current_equity_3_pct_drop = 97_000.0
        peak_equity = 100_000.0

        tripped, trigger_type, details = self.engine.check_circuit_breakers(
            current_equity=current_equity_3_pct_drop,
            last_equity=last_equity,
            peak_equity=peak_equity,
        )
        assert tripped is True
        assert trigger_type == "DAILY_CIRCUIT_BREAKER"
        assert "Daily 3% loss limit breached" in details

    def test_daily_circuit_breaker_does_not_trip_under_3_percent(self):
        """Verify that a 2.9% intraday drop does NOT trip the daily breaker."""
        last_equity = 100_000.0
        current_equity = 97_100.0  # 2.9% drop
        peak_equity = 100_000.0

        tripped, trigger_type, details = self.engine.check_circuit_breakers(
            current_equity=current_equity,
            last_equity=last_equity,
            peak_equity=peak_equity,
        )
        assert tripped is False
        assert trigger_type == ""

    def test_total_drawdown_kill_switch_triggers_at_10_percent_drop(self):
        """Verify that a >= 10.0% drop from peak_equity trips DRAWDOWN_KILL_SWITCH."""
        peak_equity = 100_000.0
        last_equity = 92_000.0  # intraday drop from yesterday is small
        current_equity = 89_999.0  # >10% drop from peak

        tripped, trigger_type, details = self.engine.check_circuit_breakers(
            current_equity=current_equity,
            last_equity=last_equity,
            peak_equity=peak_equity,
        )
        assert tripped is True
        assert trigger_type == "DRAWDOWN_KILL_SWITCH"
        assert "Max 10% drawdown breached" in details

    def test_drawdown_kill_switch_has_precedence_over_daily_breaker(self):
        """When both limits are exceeded simultaneously, the 10% Kill Switch takes precedence."""
        peak_equity = 100_000.0
        last_equity = 100_000.0
        current_equity = 89_000.0  # 11% drop from both peak and last

        tripped, trigger_type, details = self.engine.check_circuit_breakers(
            current_equity=current_equity,
            last_equity=last_equity,
            peak_equity=peak_equity,
        )
        assert tripped is True
        assert trigger_type == "DRAWDOWN_KILL_SWITCH"


class TestPositionSizing:
    """Test suite for position sizing and cash allocation constraints."""

    def setup_method(self):
        self.config = RiskConfig(
            max_risk_per_trade_pct=0.01,  # 1% equity risk
            max_cash_allocation_pct=0.95,  # 95% cash cap
            hard_catastrophe_floor_pct=0.02,
        )
        self.engine = RiskEngine(self.config)

    def test_risk_does_not_exceed_1_percent_of_equity(self):
        """Verify dollar risk <= 1.0% of total account equity."""
        equity = 100_000.0
        cash = 100_000.0
        entry_price = 500.0
        stop_price = 490.0  # $10 risk per share

        shares, notional, risk_dollars, risk_per_share = self.engine.calculate_position_size(
            account_equity=equity,
            available_cash=cash,
            entry_price=entry_price,
            active_stop_price=stop_price,
        )

        max_risk_allowed = equity * 0.01  # $1,000
        assert risk_dollars <= max_risk_allowed
        assert pytest.approx(shares, abs=1e-4) == 100.0  # 1,000 / 10 = 100 shares
        assert pytest.approx(notional, abs=1e-2) == 50_000.0

    def test_cash_cap_at_95_percent_limits_shares_when_cash_is_tight(self):
        """Verify position size is capped at 95% available cash even if 1% risk allows more."""
        equity = 100_000.0
        cash = 10_000.0  # tight cash
        entry_price = 500.0
        stop_price = 499.0  # tiny risk per share ($1.00), raw_shares would be 1000 shares ($500,000)

        shares, notional, risk_dollars, risk_per_share = self.engine.calculate_position_size(
            account_equity=equity,
            available_cash=cash,
            entry_price=entry_price,
            active_stop_price=stop_price,
        )

        max_cash_allowed = cash * 0.95  # $9,500
        assert notional <= max_cash_allowed
        expected_max_shares = math.floor((9_500.0 / 500.0) * 10000) / 10000.0
        assert pytest.approx(shares, abs=1e-4) == expected_max_shares

    def test_four_decimal_places_rounding_down(self):
        """Verify fractional shares are strictly rounded down to 4 decimal places."""
        equity = 10_000.0
        cash = 10_000.0
        entry_price = 512.37
        stop_price = 507.25  # risk per share = 5.12

        shares, notional, risk_dollars, risk_per_share = self.engine.calculate_position_size(
            account_equity=equity,
            available_cash=cash,
            entry_price=entry_price,
            active_stop_price=stop_price,
        )

        # Check that there are at most 4 decimal places
        shares_str = f"{shares:.8f}".rstrip("0")
        decimals = len(shares_str.split(".")[1]) if "." in shares_str else 0
        assert decimals <= 4


class TestTimeStopAndExitHierarchy:
    """Test suite for StrategyEngine time stop and exit priority."""

    def setup_method(self):
        self.strategy = StrategyEngine(
            indicator_config=IndicatorConfig(),
            risk_config=RiskConfig(time_stop_bars=35),
        )

    def test_holding_for_35_bars_triggers_time_stop(self):
        """Verify that bars_held >= 35 triggers EXIT_TIME_STOP when not stopped out or in profit."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 42.0,  # below 50 (no profit)
            "z_score_20": -0.5,  # below 0 (no profit)
            "ibs": 0.40,
            "regime_ok": True,
            "atr_14": 3.0,
        })

        entry_price = 502.0
        entry_atr = 3.0

        signal = self.strategy.evaluate(
            bar=bar,
            in_position=True,
            entry_price=entry_price,
            entry_atr=entry_atr,
            bars_held=35,
            symbol="SPY",
        )

        assert signal.signal_type == SignalType.EXIT_TIME_STOP
        assert "TIME_STOP_5_DAYS" in signal.reason

    def test_stop_loss_has_higher_priority_than_time_stop(self):
        """If price breaches active stop on bar 35, STOP_LOSS_HIT takes precedence."""
        # Entry 500, ATR 3 -> Dynamic stop = 500 - 12 = 488. Catastrophe floor = 500 * 0.98 = 490. Active stop = 490.
        bar = pd.Series({
            "close": 489.0,  # below 490 active stop
            "rsi_14": 25.0,
            "z_score_20": -2.0,
            "ibs": 0.10,
            "regime_ok": True,
            "atr_14": 3.0,
        })

        signal = self.strategy.evaluate(
            bar=bar,
            in_position=True,
            entry_price=500.0,
            entry_atr=3.0,
            bars_held=35,
            symbol="SPY",
        )

        assert signal.signal_type == SignalType.EXIT_STOP_LOSS
        assert "STOP_LOSS_HIT" in signal.reason

    def test_active_stop_price_calculation_dynamic_and_catastrophe_floor(self):
        """Verify dynamic 4x ATR stop and 2% catastrophe floor."""
        # Case 1: ATR is low (1.5). Dynamic stop = 500 - 4*1.5 = 494.0 > 490.0 floor -> 494.0
        stop1 = calculate_active_stop_price(entry_price=500.0, entry_atr=1.5, atr_multiplier=4.0, max_loss_pct=0.02)
        assert pytest.approx(stop1, abs=1e-2) == 494.0

        # Case 2: ATR is high (3.0). Dynamic stop = 500 - 4*3.0 = 488.0 < 490.0 floor -> 490.0
        stop2 = calculate_active_stop_price(entry_price=500.0, entry_atr=3.0, atr_multiplier=4.0, max_loss_pct=0.02)
        assert pytest.approx(stop2, abs=1e-2) == 490.0

    def test_profit_exit_requires_both_price_target_and_momentum(self):
        """Verify profit target requires BOTH (price >= entry + 1.5*ATR) AND (RSI >= 55.0 OR Z-Score >= 0.5)."""
        entry_price = 500.0
        entry_atr = 3.0
        # Target price: 500 + 1.5 * 3 = 504.50

        # Case 1: Price target met (505.0 >= 504.50) AND RSI met (55.0 >= 55.0) -> PROFIT EXIT
        bar1 = pd.Series({
            "close": 505.0,
            "rsi_14": 55.0,
            "z_score_20": -0.2,
            "ibs": 0.50,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        sig1 = self.strategy.evaluate(bar=bar1, in_position=True, entry_price=entry_price, entry_atr=entry_atr, symbol="SPY")
        assert sig1.signal_type == SignalType.EXIT_PROFIT
        assert "PROFIT_TARGET_MEAN_REVERSION" in sig1.reason

        # Case 2: Price target met (505.0 >= 504.50) AND Z-Score met (0.5 >= 0.5) -> PROFIT EXIT
        bar2 = pd.Series({
            "close": 505.0,
            "rsi_14": 50.0,
            "z_score_20": 0.5,
            "ibs": 0.50,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        sig2 = self.strategy.evaluate(bar=bar2, in_position=True, entry_price=entry_price, entry_atr=entry_atr, symbol="SPY")
        assert sig2.signal_type == SignalType.EXIT_PROFIT
        assert "PROFIT_TARGET_MEAN_REVERSION" in sig2.reason

        # Case 3: Momentum met (RSI=65, Z=1.0) but price target NOT met (504.0 < 504.50) -> HOLD
        bar3 = pd.Series({
            "close": 504.0,
            "rsi_14": 65.0,
            "z_score_20": 1.0,
            "ibs": 0.50,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        sig3 = self.strategy.evaluate(bar=bar3, in_position=True, entry_price=entry_price, entry_atr=entry_atr, bars_held=5, symbol="SPY")
        assert sig3.signal_type == SignalType.HOLD

        # Case 4: Price target met (510.0 >= 504.50) but neither RSI nor Z-Score met (RSI=54.9, Z=0.49) -> HOLD
        bar4 = pd.Series({
            "close": 510.0,
            "rsi_14": 54.9,
            "z_score_20": 0.49,
            "ibs": 0.50,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        sig4 = self.strategy.evaluate(bar=bar4, in_position=True, entry_price=entry_price, entry_atr=entry_atr, bars_held=5, symbol="SPY")
        assert sig4.signal_type == SignalType.HOLD


class TestLongEntrySignalThresholds:
    """Test suite for updated long entry thresholds (RSI < 38.0, Z-score < -1.15, IBS <= 0.30)."""

    def setup_method(self):
        self.strategy = StrategyEngine(
            indicator_config=IndicatorConfig(),
            risk_config=RiskConfig(),
        )

    def test_entry_triggers_when_thresholds_met(self):
        """Verify ENTRY_LONG triggers when RSI < 38.0, Z-Score < -1.15, IBS <= 0.30, regime_ok=True."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 37.9,
            "z_score_20": -1.16,
            "ibs": 0.30,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        signal = self.strategy.evaluate(bar=bar, in_position=False, symbol="SPY")
        assert signal.signal_type == SignalType.ENTRY_LONG
        assert "LONG_ENTRY_TRIGGERED" in signal.reason

    def test_entry_rejected_when_rsi_too_high(self):
        """Verify entry rejected when RSI >= 38.0."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 38.0,
            "z_score_20": -1.20,
            "ibs": 0.25,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        signal = self.strategy.evaluate(bar=bar, in_position=False, symbol="SPY")
        assert signal.signal_type == SignalType.NO_SIGNAL

    def test_entry_rejected_when_zscore_too_high(self):
        """Verify entry rejected when Z-Score >= -1.15."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 35.0,
            "z_score_20": -1.15,
            "ibs": 0.25,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        signal = self.strategy.evaluate(bar=bar, in_position=False, symbol="SPY")
        assert signal.signal_type == SignalType.NO_SIGNAL

    def test_entry_rejected_when_ibs_too_high(self):
        """Verify entry rejected when IBS > 0.30."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 35.0,
            "z_score_20": -1.20,
            "ibs": 0.31,
            "regime_ok": True,
            "atr_14": 3.0,
        })
        signal = self.strategy.evaluate(bar=bar, in_position=False, symbol="SPY")
        assert signal.signal_type == SignalType.NO_SIGNAL

    def test_entry_rejected_when_regime_filter_fails(self):
        """Verify entry rejected when regime_ok is False even if indicators are oversold."""
        bar = pd.Series({
            "close": 500.0,
            "rsi_14": 25.0,
            "z_score_20": -2.00,
            "ibs": 0.15,
            "regime_ok": False,
            "atr_14": 3.0,
        })
        signal = self.strategy.evaluate(bar=bar, in_position=False, symbol="SPY")
        assert signal.signal_type == SignalType.NO_SIGNAL

