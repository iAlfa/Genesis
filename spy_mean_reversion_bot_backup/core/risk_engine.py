"""Risk engine implementing volatility position sizing, daily circuit breaker, and total drawdown kill switch."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Optional, Tuple

from config.settings import RiskConfig

logger = logging.getLogger("spy_bot.risk_engine")


@dataclass(frozen=True)
class RiskCheckResult:
    """Result of full pre-trade risk evaluation."""

    approved: bool
    reason: str
    shares: float = 0.0
    notional_usd: float = 0.0
    risk_dollars: float = 0.0
    risk_per_share: float = 0.0
    daily_breaker_triggered: bool = False
    drawdown_kill_triggered: bool = False


class RiskEngine:
    """Evaluates position limits, cash constraints, daily loss caps, and drawdown thresholds."""

    def __init__(self, config: Optional[RiskConfig] = None):
        self.config = config or RiskConfig()

    def check_circuit_breakers(
        self,
        current_equity: float,
        last_equity: float,
        peak_equity: float,
    ) -> Tuple[bool, str, str]:
        """Check intraday circuit breaker and high-water mark drawdown kill switch.

        Args:
            current_equity: Real-time total account equity.
            last_equity: Account equity at previous trading day close.
            peak_equity: High-water mark equity persisted in state.

        Returns:
            Tuple[bool, str, str]: (is_tripped, trigger_type, details)
        """
        # 1. Total Drawdown Kill Switch (Priority 1: Permanent Capital Protection)
        if peak_equity > 0.0:
            total_drawdown_pct = (peak_equity - current_equity) / peak_equity
            if total_drawdown_pct >= self.config.max_drawdown_limit_pct:
                msg = (
                    f"Max 10% drawdown breached: Current equity ${current_equity:,.2f} is down "
                    f"{total_drawdown_pct * 100:.2f}% from peak ${peak_equity:,.2f} "
                    f"(limit: {self.config.max_drawdown_limit_pct * 100:.1f}%)"
                )
                logger.critical(msg)
                return True, "DRAWDOWN_KILL_SWITCH", msg

        # 2. Daily Loss Circuit Breaker (Priority 2: Intraday Loss Protection)
        if last_equity > 0.0:
            daily_loss_pct = (last_equity - current_equity) / last_equity
            if daily_loss_pct >= self.config.daily_loss_limit_pct:
                msg = (
                    f"Daily 3% loss limit breached: Current equity ${current_equity:,.2f} is down "
                    f"{daily_loss_pct * 100:.2f}% from yesterday close ${last_equity:,.2f} "
                    f"(limit: {self.config.daily_loss_limit_pct * 100:.1f}%)"
                )
                logger.warning(msg)
                return True, "DAILY_CIRCUIT_BREAKER", msg

        return False, "", "Circuit breakers normal."

    def calculate_position_size(
        self,
        account_equity: float,
        available_cash: float,
        entry_price: float,
        active_stop_price: float,
    ) -> Tuple[float, float, float, float]:
        """Calculate volatility-adjusted position size rounded down to 4 decimal places.

        Formula:
            max_risk_dollars = account_equity * max_risk_per_trade_pct (1.0%)
            risk_per_share = entry_price - active_stop_price
            raw_shares = max_risk_dollars / risk_per_share
            max_cash_shares = (available_cash * max_cash_allocation_pct) / entry_price
            final_shares = floor(min(raw_shares, max_cash_shares) * 10000) / 10000.0

        Args:
            account_equity: Current total account equity.
            available_cash: min(cash, non_marginable_buying_power) strictly cash-only.
            entry_price: Estimated entry price.
            active_stop_price: Pre-calculated stop price.

        Returns:
            Tuple[float, float, float, float]: (shares, notional_usd, risk_dollars, risk_per_share)
        """
        if entry_price <= 0.0:
            return 0.0, 0.0, 0.0, 0.0

        risk_per_share = entry_price - active_stop_price
        if risk_per_share <= 0.0:
            logger.warning(
                "Invalid risk per share (entry: $%.2f, stop: $%.2f). Defaulting to 2%% floor.",
                entry_price,
                active_stop_price,
            )
            risk_per_share = entry_price * self.config.hard_catastrophe_floor_pct

        max_risk_dollars = account_equity * self.config.max_risk_per_trade_pct
        raw_shares = max_risk_dollars / risk_per_share

        # Cash allocation limit (95% max to preserve 5% buffer, cash-only spot)
        max_allowable_cash = available_cash * self.config.max_cash_allocation_pct
        max_cash_shares = max_allowable_cash / entry_price

        target_shares = min(raw_shares, max_cash_shares)

        # Floor to 4 decimal places for Alpaca fractional order compliance
        shares = math.floor(target_shares * 10000.0) / 10000.0

        if shares <= 0.0:
            return 0.0, 0.0, 0.0, risk_per_share

        notional_usd = round(shares * entry_price, 2)
        actual_risk_dollars = round(shares * risk_per_share, 2)

        return shares, notional_usd, actual_risk_dollars, risk_per_share

    def evaluate_pre_trade_risk(
        self,
        account_equity: float,
        cash: float,
        non_marginable_bp: float,
        last_equity: float,
        peak_equity: float,
        entry_price: float,
        active_stop_price: float,
        is_daily_locked: bool = False,
    ) -> RiskCheckResult:
        """Complete pre-trade risk evaluation pipeline.

        Args:
            account_equity: Current total account equity.
            cash: Unencumbered cash balance.
            non_marginable_bp: Non-marginable buying power from Alpaca.
            last_equity: Previous day closing equity.
            peak_equity: High-water mark equity.
            entry_price: Proposed entry price.
            active_stop_price: Proposed active stop price.
            is_daily_locked: Whether daily circuit breaker has already locked trading.

        Returns:
            RiskCheckResult: Comprehensive assessment decision.
        """
        # Check lock flag first
        if is_daily_locked:
            return RiskCheckResult(
                approved=False,
                reason="Trading locked for remainder of the session due to daily circuit breaker.",
                daily_breaker_triggered=True,
            )

        # Check circuit breakers
        tripped, trigger_type, details = self.check_circuit_breakers(
            current_equity=account_equity,
            last_equity=last_equity,
            peak_equity=peak_equity,
        )

        if tripped:
            return RiskCheckResult(
                approved=False,
                reason=details,
                daily_breaker_triggered=(trigger_type == "DAILY_CIRCUIT_BREAKER"),
                drawdown_kill_triggered=(trigger_type == "DRAWDOWN_KILL_SWITCH"),
            )

        # Strictly cash-only: min(cash, non_marginable_buying_power)
        available_cash = min(float(cash), float(non_marginable_bp))
        if available_cash <= 0.0:
            return RiskCheckResult(
                approved=False,
                reason=f"Insufficient available cash (${available_cash:,.2f}) for cash-only trading.",
            )

        shares, notional, risk_dollars, risk_per_share = self.calculate_position_size(
            account_equity=account_equity,
            available_cash=available_cash,
            entry_price=entry_price,
            active_stop_price=active_stop_price,
        )

        if shares <= 0.0:
            return RiskCheckResult(
                approved=False,
                reason=(
                    f"Calculated zero position size (available cash: ${available_cash:,.2f}, "
                    f"equity: ${account_equity:,.2f}, price: ${entry_price:,.2f})."
                ),
            )

        return RiskCheckResult(
            approved=True,
            reason="Pre-trade risk checks passed.",
            shares=shares,
            notional_usd=notional,
            risk_dollars=risk_dollars,
            risk_per_share=risk_per_share,
        )
