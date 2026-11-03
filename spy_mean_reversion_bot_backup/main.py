"""Main orchestration loop and graceful process management for SPY Mean Reversion Bot."""

from __future__ import annotations

import datetime
import logging
import signal
import sys
import time
from typing import Optional
from zoneinfo import ZoneInfo

from config.settings import AppSettings, load_settings
from core.data_feed import DataFeedManager
from core.execution import ExecutionEngine
from core.indicators import compute_all_indicators
from core.risk_engine import RiskEngine
from core.state_manager import BotState, StateManager
from core.strategy import SignalType, StrategyEngine
from utils.logger import setup_logger
from utils.notifier import WebhookNotifier

NY_TZ = ZoneInfo("America/New_York")


class TradingBotApplication:
    """Production-grade event loop orchestrator for SPY Mean Reversion."""

    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.logger = setup_logger("spy_bot", log_dir=settings.log_dir)
        self.notifier = WebhookNotifier(settings.alert_webhook_url)

        # Clients and managers
        self.state_manager = StateManager(settings.state_dir)
        self.trading_client = settings.create_trading_client()
        self.historical_data_client = settings.create_historical_data_client()
        self.data_feed = DataFeedManager(self.historical_data_client)
        self.risk_engine = RiskEngine(settings.risk)
        self.strategy = StrategyEngine(settings.indicators, settings.risk)
        self.execution = ExecutionEngine(
            trading_client=self.trading_client,
            data_feed=self.data_feed,
            state_manager=self.state_manager,
            settings=settings,
            notifier=self.notifier,
        )

        self._shutdown_requested = False
        self._last_processed_bar_time: Optional[datetime.datetime] = None
        self._setup_signals()

    def _setup_signals(self) -> None:
        """Register signal handlers for graceful shutdown."""
        signal.signal(signal.SIGINT, self._handle_shutdown_signal)
        signal.signal(signal.SIGTERM, self._handle_shutdown_signal)

    def _handle_shutdown_signal(self, signum: int, frame: object) -> None:
        signame = signal.Signals(signum).name
        self.logger.info("Received termination signal %s. Initiating graceful shutdown...", signame)
        self._shutdown_requested = True

    def initialize_and_validate(self) -> BotState:
        """Startup sequence: checks kill switches, validates paper mode, and initial state."""
        self.logger.info("=================================================================")
        self.logger.info("Starting SPY Mean Reversion Bot (Alpaca Paper Trading)")
        self.logger.info("=================================================================")

        # 1. Check persistent state and Kill Switch
        state = self.state_manager.load_state()
        if state.kill_switch_engaged:
            err_msg = (
                f"FATAL: Bot startup refused! Kill Switch is currently engaged. "
                f"Reason: {state.kill_reason}. A human operator must audit logs "
                f"and reset state/bot_state.json before restarting."
            )
            self.logger.critical(err_msg)
            self.notifier.send_alert(err_msg, level="CRITICAL", title="Bot Startup Refused")
            raise RuntimeError(err_msg)

        # 2. Verify broker connection and cash-only spot account status
        account = self.trading_client.get_account()
        current_equity = float(account.equity)
        cash = float(account.cash)
        non_marginable_bp = float(account.non_marginable_buying_power)
        available_cash = min(cash, non_marginable_bp)

        self.logger.info(
            "Broker Connected: Account #%s | Status: %s | Equity: $%,.2f | Cash: $%,.2f | Avail Cash: $%,.2f",
            account.account_number,
            account.status,
            current_equity,
            cash,
            available_cash,
        )

        # 3. High-Water Mark initialization
        if state.peak_equity <= 0.0:
            state.peak_equity = current_equity
            self.logger.info("Initialized High-Water Mark peak equity to $%,.2f", current_equity)
            self.state_manager.save_state(state)
        elif current_equity > state.peak_equity:
            self.logger.info("New Peak Equity detected: $%,.2f (Previous: $%,.2f)", current_equity, state.peak_equity)
            state.peak_equity = current_equity
            self.state_manager.save_state(state)

        # 4. Synchronize local state with broker positions
        state = self.execution.reconcile_state_with_broker(state)
        return state

    def run(self) -> None:
        """Main event loop running until SIGINT or kill switch trip."""
        state = self.initialize_and_validate()
        self.logger.info("Bot successfully initialized. Entering active evaluation loop.")

        while not self._shutdown_requested:
            try:
                self._iteration_step(state)
            except Exception as exc:
                self.logger.exception("Unexpected exception in main loop iteration: %s", exc)
                time.sleep(5.0)

            # Sleep interval
            for _ in range(self.settings.trading.poll_interval_seconds):
                if self._shutdown_requested:
                    break
                time.sleep(1.0)

        self.logger.info("Shutdown requested. Reconciling final state and exiting cleanly.")
        self.state_manager.save_state(state)
        self.logger.info("SPY Mean Reversion Bot stopped.")

    def _iteration_step(self, state: BotState) -> None:
        """Execute one complete evaluation step of the event loop."""
        account = self.trading_client.get_account()
        current_equity = float(account.equity)
        last_equity = float(account.last_equity)
        cash = float(account.cash)
        non_marginable_bp = float(account.non_marginable_buying_power)

        # Update peak equity if new high achieved
        if current_equity > state.peak_equity:
            state.peak_equity = current_equity
            self.state_manager.save_state(state)

        # 1. Circuit Breakers Check
        tripped, trigger_type, details = self.risk_engine.check_circuit_breakers(
            current_equity=current_equity,
            last_equity=last_equity,
            peak_equity=state.peak_equity,
        )

        if tripped:
            if trigger_type == "DRAWDOWN_KILL_SWITCH":
                # Critical 10% high-water mark drawdown
                state.kill_switch_engaged = True
                state.kill_reason = details
                self.state_manager.save_state(state)
                self.execution.trigger_emergency_liquidation(reason=details)
                self.notifier.send_alert(
                    message=f"CRITICAL: {details}. Terminating process immediately.",
                    level="CRITICAL",
                    title="Total Drawdown Kill Switch Engaged",
                )
                self.logger.critical("Process terminating with exit code 1 due to Kill Switch.")
                sys.exit(1)

            elif trigger_type == "DAILY_CIRCUIT_BREAKER":
                # Daily 3% intraday loss limit
                today_et = datetime.datetime.now(NY_TZ).strftime("%Y-%m-%d")
                if state.daily_lock_date != today_et:
                    state.daily_lock_date = today_et
                    self.state_manager.save_state(state)
                    self.execution.trigger_emergency_liquidation(reason=details)
                    self.notifier.send_alert(
                        message=f"WARNING: {details}. Trading locked for rest of session {today_et}.",
                        level="WARNING",
                        title="Daily Loss Circuit Breaker Tripped",
                    )
                self.logger.warning("Daily circuit breaker active for today (%s). Skipping market operations.", today_et)
                return

        # Check if today is daily locked
        today_et = datetime.datetime.now(NY_TZ).strftime("%Y-%m-%d")
        if state.daily_lock_date == today_et:
            self.logger.debug("Trading currently locked for session %s due to earlier circuit breaker.", today_et)
            return

        # 2. Market Schedule Check
        is_market_open, sched_reason = self.execution.check_market_schedule()
        if not is_market_open:
            self.logger.debug("Market inactive: %s", sched_reason)
            return

        # 3. Synchronize broker positions
        state = self.execution.reconcile_state_with_broker(state)

        # 4. Fetch 250 bars and compute indicators
        bars_df = self.data_feed.fetch_historical_bars(
            symbol=self.settings.trading.symbol,
            limit=self.settings.trading.warmup_bars,
        )

        if len(bars_df) < 200:
            self.logger.warning("Insufficient bars (%d) for 200-SMA regime filter. Waiting for data.", len(bars_df))
            return

        bars_with_indicators = compute_all_indicators(
            bars_df,
            rsi_period=self.settings.indicators.rsi_period,
            atr_period=self.settings.indicators.atr_period,
            zscore_period=self.settings.indicators.zscore_period,
            sma_period=self.settings.indicators.sma_regime_period,
            sma_factor=self.settings.indicators.regime_sma_factor,
            max_atr_ratio=self.settings.indicators.regime_max_atr_ratio,
        )

        latest_bar = bars_with_indicators.iloc[-1]
        latest_bar_time = bars_with_indicators.index[-1]

        # Detect new bar arrival and increment bars_held
        if self._last_processed_bar_time is not None and latest_bar_time > self._last_processed_bar_time:
            if state.in_position:
                state.bars_held += 1
                self.logger.info("New 1-hour bar closed. Position bars_held incremented to %d", state.bars_held)
                self.state_manager.save_state(state)

        self._last_processed_bar_time = latest_bar_time

        # 5. Evaluate Strategy Signals
        signal = self.strategy.evaluate(
            bar=latest_bar,
            in_position=state.in_position,
            entry_price=state.open_trade_entry_price,
            entry_atr=state.open_trade_entry_atr,
            bars_held=state.bars_held,
            symbol=self.settings.trading.symbol,
        )

        self.logger.info(
            "Evaluation: Close=$%.2f | RSI=%.2f | Z=%.2f | IBS=%.2f | Regime=%s | Signal=%s | Reason=%s",
            latest_bar["close"],
            latest_bar["rsi_14"],
            latest_bar["z_score_20"],
            latest_bar["ibs"],
            latest_bar["regime_ok"],
            signal.signal_type.value,
            signal.reason,
        )

        # 6. Execute Signals
        if signal.signal_type in (SignalType.EXIT_STOP_LOSS, SignalType.EXIT_TIME_STOP, SignalType.EXIT_PROFIT):
            self.execution.execute_exit(
                state=state,
                exit_reason=signal.signal_type.value,
                current_rsi=signal.rsi,
                current_z_score=signal.z_score,
                current_ibs=signal.ibs,
            )

        elif signal.signal_type == SignalType.ENTRY_LONG:
            # Pre-trade Risk Validation
            risk_assessment = self.risk_engine.evaluate_pre_trade_risk(
                account_equity=current_equity,
                cash=cash,
                non_marginable_bp=non_marginable_bp,
                last_equity=last_equity,
                peak_equity=state.peak_equity,
                entry_price=signal.price,
                active_stop_price=signal.active_stop_price,
                is_daily_locked=(state.daily_lock_date == today_et),
            )

            if not risk_assessment.approved:
                self.logger.warning("Entry signal aborted by risk engine: %s", risk_assessment.reason)
                return

            self.execution.execute_long_entry(
                target_shares=risk_assessment.shares,
                state=state,
                signal_rsi=signal.rsi,
                signal_z_score=signal.z_score,
                signal_ibs=signal.ibs,
                active_stop_price=signal.active_stop_price,
                entry_atr=signal.atr,
            )


def main() -> None:
    """Application entrypoint."""
    try:
        settings = load_settings()
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)

    bot = TradingBotApplication(settings)
    bot.run()


if __name__ == "__main__":
    main()
