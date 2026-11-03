"""Out-of-sample walk-forward backtesting framework with spread & slippage friction modeling."""

from __future__ import annotations

import argparse
import datetime
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import IndicatorConfig, RiskConfig
from core.indicators import compute_all_indicators
from core.risk_engine import RiskEngine
from core.strategy import SignalType, calculate_active_stop_price


@dataclass
class SimulatedTrade:
    """Record of a simulated backtest trade."""

    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    symbol: str
    shares: float
    entry_price_raw: float
    entry_price_filled: float
    exit_price_raw: float
    exit_price_filled: float
    stop_price: float
    exit_reason: str
    bars_held: int
    gross_pnl: float
    net_pnl: float
    return_pct: float


@dataclass
class PerformanceMetrics:
    """Computed portfolio performance metrics."""

    total_trades: int
    win_trades: int
    loss_trades: int
    win_rate_pct: float
    profit_factor: float
    total_net_pnl: float
    total_return_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    avg_trade_pnl: float
    avg_bars_held: float


class WalkForwardBacktester:
    """Walk-forward backtesting engine with realistic trade friction."""

    VALID_STOP_MODES = ("bar_close_market", "resting_stop")

    def __init__(
        self,
        initial_capital: float = 100_000.0,
        friction_bps_per_side: float = 0.0003,  # 3 bps per side (0.03%)
        risk_config: Optional[RiskConfig] = None,
        indicator_config: Optional[IndicatorConfig] = None,
        stop_mode: str = "bar_close_market",
    ):
        if stop_mode not in self.VALID_STOP_MODES:
            raise ValueError(f"Invalid stop_mode '{stop_mode}'. Must be one of {self.VALID_STOP_MODES}.")
        self.initial_capital = initial_capital
        self.friction_bps = friction_bps_per_side
        self.commission_usd = 0.0  # $0.00 commission as configured
        self.risk_config = risk_config or RiskConfig()
        self.indicator_config = indicator_config or IndicatorConfig()
        self.stop_mode = stop_mode
        self.risk_engine = RiskEngine(self.risk_config)

    def run_simulation(self, df: pd.DataFrame) -> Tuple[List[SimulatedTrade], pd.Series]:
        """Run event-driven simulation across the provided DataFrame.

        Args:
            df: DataFrame with OHLCV and precomputed indicators.

        Returns:
            Tuple[List[SimulatedTrade], pd.Series]: List of trades and equity curve series.
        """
        equity = self.initial_capital
        cash = self.initial_capital
        peak_equity = self.initial_capital
        last_session_equity = self.initial_capital
        active_session_date: Optional[datetime.date] = None
        daily_breaker_locked = False
        kill_switch_tripped = False

        equity_curve: Dict[pd.Timestamp, float] = {}
        trades: List[SimulatedTrade] = []

        in_position = False
        entry_price = 0.0
        entry_price_filled = 0.0
        entry_atr = 0.0
        shares = 0.0
        active_stop = 0.0
        bars_held = 0
        entry_time = None

        pending_entry: Optional[Dict[str, float]] = None
        pending_exit_reason: Optional[str] = None

        for idx, row in df.iterrows():
            current_time = idx
            open_price = float(row["open"])
            close_price = float(row["close"])
            high_price = float(row["high"])
            low_price = float(row["low"])
            rsi = float(row.get("rsi_14", 50.0))
            atr = float(row.get("atr_14", 0.0))
            z_score = float(row.get("z_score_20", 0.0))
            ibs = float(row.get("ibs", 0.5))
            regime_ok = bool(row.get("regime_ok", False))

            # Session boundary tracking: defined by UTC calendar date on synthetic data.
            # NOTE: Real market data will require US/Eastern (America/New_York) session dates.
            current_session_date = (
                current_time.date() if hasattr(current_time, "date") else pd.Timestamp(current_time).date()
            )
            if active_session_date is None:
                active_session_date = current_session_date
                last_session_equity = self.initial_capital
            elif current_session_date != active_session_date:
                active_session_date = current_session_date
                last_session_equity = equity
                daily_breaker_locked = False

            # 1. Execute pending orders at current bar's open (bar t+1 open relative to signal bar t)
            if in_position and pending_exit_reason is not None:
                raw_exit_price = open_price
                filled_exit_price = raw_exit_price * (1.0 - self.friction_bps)
                gross_pnl = (raw_exit_price - entry_price) * shares
                net_pnl = (filled_exit_price - entry_price_filled) * shares - (2.0 * self.commission_usd)
                return_pct = (filled_exit_price - entry_price_filled) / entry_price_filled

                cash += (filled_exit_price * shares) - self.commission_usd
                equity = cash

                trades.append(
                    SimulatedTrade(
                        entry_time=entry_time,
                        exit_time=current_time,
                        symbol="SPY",
                        shares=shares,
                        entry_price_raw=entry_price,
                        entry_price_filled=entry_price_filled,
                        exit_price_raw=raw_exit_price,
                        exit_price_filled=filled_exit_price,
                        stop_price=active_stop,
                        exit_reason=pending_exit_reason,
                        bars_held=bars_held,
                        gross_pnl=gross_pnl,
                        net_pnl=net_pnl,
                        return_pct=return_pct,
                    )
                )

                closed_reason = pending_exit_reason
                in_position = False
                shares = 0.0
                entry_price = 0.0
                entry_price_filled = 0.0
                entry_atr = 0.0
                active_stop = 0.0
                bars_held = 0
                entry_time = None
                pending_exit_reason = None

                if closed_reason == "KILL_SWITCH":
                    equity_curve[current_time] = equity
                    break

            elif not in_position and pending_entry is not None:
                if not daily_breaker_locked and not kill_switch_tripped:
                    raw_entry_price = open_price
                    filled_entry_price = raw_entry_price * (1.0 + self.friction_bps)
                    order_shares = pending_entry["shares"]
                    signal_atr = pending_entry["atr"]

                    # Position sizing uses only information available at signal time (signal-bar
                    # close and ATR). Shares are fixed at order time (order_shares), and at fill
                    # time we cap the total cost at 95% of available cash at the actual fill price.
                    max_cash_shares_at_fill = (
                        math.floor(((cash * self.risk_config.max_cash_allocation_pct) / filled_entry_price) * 10000.0)
                        / 10000.0
                    )
                    calculated_shares = min(order_shares, max_cash_shares_at_fill)

                    if calculated_shares > 0.0 and (calculated_shares * filled_entry_price + self.commission_usd) <= cash:
                        shares = calculated_shares
                        entry_price = raw_entry_price
                        entry_price_filled = filled_entry_price
                        entry_atr = signal_atr
                        active_stop = calculate_active_stop_price(
                            entry_price=entry_price,
                            entry_atr=entry_atr,
                            atr_multiplier=self.risk_config.atr_stop_multiplier,
                            max_loss_pct=self.risk_config.hard_catastrophe_floor_pct,
                        )
                        entry_time = current_time
                        bars_held = 0
                        in_position = True

                        cost = (shares * filled_entry_price) + self.commission_usd
                        cash -= cost
                pending_entry = None

            # 2. Intrabar evaluation for resting stop (if in_position)
            exited_intrabar = False
            if in_position:
                bars_held += 1
                active_stop = calculate_active_stop_price(
                    entry_price=entry_price,
                    entry_atr=entry_atr,
                    atr_multiplier=self.risk_config.atr_stop_multiplier,
                    max_loss_pct=self.risk_config.hard_catastrophe_floor_pct,
                )

                if self.stop_mode == "resting_stop" and low_price <= active_stop:
                    # If the bar opens at or below the stop, fill at open * (1 - friction);
                    # otherwise fill at stop * (1 - friction).
                    raw_exit_price = open_price if open_price <= active_stop else active_stop
                    filled_exit_price = raw_exit_price * (1.0 - self.friction_bps)
                    gross_pnl = (raw_exit_price - entry_price) * shares
                    net_pnl = (filled_exit_price - entry_price_filled) * shares - (2.0 * self.commission_usd)
                    return_pct = (filled_exit_price - entry_price_filled) / entry_price_filled

                    cash += (filled_exit_price * shares) - self.commission_usd
                    equity = cash

                    trades.append(
                        SimulatedTrade(
                            entry_time=entry_time,
                            exit_time=current_time,
                            symbol="SPY",
                            shares=shares,
                            entry_price_raw=entry_price,
                            entry_price_filled=entry_price_filled,
                            exit_price_raw=raw_exit_price,
                            exit_price_filled=filled_exit_price,
                            stop_price=active_stop,
                            exit_reason="STOP_LOSS",
                            bars_held=bars_held,
                            gross_pnl=gross_pnl,
                            net_pnl=net_pnl,
                            return_pct=return_pct,
                        )
                    )

                    in_position = False
                    shares = 0.0
                    entry_price = 0.0
                    entry_price_filled = 0.0
                    entry_atr = 0.0
                    active_stop = 0.0
                    bars_held = 0
                    entry_time = None
                    exited_intrabar = True

            # 3. Bar-close mark-to-market & circuit breaker evaluation
            if in_position:
                equity = cash + (shares * close_price)
            else:
                equity = cash

            if equity > peak_equity:
                peak_equity = equity

            tripped, trigger_type, _ = self.risk_engine.check_circuit_breakers(
                current_equity=equity,
                last_equity=last_session_equity,
                peak_equity=peak_equity,
            )

            if tripped:
                if trigger_type == "DRAWDOWN_KILL_SWITCH":
                    kill_switch_tripped = True
                    pending_entry = None
                    if in_position:
                        pending_exit_reason = "KILL_SWITCH"
                    else:
                        equity_curve[current_time] = equity
                        break
                elif trigger_type == "DAILY_CIRCUIT_BREAKER":
                    daily_breaker_locked = True
                    pending_entry = None
                    if in_position and pending_exit_reason is None:
                        pending_exit_reason = "CIRCUIT_BREAKER"

            # 4. Bar-close strategy exit and entry signals (fill at next bar's open)
            if not kill_switch_tripped and not exited_intrabar:
                if in_position and pending_exit_reason is None:
                    # Check Stop Loss (Priority 1 — bar_close_market mode mirrors live bot)
                    if self.stop_mode == "bar_close_market" and close_price <= active_stop:
                        pending_exit_reason = "STOP_LOSS"

                    # Check Time Stop (Priority 2)
                    elif bars_held >= self.risk_config.time_stop_bars:
                        pending_exit_reason = "TIME_STOP"

                    # Check Profit Exit (Priority 3)
                    elif (
                        close_price >= (entry_price + self.indicator_config.profit_atr_target_multiplier * entry_atr)
                        and (
                            rsi >= self.indicator_config.rsi_profit_exit_threshold
                            or z_score >= self.indicator_config.zscore_profit_exit_threshold
                        )
                    ):
                        pending_exit_reason = "PROFIT_TARGET"

                elif not in_position and not daily_breaker_locked:
                    # Check Long Entry (Priority 4)
                    if (
                        rsi < self.indicator_config.rsi_oversold_threshold
                        and z_score < self.indicator_config.zscore_oversold_threshold
                        and ibs <= self.indicator_config.ibs_oversold_threshold
                        and regime_ok
                    ):
                        # Position sizing uses only information available at signal time
                        # (signal-bar close and ATR). Shares are fixed at order time.
                        signal_stop = calculate_active_stop_price(
                            entry_price=close_price,
                            entry_atr=atr,
                            atr_multiplier=self.risk_config.atr_stop_multiplier,
                            max_loss_pct=self.risk_config.hard_catastrophe_floor_pct,
                        )
                        order_shares, _, _, _ = self.risk_engine.calculate_position_size(
                            account_equity=equity,
                            available_cash=cash,
                            entry_price=close_price,
                            active_stop_price=signal_stop,
                        )
                        if order_shares > 0.0:
                            pending_entry = {
                                "shares": order_shares,
                                "atr": atr,
                            }

            equity_curve[current_time] = equity

        equity_series = pd.Series(equity_curve)
        return trades, equity_series

    def calculate_metrics(self, trades: List[SimulatedTrade], equity_curve: pd.Series) -> PerformanceMetrics:
        """Calculate quantitative performance metrics."""
        if not trades or equity_curve.empty:
            return PerformanceMetrics(
                total_trades=0,
                win_trades=0,
                loss_trades=0,
                win_rate_pct=0.0,
                profit_factor=0.0,
                total_net_pnl=0.0,
                total_return_pct=0.0,
                max_drawdown_pct=0.0,
                sharpe_ratio=0.0,
                avg_trade_pnl=0.0,
                avg_bars_held=0.0,
            )

        total_trades = len(trades)
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        win_trades = len(wins)
        loss_trades = len(losses)
        win_rate_pct = (win_trades / total_trades) * 100.0

        gross_profits = sum(t.net_pnl for t in wins)
        gross_losses = abs(sum(t.net_pnl for t in losses))
        profit_factor = round(gross_profits / gross_losses, 2) if gross_losses > 0 else float("inf")

        total_net_pnl = sum(t.net_pnl for t in trades)
        total_return_pct = ((equity_curve.iloc[-1] - self.initial_capital) / self.initial_capital) * 100.0

        # Maximum Drawdown
        running_max = equity_curve.cummax()
        drawdowns = (equity_curve - running_max) / running_max
        max_drawdown_pct = abs(drawdowns.min()) * 100.0

        # Annualized Sharpe Ratio (hourly bars: ~1750 market hours per year)
        hourly_returns = equity_curve.pct_change().dropna()
        if len(hourly_returns) > 1 and hourly_returns.std() > 0:
            sharpe_ratio = (hourly_returns.mean() / hourly_returns.std()) * math.sqrt(1750)
        else:
            sharpe_ratio = 0.0

        avg_trade_pnl = total_net_pnl / total_trades
        avg_bars_held = sum(t.bars_held for t in trades) / total_trades

        return PerformanceMetrics(
            total_trades=total_trades,
            win_trades=win_trades,
            loss_trades=loss_trades,
            win_rate_pct=round(win_rate_pct, 2),
            profit_factor=profit_factor if profit_factor != float("inf") else 999.0,
            total_net_pnl=round(total_net_pnl, 2),
            total_return_pct=round(total_return_pct, 2),
            max_drawdown_pct=round(max_drawdown_pct, 2),
            sharpe_ratio=round(sharpe_ratio, 2),
            avg_trade_pnl=round(avg_trade_pnl, 2),
            avg_bars_held=round(avg_bars_held, 1),
        )

    def calculate_exit_reason_breakdown(
        self, trades: List[SimulatedTrade]
    ) -> Dict[str, Dict[str, float]]:
        """Calculate trade count, win rate %, and average net PnL ($) grouped by exit reason."""
        breakdown: Dict[str, Dict[str, float]] = {}
        target_reasons = ["STOP_LOSS", "PROFIT_TARGET", "TIME_STOP", "CIRCUIT_BREAKER", "KILL_SWITCH"]

        for reason in target_reasons:
            matching = [t for t in trades if reason in t.exit_reason.upper()]
            count = len(matching)
            if count > 0:
                wins = len([t for t in matching if t.net_pnl > 0])
                win_rate = (wins / count) * 100.0
                total_pnl = sum(t.net_pnl for t in matching)
                avg_pnl = total_pnl / count
            else:
                win_rate = 0.0
                total_pnl = 0.0
                avg_pnl = 0.0

            breakdown[reason] = {
                "count": count,
                "win_rate_pct": round(win_rate, 2),
                "avg_pnl_usd": round(avg_pnl, 2),
                "total_pnl_usd": round(total_pnl, 2),
            }

        return breakdown

    def print_report(
        self,
        in_sample_metrics: PerformanceMetrics,
        out_of_sample_metrics: PerformanceMetrics,
        combined_metrics: PerformanceMetrics,
        trades: Optional[List[SimulatedTrade]] = None,
    ) -> None:
        """Render a formatted performance comparison table and Exit Reason Breakdown table."""
        print("\n" + "=" * 96)
        print("                 SPY MEAN-REVERSION BOT — WALK-FORWARD BACKTEST REPORT                 ")
        print(f"                               Stop Mode: {self.stop_mode}                               ")
        print("=" * 96)
        print(
            f"{'Metric':<24} | {'In-Sample (70%)':<15} | "
            f"{'OOS (30% | fresh $100,000 capital)':<34} | {'Combined (compounded)'}"
        )
        print("-" * 96)
        print(f"{'Total Trades':<24} | {in_sample_metrics.total_trades:<15} | {out_of_sample_metrics.total_trades:<34} | {combined_metrics.total_trades}")
        print(f"{'Win Rate (%)':<24} | {in_sample_metrics.win_rate_pct:<14.1f}% | {out_of_sample_metrics.win_rate_pct:<33.1f}% | {combined_metrics.win_rate_pct:.1f}%")
        print(f"{'Profit Factor':<24} | {in_sample_metrics.profit_factor:<15.2f} | {out_of_sample_metrics.profit_factor:<34.2f} | {combined_metrics.profit_factor:.2f}")
        print(f"{'Total Net PnL ($)':<24} | ${in_sample_metrics.total_net_pnl:<14,.2f} | ${out_of_sample_metrics.total_net_pnl:<33,.2f} | ${combined_metrics.total_net_pnl:,.2f}")
        print(f"{'Total Return (%)':<24} | {in_sample_metrics.total_return_pct:<14.2f}% | {out_of_sample_metrics.total_return_pct:<33.2f}% | {combined_metrics.total_return_pct:.2f}%")
        print(f"{'Max Drawdown (%)':<24} | {in_sample_metrics.max_drawdown_pct:<14.2f}% | {out_of_sample_metrics.max_drawdown_pct:<33.2f}% | {combined_metrics.max_drawdown_pct:.2f}%")
        print(f"{'Annualized Sharpe':<24} | {in_sample_metrics.sharpe_ratio:<15.2f} | {out_of_sample_metrics.sharpe_ratio:<34.2f} | {combined_metrics.sharpe_ratio:.2f}")
        print(f"{'Avg Trade PnL ($)':<24} | ${in_sample_metrics.avg_trade_pnl:<14,.2f} | ${out_of_sample_metrics.avg_trade_pnl:<33,.2f} | ${combined_metrics.avg_trade_pnl:,.2f}")
        print(f"{'Avg Bars Held':<24} | {in_sample_metrics.avg_bars_held:<15.1f} | {out_of_sample_metrics.avg_bars_held:<34.1f} | {combined_metrics.avg_bars_held:.1f}")
        print("=" * 96)
        print("Friction modeled: 0.03% (3 bps) slippage + bid-ask spread per side (0.06% RT), Commission: $0.00")

        if trades is not None:
            breakdown = self.calculate_exit_reason_breakdown(trades)
            print("-" * 96)
            print("                               EXIT REASON BREAKDOWN TABLE                                ")
            print("-" * 96)
            print(f"{'Exit Reason':<25} | {'Trade Count':<14} | {'Win Rate (%)':<16} | {'Avg PnL ($)'}")
            print("-" * 96)
            for reason in ["STOP_LOSS", "PROFIT_TARGET", "TIME_STOP", "CIRCUIT_BREAKER", "KILL_SWITCH"]:
                stats = breakdown[reason]
                pnl = stats["avg_pnl_usd"]
                pnl_str = f"${pnl:,.2f}" if pnl >= 0 else f"-${abs(pnl):,.2f}"
                print(f"{reason:<25} | {stats['count']:<14} | {stats['win_rate_pct']:<15.1f}% | {pnl_str}")

        print("=" * 96 + "\n")


def generate_synthetic_spy_data(n_bars: int = 3500, seed: int = 42) -> pd.DataFrame:
    """Generate realistic synthetic 1-hour SPY bars for testing/backtesting.

    Models mean-reverting noise around a trending drift with realistic intraday volatility.
    """
    np.random.seed(seed)
    start_dt = datetime.datetime(2024, 1, 2, 9, 30, tzinfo=datetime.timezone.utc)
    dates = [start_dt + datetime.timedelta(hours=i) for i in range(n_bars)]

    # Geometric random walk with mean reversion overlay
    price = 470.0
    records = []

    for dt in dates:
        drift = 0.00005
        volatility = np.random.normal(0, 0.004)
        pct_change = drift + volatility
        open_price = price
        close_price = price * (1.0 + pct_change)
        high_price = max(open_price, close_price) * (1.0 + abs(np.random.normal(0, 0.002)))
        low_price = min(open_price, close_price) * (1.0 - abs(np.random.normal(0, 0.002)))
        volume = int(np.random.uniform(500_000, 4_000_000))

        records.append({
            "timestamp": dt,
            "open": round(open_price, 2),
            "high": round(high_price, 2),
            "low": round(low_price, 2),
            "close": round(close_price, 2),
            "volume": volume,
        })
        price = close_price

    df = pd.DataFrame(records).set_index("timestamp")
    return df


def fetch_or_load_spy_data(
    api_key: Optional[str] = None,
    secret_key: Optional[str] = None,
    csv_path: Optional[str] = None,
) -> pd.DataFrame:
    """Fetch 2 years of SPY 1-hour bars from Alpaca, or load from CSV, or generate synthetic data."""
    if csv_path and os.path.exists(csv_path):
        print(f"Loading SPY bars from local file: {csv_path}")
        df = pd.read_csv(csv_path, parse_dates=["timestamp"], index_col="timestamp")
        return df

    if api_key and secret_key and not api_key.startswith("your_"):
        try:
            print("Fetching historical SPY 1-Hour bars via Alpaca StockHistoricalDataClient...")
            client = StockHistoricalDataClient(api_key=api_key, secret_key=secret_key)
            end_time = datetime.datetime.now(datetime.timezone.utc)
            start_time = end_time - datetime.timedelta(days=730)  # 2 years

            req = StockBarsRequest(
                symbol_or_symbols="SPY",
                timeframe=TimeFrame.Hour,
                start=start_time,
                end=end_time,
                feed=DataFeed.IEX,
            )
            resp = client.get_stock_bars(req)
            df = resp.df
            if isinstance(df.index, pd.MultiIndex):
                df = df.xs("SPY", level=0)
            df = df.sort_index()[["open", "high", "low", "close", "volume"]]
            return df
        except Exception as exc:
            print(f"Alpaca fetch failed ({exc}). Falling back to synthetic simulation data.")

    print("Using deterministic 2-year synthetic SPY dataset (3,500 1-hour bars) for backtest validation.")
    return generate_synthetic_spy_data(3500)


def main():
    parser = argparse.ArgumentParser(description="Walk-Forward SPY Mean Reversion Backtester")
    parser.add_argument("--csv", type=str, default=None, help="Path to historical SPY CSV file")
    parser.add_argument("--initial-capital", type=float, default=100_000.0, help="Initial account capital")
    parser.add_argument(
        "--stop-mode",
        type=str,
        default="bar_close_market",
        choices=["bar_close_market", "resting_stop"],
        help="Stop loss execution mode ('bar_close_market' or 'resting_stop')",
    )
    args = parser.parse_args()

    api_key = os.environ.get("APCA_API_KEY_ID")
    secret_key = os.environ.get("APCA_API_SECRET_KEY")

    raw_df = fetch_or_load_spy_data(api_key=api_key, secret_key=secret_key, csv_path=args.csv)
    print(f"Processing indicators for {len(raw_df)} bars...")
    df = compute_all_indicators(raw_df)

    # 70% In-Sample / 30% Out-of-Sample split
    split_idx = int(len(df) * 0.70)
    in_sample_df = df.iloc[:split_idx]
    out_of_sample_df = df.iloc[split_idx:]

    backtester = WalkForwardBacktester(initial_capital=args.initial_capital, stop_mode=args.stop_mode)

    # Run simulations
    in_trades, in_curve = backtester.run_simulation(in_sample_df)
    out_trades, out_curve = backtester.run_simulation(out_of_sample_df)
    comb_trades, comb_curve = backtester.run_simulation(df)

    # Metrics
    in_metrics = backtester.calculate_metrics(in_trades, in_curve)
    out_metrics = backtester.calculate_metrics(out_trades, out_curve)
    comb_metrics = backtester.calculate_metrics(comb_trades, comb_curve)

    backtester.print_report(in_metrics, out_metrics, comb_metrics, trades=comb_trades)


if __name__ == "__main__":
    main()
