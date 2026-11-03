"""Fault-tolerant execution engine with marketable limit collars and idempotent routing."""

from __future__ import annotations

import datetime
import logging
import time
from typing import Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import GetOrdersRequest, LimitOrderRequest, MarketOrderRequest

from config.settings import AppSettings
from core.data_feed import DataFeedManager
from core.state_manager import BotState, StateManager
from utils.notifier import WebhookNotifier
from utils.retry import retry_with_backoff

logger = logging.getLogger("spy_bot.execution")
NY_TZ = ZoneInfo("America/New_York")


class ExecutionEngine:
    """Manages order construction, limit collars, execution lifecycle, and position reconciliation."""

    def __init__(
        self,
        trading_client: TradingClient,
        data_feed: DataFeedManager,
        state_manager: StateManager,
        settings: AppSettings,
        notifier: Optional[WebhookNotifier] = None,
    ):
        self.trading_client = trading_client
        self.data_feed = data_feed
        self.state_manager = state_manager
        self.settings = settings
        self.notifier = notifier

    @retry_with_backoff(max_retries=3, initial_delay=1.0)
    def check_market_schedule(self) -> Tuple[bool, str]:
        """Verify market is open and not within 5-minute auction spread buffers.

        Rules:
            1. clock.is_open must be True.
            2. Avoid 09:30 - 09:35 ET (opening auction volatility and wide spreads).
            3. Avoid 15:55 - 16:00 ET (closing auction cross imbalances).

        Returns:
            Tuple[bool, str]: (is_tradeable, reason)
        """
        clock = self.trading_client.get_clock()
        if not clock.is_open:
            return False, "Market is closed."

        # Convert clock timestamp to US/Eastern
        clock_dt = clock.timestamp
        if clock_dt.tzinfo is None:
            clock_dt = clock_dt.replace(tzinfo=datetime.timezone.utc)
        ny_time = clock_dt.astimezone(NY_TZ).time()

        open_buffer_start = datetime.time(9, 30)
        open_buffer_end = datetime.time(9, 35)
        close_buffer_start = datetime.time(15, 55)
        close_buffer_end = datetime.time(16, 0)

        if open_buffer_start <= ny_time < open_buffer_end:
            return False, f"Market in opening auction buffer ({ny_time.strftime('%H:%M:%S')} ET < 09:35 ET)."

        if close_buffer_start <= ny_time < close_buffer_end:
            return False, f"Market in closing auction buffer ({ny_time.strftime('%H:%M:%S')} ET >= 15:55 ET)."

        return True, "Market is open and within active continuous trading hours."

    def generate_client_order_id(self, side: str, timestamp_utc: Optional[datetime.datetime] = None) -> str:
        """Generate deterministic client order ID to prevent duplicate executions in the same hour.

        Format: spy_mr_YYYYMMDDHH_{side}
        """
        now = timestamp_utc or datetime.datetime.now(datetime.timezone.utc)
        hour_tag = now.strftime("%Y%m%d%H")
        return f"spy_mr_{hour_tag}_{side.lower()}"

    def reconcile_state_with_broker(self, state: BotState) -> BotState:
        """Synchronize local bot state against live Alpaca positions and open orders.

        Ensures cash-only integrity and prevents phantom state divergence.
        """
        try:
            positions = self.trading_client.get_all_positions()
            spy_pos = next((p for p in positions if p.symbol == self.settings.trading.symbol), None)

            if spy_pos is not None:
                qty = abs(float(spy_pos.qty))
                avg_entry = float(spy_pos.avg_entry_price)
                if not state.in_position:
                    logger.warning("Reconciliation found open Alpaca position of %.4f SPY not in state. Syncing.", qty)
                    state.in_position = True
                    state.position_qty = qty
                    state.open_trade_entry_price = avg_entry
                else:
                    state.position_qty = qty
            else:
                if state.in_position:
                    logger.warning("Reconciliation found NO Alpaca SPY position but state showed in_position. Resetting.")
                    state.in_position = False
                    state.position_qty = 0.0
                    state.bars_held = 0

            state.last_reconciliation_time = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.state_manager.save_state(state)
        except Exception as exc:
            logger.error("State reconciliation failed: %s", exc)

        return state

    def execute_long_entry(
        self,
        target_shares: float,
        state: BotState,
        signal_rsi: float,
        signal_z_score: float,
        signal_ibs: float,
        active_stop_price: float,
        entry_atr: float,
    ) -> bool:
        """Execute long entry using marketable limit collar (or fractional market order).

        Args:
            target_shares: Calculated shares to purchase.
            state: Active bot state.
            signal_rsi: RSI value at signal generation.
            signal_z_score: Z-Score value at signal generation.
            signal_ibs: IBS value at signal generation.
            active_stop_price: Pre-calculated stop price.
            entry_atr: Hourly ATR at entry.

        Returns:
            bool: True if filled and recorded, False otherwise.
        """
        if target_shares <= 0.0:
            logger.warning("Aborting entry: target shares <= 0 (%f)", target_shares)
            return False

        # Guard: Check market schedule
        is_open, reason = self.check_market_schedule()
        if not is_open:
            logger.warning("Entry rejected: %s", reason)
            return False

        # Quote retrieval
        quote = self.data_feed.fetch_latest_quote(self.settings.trading.symbol)
        ask_price = quote["ask_price"]
        bid_price = quote["bid_price"]
        spread_pct = quote["spread_pct"]

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        client_order_id = self.generate_client_order_id("buy", now_utc)

        # Check existing order with this client_order_id to ensure idempotency
        try:
            req = GetOrdersRequest(status=QueryOrderStatus.ALL, symbols=[self.settings.trading.symbol])
            existing_orders = self.trading_client.get_orders(req)
            if any(o.client_order_id == client_order_id for o in existing_orders):
                logger.warning("Idempotency guard: Order %s already exists. Skipping entry.", client_order_id)
                return False
        except Exception as exc:
            logger.warning("Could not check open orders for idempotency: %s", exc)

        is_fractional = (target_shares % 1.0) != 0.0
        submitted_order = None

        if is_fractional:
            # Fractional shares require MarketOrderRequest with TimeInForce.DAY
            if spread_pct > self.settings.trading.max_fractional_spread_pct:
                logger.warning(
                    "Fractional entry aborted: spread %.4f%% exceeds tolerance %.4f%%",
                    spread_pct * 100,
                    self.settings.trading.max_fractional_spread_pct * 100,
                )
                return False

            logger.info("Submitting fractional MARKET BUY order for %.4f shares (spread: %.4f%%)", target_shares, spread_pct * 100)
            order_req = MarketOrderRequest(
                symbol=self.settings.trading.symbol,
                qty=target_shares,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.DAY,
                client_order_id=client_order_id,
            )
        else:
            # Whole share entry: Marketable Limit Order with +0.05% (+5 bps) collar
            limit_price = round(ask_price * (1.0 + self.settings.trading.slippage_collar_bps), 2)
            logger.info(
                "Submitting whole-share LIMIT BUY order for %.4f shares at collar $%.2f (ask: $%.2f)",
                target_shares,
                limit_price,
                ask_price,
            )
            order_req = LimitOrderRequest(
                symbol=self.settings.trading.symbol,
                qty=int(target_shares),
                limit_price=limit_price,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.DAY,
                client_order_id=client_order_id,
            )

        try:
            submitted_order = self.trading_client.submit_order(order_req)
            logger.info("Submitted BUY order %s (Client ID: %s)", submitted_order.id, client_order_id)
        except Exception as exc:
            logger.error("Failed to submit entry order: %s", exc)
            return False

        # Wait for fill or timeout (120 seconds limit timeout)
        filled_order = self._wait_for_fill_or_cancel(
            order_id=submitted_order.id,
            timeout_seconds=self.settings.trading.limit_order_timeout_seconds,
        )

        if filled_order is None or str(filled_order.status).lower() not in ("filled", "orderstatus.filled"):
            logger.warning("Entry order %s did not fill completely. Abandoning entry.", submitted_order.id)
            return False

        fill_price = float(filled_order.filled_avg_price or ask_price)
        filled_qty = float(filled_order.filled_qty or target_shares)
        notional = round(fill_price * filled_qty, 2)

        # Get latest equity for ledger
        account = self.trading_client.get_account()
        current_equity = float(account.equity)

        # Update bot state
        state.in_position = True
        state.open_trade_entry_time = now_utc.isoformat()
        state.open_trade_entry_price = fill_price
        state.open_trade_entry_atr = entry_atr
        state.bars_held = 0
        state.position_qty = filled_qty
        state.active_stop_price = active_stop_price
        state.entry_rsi = signal_rsi
        state.entry_z_score = signal_z_score
        state.entry_ibs = signal_ibs
        self.state_manager.save_state(state)

        # Audit ledger record
        self.state_manager.record_trade(
            symbol=self.settings.trading.symbol,
            side="BUY",
            qty=filled_qty,
            fill_price_usd=fill_price,
            notional_usd=notional,
            client_order_id=client_order_id,
            rsi_at_signal=signal_rsi,
            z_score_at_signal=signal_z_score,
            ibs_at_signal=signal_ibs,
            stop_price_usd=active_stop_price,
            exit_reason="LONG_ENTRY",
            realized_pnl_usd=0.0,
            account_equity_usd=current_equity,
            timestamp_utc=now_utc,
        )

        if self.notifier:
            self.notifier.send_alert(
                message=f"Filled BUY {filled_qty:.4f} {self.settings.trading.symbol} @ ${fill_price:.2f}. Stop: ${active_stop_price:.2f}",
                level="INFO",
                title="Entry Order Executed",
                extra_fields={"Notional": f"${notional:,.2f}", "RSI": f"{signal_rsi:.2f}", "Z-Score": f"{signal_z_score:.2f}"},
            )

        return True

    def execute_exit(
        self,
        state: BotState,
        exit_reason: str,
        current_rsi: float = 0.0,
        current_z_score: float = 0.0,
        current_ibs: float = 0.0,
    ) -> bool:
        """Liquidate open long position using a Market Order.

        Args:
            state: Active bot state.
            exit_reason: Reason for exit (STOP_LOSS_HIT, TIME_STOP_5_DAYS, PROFIT_TARGET, etc.).
            current_rsi: Current RSI value.
            current_z_score: Current Z-score value.
            current_ibs: Current IBS value.

        Returns:
            bool: True if liquidation completed successfully.
        """
        # Always check actual position held at Alpaca to strictly prevent short selling
        positions = self.trading_client.get_all_positions()
        spy_pos = next((p for p in positions if p.symbol == self.settings.trading.symbol), None)

        if spy_pos is None:
            logger.warning("Exit requested but no open position found at broker for %s.", self.settings.trading.symbol)
            state.in_position = False
            state.position_qty = 0.0
            state.bars_held = 0
            self.state_manager.save_state(state)
            return True

        actual_qty = abs(float(spy_pos.qty))
        if actual_qty <= 0.0:
            return True

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        client_order_id = self.generate_client_order_id("sell", now_utc)

        logger.info(
            "Executing %s exit: Submitting MARKET SELL for %.4f shares of %s",
            exit_reason,
            actual_qty,
            self.settings.trading.symbol,
        )

        order_req = MarketOrderRequest(
            symbol=self.settings.trading.symbol,
            qty=actual_qty,
            side=OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
            client_order_id=client_order_id,
        )

        try:
            submitted_order = self.trading_client.submit_order(order_req)
        except Exception as exc:
            logger.error("Failed to submit exit order: %s", exc)
            return False

        filled_order = self._wait_for_fill_or_cancel(submitted_order.id, timeout_seconds=60)
        fill_price = float(filled_order.filled_avg_price) if (filled_order and filled_order.filled_avg_price) else 0.0

        if fill_price == 0.0:
            quote = self.data_feed.fetch_latest_quote(self.settings.trading.symbol)
            fill_price = quote["bid_price"]

        entry_price = state.open_trade_entry_price
        realized_pnl = round((fill_price - entry_price) * actual_qty, 2)
        notional = round(fill_price * actual_qty, 2)

        account = self.trading_client.get_account()
        current_equity = float(account.equity)

        # Update and reset state
        state.in_position = False
        state.position_qty = 0.0
        state.bars_held = 0
        state.open_trade_entry_price = 0.0
        state.open_trade_entry_atr = 0.0
        state.open_trade_entry_time = ""
        state.active_stop_price = 0.0
        self.state_manager.save_state(state)

        # Record in trade audit ledger
        self.state_manager.record_trade(
            symbol=self.settings.trading.symbol,
            side="SELL",
            qty=actual_qty,
            fill_price_usd=fill_price,
            notional_usd=notional,
            client_order_id=client_order_id,
            rsi_at_signal=current_rsi,
            z_score_at_signal=current_z_score,
            ibs_at_signal=current_ibs,
            stop_price_usd=0.0,
            exit_reason=exit_reason,
            realized_pnl_usd=realized_pnl,
            account_equity_usd=current_equity,
            timestamp_utc=now_utc,
        )

        if self.notifier:
            pnl_str = f"+${realized_pnl:,.2f}" if realized_pnl >= 0 else f"-${abs(realized_pnl):,.2f}"
            self.notifier.send_alert(
                message=f"Filled SELL {actual_qty:.4f} {self.settings.trading.symbol} @ ${fill_price:.2f}. PnL: {pnl_str} ({exit_reason})",
                level="INFO" if realized_pnl >= 0 else "WARNING",
                title="Exit Order Executed",
                extra_fields={"PnL": pnl_str, "Exit Reason": exit_reason, "Equity": f"${current_equity:,.2f}"},
            )

        return True

    def trigger_emergency_liquidation(self, reason: str) -> None:
        """Emergency circuit breaker liquidation: cancel all orders and liquidate all positions."""
        logger.critical("EMERGENCY LIQUIDATION TRIGGERED: %s", reason)
        try:
            self.trading_client.cancel_orders()
            logger.info("Cancelled all open orders.")
        except Exception as exc:
            logger.error("Failed to cancel open orders: %s", exc)

        try:
            self.trading_client.close_all_positions(cancel_orders=True)
            logger.info("Liquidated all positions.")
        except Exception as exc:
            logger.error("Failed to close all positions: %s", exc)

    def _wait_for_fill_or_cancel(self, order_id: Any, timeout_seconds: int = 120):
        """Poll order status until filled, cancelled, or timeout elapsed."""
        start_time = time.time()
        while time.time() - start_time < timeout_seconds:
            try:
                order = self.trading_client.get_order_by_id(order_id)
                status_str = str(order.status).lower()
                if "filled" in status_str and "partially" not in status_str:
                    logger.info("Order %s filled at avg price %s", order_id, order.filled_avg_price)
                    return order
                if "canceled" in status_str or "expired" in status_str or "rejected" in status_str:
                    logger.warning("Order %s ended with status: %s", order_id, order.status)
                    return order
            except Exception as exc:
                logger.warning("Error querying order status for %s: %s", order_id, exc)

            time.sleep(2.0)

        # Timeout reached: attempt cancel
        logger.warning("Order %s timed out after %ds without fill. Cancelling order.", order_id, timeout_seconds)
        try:
            self.trading_client.cancel_order_by_id(order_id)
        except Exception as exc:
            logger.warning("Error cancelling timed-out order %s: %s", order_id, exc)

        # Final check
        try:
            return self.trading_client.get_order_by_id(order_id)
        except Exception:
            return None
