"""Statistical Mean-Reversion strategy engine with deterministic priority hierarchy."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

import pandas as pd

from config.settings import IndicatorConfig, RiskConfig


class SignalType(str, Enum):
    """Signal classification."""

    ENTRY_LONG = "ENTRY_LONG"
    EXIT_STOP_LOSS = "EXIT_STOP_LOSS"
    EXIT_TIME_STOP = "EXIT_TIME_STOP"
    EXIT_PROFIT = "EXIT_PROFIT"
    HOLD = "HOLD"
    NO_SIGNAL = "NO_SIGNAL"


@dataclass(frozen=True)
class Signal:
    """Strategy evaluation signal result."""

    signal_type: SignalType
    symbol: str
    price: float
    active_stop_price: float
    reason: str
    rsi: float
    z_score: float
    ibs: float
    atr: float
    bars_held: int


def calculate_active_stop_price(
    entry_price: float,
    entry_atr: float,
    atr_multiplier: float = 4.0,
    max_loss_pct: float = 0.02,
) -> float:
    """Calculate the active stop price based on volatility and catastrophe ceiling.

    Dynamic Volatility Stop: entry_price - (atr_multiplier * entry_atr)
    Hard Catastrophe Floor: entry_price * (1.0 - max_loss_pct)
    Active Stop Price: max(dynamic_volatility_stop, hard_catastrophe_floor)

    The max() ensures that the stop is never wider than max_loss_pct (2.0%) below entry.

    Args:
        entry_price: Fill price at entry.
        entry_atr: 14-period ATR at time of entry.
        atr_multiplier: Multiplier for ATR stop (default 4.0).
        max_loss_pct: Hard catastrophe drop floor (default 0.02 = 2.0%).

    Returns:
        float: Active stop price.
    """
    dynamic_volatility_stop = entry_price - (atr_multiplier * entry_atr)
    hard_catastrophe_floor = entry_price * (1.0 - max_loss_pct)
    return round(max(dynamic_volatility_stop, hard_catastrophe_floor), 2)


class StrategyEngine:
    """Evaluates multi-factor mean-reversion signals with strict deterministic priority."""

    def __init__(
        self,
        indicator_config: Optional[IndicatorConfig] = None,
        risk_config: Optional[RiskConfig] = None,
    ):
        self.indicator_config = indicator_config or IndicatorConfig()
        self.risk_config = risk_config or RiskConfig()

    def evaluate(
        self,
        bar: pd.Series,
        in_position: bool,
        entry_price: float = 0.0,
        entry_atr: float = 0.0,
        bars_held: int = 0,
        symbol: str = "SPY",
    ) -> Signal:
        """Evaluate market data against deterministic signal hierarchy.

        Strict Priority Order:
        1. When Long: Statistical Invalidation / Stop-Loss Exit (Current Price <= Active Stop)
        2. When Long: Time-Based Decay Stop (bars_held >= 35)
        3. When Long: Mean-Reversion Profit Exit (current_price >= entry_price + 1.5 * entry_atr_14 AND (rsi >= 55.0 OR z_score >= 0.5))
        4. When Flat: Long Entry Signal (rsi < 38.0 AND z_score < -1.15 AND ibs <= 0.30 AND close >= 0.98 * sma_200 AND regime_ok)

        Args:
            bar: Latest row from DataFrame containing indicators (rsi_14, atr_14, z_score_20, ibs, regime_ok, close).
            in_position: Whether a long position is currently active.
            entry_price: Entry price if in_position is True.
            entry_atr: Entry ATR if in_position is True.
            bars_held: Number of 1-hour bars elapsed since position was opened.
            symbol: Ticker symbol (default: 'SPY').

        Returns:
            Signal: Output action signal.
        """
        current_price = float(bar["close"])
        rsi = float(bar.get("rsi_14", 50.0))
        atr = float(bar.get("atr_14", 0.0))
        z_score = float(bar.get("z_score_20", 0.0))
        ibs = float(bar.get("ibs", 0.5))
        regime_ok = bool(bar.get("regime_ok", False))

        if in_position:
            active_stop = calculate_active_stop_price(
                entry_price=entry_price,
                entry_atr=entry_atr,
                atr_multiplier=self.risk_config.atr_stop_multiplier,
                max_loss_pct=self.risk_config.hard_catastrophe_floor_pct,
            )

            # PRIORITY 1 — STATISTICAL INVALIDATION / STOP-LOSS EXIT
            if current_price <= active_stop:
                return Signal(
                    signal_type=SignalType.EXIT_STOP_LOSS,
                    symbol=symbol,
                    price=current_price,
                    active_stop_price=active_stop,
                    reason=f"STOP_LOSS_HIT: price ${current_price:.2f} <= stop ${active_stop:.2f}",
                    rsi=rsi,
                    z_score=z_score,
                    ibs=ibs,
                    atr=atr,
                    bars_held=bars_held,
                )

            # PRIORITY 2 — TIME-BASED DECAY STOP
            if bars_held >= self.risk_config.time_stop_bars:
                return Signal(
                    signal_type=SignalType.EXIT_TIME_STOP,
                    symbol=symbol,
                    price=current_price,
                    active_stop_price=active_stop,
                    reason=f"TIME_STOP_5_DAYS: held {bars_held} bars >= {self.risk_config.time_stop_bars}",
                    rsi=rsi,
                    z_score=z_score,
                    ibs=ibs,
                    atr=atr,
                    bars_held=bars_held,
                )

            # PRIORITY 3 — MEAN-REVERSION PROFIT EXIT
            # Requires BOTH:
            # 1. current_price >= entry_price + 1.5 * entry_atr_14
            # 2. rsi_14 >= 55.0 OR z_score_20 >= 0.5
            min_profit_price = entry_price + (self.indicator_config.profit_atr_target_multiplier * entry_atr)
            price_target_met = current_price >= min_profit_price
            momentum_target_met = (
                rsi >= self.indicator_config.rsi_profit_exit_threshold
                or z_score >= self.indicator_config.zscore_profit_exit_threshold
            )

            if price_target_met and momentum_target_met:
                exit_trigger = [f"price ${current_price:.2f} >= target ${min_profit_price:.2f}"]
                if rsi >= self.indicator_config.rsi_profit_exit_threshold:
                    exit_trigger.append(f"rsi {rsi:.2f} >= {self.indicator_config.rsi_profit_exit_threshold}")
                if z_score >= self.indicator_config.zscore_profit_exit_threshold:
                    exit_trigger.append(f"z_score {z_score:.2f} >= {self.indicator_config.zscore_profit_exit_threshold}")

                return Signal(
                    signal_type=SignalType.EXIT_PROFIT,
                    symbol=symbol,
                    price=current_price,
                    active_stop_price=active_stop,
                    reason=f"PROFIT_TARGET_MEAN_REVERSION: {', '.join(exit_trigger)}",
                    rsi=rsi,
                    z_score=z_score,
                    ibs=ibs,
                    atr=atr,
                    bars_held=bars_held,
                )

            # Default when in position: maintain holding
            return Signal(
                signal_type=SignalType.HOLD,
                symbol=symbol,
                price=current_price,
                active_stop_price=active_stop,
                reason=f"HOLDING: bars_held={bars_held}, price=${current_price:.2f}, stop=${active_stop:.2f}",
                rsi=rsi,
                z_score=z_score,
                ibs=ibs,
                atr=atr,
                bars_held=bars_held,
            )

        # PRIORITY 4 — LONG ENTRY SIGNAL (Checked Only When Flat)
        # Entry criteria:
        # 1. rsi_14 < 38.0
        # 2. z_score_20 < -1.15
        # 3. ibs <= 0.30
        # 4. Macro regime ok (close >= 0.98 * sma_200 AND atr_14 / close <= 0.015)
        is_oversold_rsi = rsi < self.indicator_config.rsi_oversold_threshold
        is_anomaly_zscore = z_score < self.indicator_config.zscore_oversold_threshold
        is_weak_ibs = ibs <= self.indicator_config.ibs_oversold_threshold

        if is_oversold_rsi and is_anomaly_zscore and is_weak_ibs and regime_ok:
            tentative_stop = calculate_active_stop_price(
                entry_price=current_price,
                entry_atr=atr,
                atr_multiplier=self.risk_config.atr_stop_multiplier,
                max_loss_pct=self.risk_config.hard_catastrophe_floor_pct,
            )
            return Signal(
                signal_type=SignalType.ENTRY_LONG,
                symbol=symbol,
                price=current_price,
                active_stop_price=tentative_stop,
                reason=(
                    f"LONG_ENTRY_TRIGGERED: rsi={rsi:.2f}<{self.indicator_config.rsi_oversold_threshold}, "
                    f"z_score={z_score:.2f}<{self.indicator_config.zscore_oversold_threshold}, "
                    f"ibs={ibs:.2f}<={self.indicator_config.ibs_oversold_threshold}, regime_ok=True"
                ),
                rsi=rsi,
                z_score=z_score,
                ibs=ibs,
                atr=atr,
                bars_held=0,
            )

        return Signal(
            signal_type=SignalType.NO_SIGNAL,
            symbol=symbol,
            price=current_price,
            active_stop_price=0.0,
            reason="NO_ACTION: Entry conditions not met",
            rsi=rsi,
            z_score=z_score,
            ibs=ibs,
            atr=atr,
            bars_held=0,
        )
