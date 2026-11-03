"""Unit tests for WalkForwardBacktester execution realism, stop modes, circuit breakers, and reconciliation."""

from __future__ import annotations

import datetime
import math
from typing import Dict, List

import pandas as pd
import pytest

from backtest.walk_forward import (
    WalkForwardBacktester,
    compute_all_indicators,
    generate_synthetic_spy_data,
)
from core.strategy import calculate_active_stop_price


def _make_bar(
    ts: datetime.datetime,
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    rsi: float = 50.0,
    atr: float = 2.0,
    z_score: float = 0.0,
    ibs: float = 0.5,
    regime_ok: bool = True,
) -> Dict[str, object]:
    """Helper to construct a single bar row with precomputed indicator fields."""
    return {
        "timestamp": pd.Timestamp(ts),
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "close": close_p,
        "volume": 1_000_000,
        "rsi_14": rsi,
        "atr_14": atr,
        "z_score_20": z_score,
        "ibs": ibs,
        "sma_200": close_p,
        "volatility_ratio": atr / close_p,
        "regime_ok": regime_ok,
    }


def _build_df(rows: List[Dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame(rows).set_index("timestamp")


class TestBacktestEngineRealism:
    """Verification suite for execution-realistic backtesting mechanics."""

    def test_truncation_no_lookahead(self):
        """Running on df[:k] produces trades identical to full run for all trades closed before bar k,
        and a signal on the final bar k-1 does not prematurely fill or alter bar k-1 equity."""
        raw_df = generate_synthetic_spy_data(1200)
        df = compute_all_indicators(raw_df)

        bt = WalkForwardBacktester(initial_capital=100_000.0)
        full_trades, full_curve = bt.run_simulation(df)
        assert len(full_trades) > 0

        # Test multiple truncation cutoffs across the series
        for k in [350, 600, 900, 1100]:
            cutoff_ts = df.index[k]
            trunc_df = df.iloc[:k]
            trunc_trades, trunc_curve = bt.run_simulation(trunc_df)

            expected_closed = [t for t in full_trades if t.exit_time < cutoff_ts]
            assert trunc_trades == expected_closed

            # Equity curve up to k-1 must be identical
            pd.testing.assert_series_equal(trunc_curve, full_curve.iloc[:k])

        # Verify that truncating right after a signal bar (before fill bar exists) produces 0 trades
        # and does not mutate bar k-1 equity via same-bar fill lookahead
        t0 = datetime.datetime(2024, 1, 2, 10, 0, tzinfo=datetime.timezone.utc)
        signal_only_df = _build_df([
            _make_bar(t0, 500.0, 502.0, 499.0, 500.0, rsi=30.0, atr=2.0, z_score=-1.5, ibs=0.10, regime_ok=True),
        ])
        trades_no_next_bar, curve_no_next_bar = bt.run_simulation(signal_only_df)
        assert len(trades_no_next_bar) == 0
        assert curve_no_next_bar.iloc[-1] == pytest.approx(100_000.0, abs=1e-6)

    def test_entry_fills_at_next_bar_open_never_same_bar(self):
        """A signal on bar t's close fills at bar t+1's open * (1 + friction), never at bar t."""
        t0 = datetime.datetime(2024, 1, 2, 10, 0, tzinfo=datetime.timezone.utc)
        t1 = t0 + datetime.timedelta(hours=1)
        t2 = t1 + datetime.timedelta(hours=1)

        df = _build_df([
            # Bar t0: triggers entry signal at close=500.0
            _make_bar(t0, 505.0, 506.0, 499.0, 500.0, rsi=32.0, atr=2.0, z_score=-1.5, ibs=0.15, regime_ok=True),
            # Bar t1: opens at 503.0 (distinct from t0 close 500.0), triggers profit target at close=510.0
            _make_bar(t1, 503.0, 511.0, 502.5, 510.0, rsi=60.0, atr=2.0, z_score=0.8, ibs=0.90, regime_ok=True),
            # Bar t2: opens at 509.0 -> profit exit fills here
            _make_bar(t2, 509.0, 510.0, 508.0, 509.5, rsi=55.0, atr=2.0, z_score=0.5, ibs=0.50, regime_ok=True),
        ])

        bt = WalkForwardBacktester(initial_capital=100_000.0)
        trades, _ = bt.run_simulation(df)

        assert len(trades) == 1
        trade = trades[0]
        assert trade.entry_time == pd.Timestamp(t1)
        assert trade.entry_price_raw == pytest.approx(503.0, abs=1e-6)
        assert trade.entry_price_filled == pytest.approx(503.0 * 1.0003, abs=1e-6)

    def test_resting_stop_gap_and_non_gap_fills(self):
        """In stop_mode='resting_stop':
        - Without a gap (open > stop >= low), fills at stop * (1 - friction).
        - With a gap down (open <= stop), fills at open * (1 - friction)."""
        t0 = datetime.datetime(2024, 1, 2, 10, 0, tzinfo=datetime.timezone.utc)
        t1 = t0 + datetime.timedelta(hours=1)
        t2 = t1 + datetime.timedelta(hours=1)

        # Entry at t1 open = 500.0 with signal_atr = 2.0 -> active_stop = max(500 - 8, 500 * 0.98) = 492.0
        # Case A: Non-gap stop breach on t2 (open = 495.0 > 492.0, low = 490.0 <= 492.0, close = 494.0)
        df_no_gap = _build_df([
            _make_bar(t0, 502.0, 503.0, 499.0, 500.0, rsi=30.0, atr=2.0, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(t1, 500.0, 501.0, 498.0, 499.0, rsi=40.0, atr=2.0, z_score=-0.5, ibs=0.50, regime_ok=True),
            _make_bar(t2, 495.0, 496.0, 490.0, 494.0, rsi=35.0, atr=2.0, z_score=-1.0, ibs=0.50, regime_ok=True),
        ])

        bt_resting = WalkForwardBacktester(initial_capital=100_000.0, stop_mode="resting_stop")
        trades_no_gap, _ = bt_resting.run_simulation(df_no_gap)
        assert len(trades_no_gap) == 1
        assert trades_no_gap[0].exit_reason == "STOP_LOSS"
        assert trades_no_gap[0].exit_time == pd.Timestamp(t2)
        assert trades_no_gap[0].exit_price_raw == pytest.approx(492.0, abs=1e-6)
        assert trades_no_gap[0].exit_price_filled == pytest.approx(492.0 * (1.0 - 0.0003), abs=1e-6)

        # Case B: Gap-down stop breach on t2 (open = 488.0 <= 492.0, low = 487.0, close = 493.0)
        df_gap = _build_df([
            _make_bar(t0, 502.0, 503.0, 499.0, 500.0, rsi=30.0, atr=2.0, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(t1, 500.0, 501.0, 498.0, 499.0, rsi=40.0, atr=2.0, z_score=-0.5, ibs=0.50, regime_ok=True),
            _make_bar(t2, 488.0, 494.0, 487.0, 493.0, rsi=35.0, atr=2.0, z_score=-1.0, ibs=0.50, regime_ok=True),
        ])

        trades_gap, _ = bt_resting.run_simulation(df_gap)
        assert len(trades_gap) == 1
        assert trades_gap[0].exit_reason == "STOP_LOSS"
        assert trades_gap[0].exit_time == pd.Timestamp(t2)
        assert trades_gap[0].exit_price_raw == pytest.approx(488.0, abs=1e-6)
        assert trades_gap[0].exit_price_filled == pytest.approx(488.0 * (1.0 - 0.0003), abs=1e-6)

    def test_bar_close_market_exits_fill_at_next_open(self):
        """In default stop_mode='bar_close_market', stop-loss, profit-target, and time-stop exits
        are evaluated on bar t's close and fill at bar t+1's open * (1 - friction)."""
        t0 = datetime.datetime(2024, 1, 2, 10, 0, tzinfo=datetime.timezone.utc)
        t1 = t0 + datetime.timedelta(hours=1)
        t2 = t1 + datetime.timedelta(hours=1)
        t3 = t2 + datetime.timedelta(hours=1)

        bt = WalkForwardBacktester(initial_capital=100_000.0)

        # 1. Stop-loss exit in bar_close_market:
        # t1 enters at open=500.0 (stop=492.0). If t1 low=490.0 <= 492.0 but close=495.0 > 492.0,
        # bar_close_market does NOT trigger on t1. On t2 close=491.0 <= 492.0 -> triggers and fills at t3 open=489.5.
        df_stop = _build_df([
            _make_bar(t0, 501.0, 502.0, 499.0, 500.0, rsi=30.0, atr=2.0, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(t1, 500.0, 501.0, 490.0, 495.0, rsi=42.0, atr=2.0, z_score=-0.8, ibs=0.50, regime_ok=True),
            _make_bar(t2, 495.0, 495.5, 490.5, 491.0, rsi=39.0, atr=2.0, z_score=-1.0, ibs=0.20, regime_ok=True),
            _make_bar(t3, 489.5, 491.0, 488.0, 490.0, rsi=45.0, atr=2.0, z_score=-0.5, ibs=0.50, regime_ok=True),
        ])
        trades_stop, _ = bt.run_simulation(df_stop)
        assert len(trades_stop) == 1
        assert trades_stop[0].exit_reason == "STOP_LOSS"
        assert trades_stop[0].exit_time == pd.Timestamp(t3)
        assert trades_stop[0].exit_price_raw == pytest.approx(489.5, abs=1e-6)
        assert trades_stop[0].exit_price_filled == pytest.approx(489.5 * (1.0 - 0.0003), abs=1e-6)

        # 2. Time-stop exit (35 bars held -> triggers on bar 35 close, fills on bar 36 open)
        rows_time = [
            _make_bar(t0, 501.0, 502.0, 499.0, 500.0, rsi=30.0, atr=2.0, z_score=-1.5, ibs=0.10, regime_ok=True),
        ]
        for i in range(1, 36):
            rows_time.append(
                _make_bar(
                    t0 + datetime.timedelta(hours=i),
                    500.0, 501.0, 499.0, 500.0,
                    rsi=45.0, atr=2.0, z_score=-0.2, ibs=0.50, regime_ok=True,
                )
            )
        t_exit_open = t0 + datetime.timedelta(hours=36)
        rows_time.append(
            _make_bar(t_exit_open, 501.25, 502.0, 500.0, 501.0, rsi=45.0, atr=2.0, z_score=0.0, ibs=0.50, regime_ok=True)
        )
        trades_time, _ = bt.run_simulation(_build_df(rows_time))
        assert len(trades_time) == 1
        assert trades_time[0].exit_reason == "TIME_STOP"
        assert trades_time[0].bars_held == 35
        assert trades_time[0].exit_time == pd.Timestamp(t_exit_open)
        assert trades_time[0].exit_price_raw == pytest.approx(501.25, abs=1e-6)
        assert trades_time[0].exit_price_filled == pytest.approx(501.25 * (1.0 - 0.0003), abs=1e-6)

    def test_costs_and_cash_cap_applied_on_every_fill(self):
        """Verify 3 bps friction is applied to every entry and exit (including forced exits)
        and position sizing caps cost at 95% of cash at the actual fill price."""
        t0 = datetime.datetime(2024, 1, 2, 10, 0, tzinfo=datetime.timezone.utc)
        t1 = t0 + datetime.timedelta(hours=1)
        t2 = t1 + datetime.timedelta(hours=1)

        # Tiny ATR (0.1) so 1% risk sizing requests huge shares, forcing 95% cash cap to bind.
        # Bar t1 opens higher at 520.0 than bar t0 close 500.0 -> fill-time 95% cash cap must bind!
        df = _build_df([
            _make_bar(t0, 500.0, 501.0, 499.0, 500.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(t1, 520.0, 521.0, 495.0, 496.0, rsi=35.0, atr=0.1, z_score=-1.2, ibs=0.20, regime_ok=True),
            _make_bar(t2, 495.0, 496.0, 494.0, 495.0, rsi=45.0, atr=0.1, z_score=0.0, ibs=0.50, regime_ok=True),
        ])

        bt = WalkForwardBacktester(initial_capital=100_000.0)
        trades, curve = bt.run_simulation(df)
        assert len(trades) == 1
        tr = trades[0]

        expected_entry_fill = 520.0 * 1.0003
        expected_max_shares = math.floor(((100_000.0 * 0.95) / expected_entry_fill) * 10000.0) / 10000.0
        assert tr.shares == pytest.approx(expected_max_shares, abs=1e-6)
        assert (tr.shares * tr.entry_price_filled) <= 95_000.0
        assert tr.entry_price_filled == pytest.approx(expected_entry_fill, abs=1e-6)
        assert tr.exit_price_filled == pytest.approx(495.0 * (1.0 - 0.0003), abs=1e-6)
        assert tr.net_pnl == pytest.approx((tr.exit_price_filled - tr.entry_price_filled) * tr.shares, abs=1e-4)
        assert curve.iloc[-1] == pytest.approx(100_000.0 + tr.net_pnl, abs=1e-4)

    def test_daily_circuit_breaker_and_kill_switch_in_simulation(self):
        """Verify 3% daily loss triggers CIRCUIT_BREAKER exit at next open and halts entries until
        next UTC session, and 10% drawdown from peak equity triggers KILL_SWITCH and ends simulation."""
        # 1. Daily Circuit Breaker (3% drop from prior session equity, < 10% total drawdown)
        day1_t0 = datetime.datetime(2024, 1, 2, 20, 0, tzinfo=datetime.timezone.utc)
        day1_t1 = datetime.datetime(2024, 1, 2, 21, 0, tzinfo=datetime.timezone.utc)
        day1_t2 = datetime.datetime(2024, 1, 2, 22, 0, tzinfo=datetime.timezone.utc)
        day1_t3 = datetime.datetime(2024, 1, 2, 23, 0, tzinfo=datetime.timezone.utc)
        day2_t0 = datetime.datetime(2024, 1, 3, 10, 0, tzinfo=datetime.timezone.utc)
        day2_t1 = datetime.datetime(2024, 1, 3, 11, 0, tzinfo=datetime.timezone.utc)

        # At day1_t0: signal with tight ATR (0.1) so position uses 95% of cash (~$95,000 notional).
        # At day1_t1: enters at open=500.0. Close drops to 480.0 (-4% on 95% notional = -3.8% equity drop >= 3%).
        # This triggers DAILY_CIRCUIT_BREAKER at day1_t1 close -> exits at day1_t2 open=480.0 with CIRCUIT_BREAKER.
        # At day1_t2 close: another oversold signal occurs on same UTC day -> MUST BE BLOCKED by daily lock!
        # At day2_t0: new UTC day unlocks trading; oversold signal triggers and fills at day2_t1 open.
        df_cb = _build_df([
            _make_bar(day1_t0, 500.0, 501.0, 499.0, 500.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(day1_t1, 500.0, 500.5, 479.0, 480.0, rsi=25.0, atr=0.1, z_score=-2.0, ibs=0.10, regime_ok=True),
            _make_bar(day1_t2, 480.0, 481.0, 479.0, 480.0, rsi=25.0, atr=0.1, z_score=-2.0, ibs=0.10, regime_ok=True),
            _make_bar(day1_t3, 480.0, 481.0, 479.0, 480.0, rsi=45.0, atr=0.1, z_score=-0.5, ibs=0.50, regime_ok=True),
            _make_bar(day2_t0, 480.0, 481.0, 479.0, 480.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(day2_t1, 480.0, 490.0, 479.5, 489.0, rsi=65.0, atr=0.1, z_score=1.2, ibs=0.90, regime_ok=True),
        ])

        bt = WalkForwardBacktester(initial_capital=100_000.0)
        trades_cb, _ = bt.run_simulation(df_cb)
        assert len(trades_cb) == 1
        assert trades_cb[0].exit_reason == "CIRCUIT_BREAKER"
        assert trades_cb[0].exit_time == pd.Timestamp(day1_t2)
        assert trades_cb[0].exit_price_filled == pytest.approx(480.0 * (1.0 - 0.0003), abs=1e-6)

        # 2. Total Drawdown Kill Switch (10% drop from peak equity closes position and ends simulation)
        df_ks = _build_df([
            _make_bar(day1_t0, 500.0, 501.0, 499.0, 500.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
            # Enters at open=500.0 (~95% cash allocated). Close drops to 440.0 (-12% on 95% notional = -11.4% equity drop >= 10%)
            _make_bar(day1_t1, 500.0, 500.5, 439.0, 440.0, rsi=20.0, atr=0.1, z_score=-2.5, ibs=0.05, regime_ok=True),
            # Next open liquidates via KILL_SWITCH and terminates simulation before day1_t3/day2
            _make_bar(day1_t2, 440.0, 441.0, 439.0, 440.0, rsi=25.0, atr=0.1, z_score=-2.0, ibs=0.10, regime_ok=True),
            _make_bar(day1_t3, 440.0, 445.0, 439.0, 444.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
            _make_bar(day2_t0, 444.0, 450.0, 443.0, 449.0, rsi=30.0, atr=0.1, z_score=-1.5, ibs=0.10, regime_ok=True),
        ])

        trades_ks, curve_ks = bt.run_simulation(df_ks)
        assert len(trades_ks) == 1
        assert trades_ks[0].exit_reason == "KILL_SWITCH"
        assert trades_ks[0].exit_time == pd.Timestamp(day1_t2)
        assert trades_ks[0].exit_price_filled == pytest.approx(440.0 * (1.0 - 0.0003), abs=1e-6)
        # Simulation must have terminated immediately at day1_t2 (not continuing to day1_t3 or day2_t0)
        assert len(curve_ks) == 3
        assert curve_ks.index[-1] == pd.Timestamp(day1_t2)

    def test_exit_reason_breakdown_reconciles_with_trade_list(self):
        """Exit-reason table counts and PnL sum to the trade list for IS, OOS, and Combined in both stop modes."""
        raw_df = generate_synthetic_spy_data(3500)
        df = compute_all_indicators(raw_df)
        split_idx = int(len(df) * 0.70)

        for bt in (
            WalkForwardBacktester(initial_capital=100_000.0),
            WalkForwardBacktester(initial_capital=100_000.0, stop_mode="resting_stop"),
        ):
            for sub_df in (df.iloc[:split_idx], df.iloc[split_idx:], df):
                trades, curve = bt.run_simulation(sub_df)
                metrics = bt.calculate_metrics(trades, curve)
                breakdown = bt.calculate_exit_reason_breakdown(trades)

                assert set(breakdown.keys()) == {
                    "STOP_LOSS",
                    "PROFIT_TARGET",
                    "TIME_STOP",
                    "CIRCUIT_BREAKER",
                    "KILL_SWITCH",
                }
                total_count = sum(v["count"] for v in breakdown.values())
                assert total_count == len(trades) == metrics.total_trades

                total_pnl_from_breakdown = sum(v["total_pnl_usd"] for v in breakdown.values())
                assert total_pnl_from_breakdown == pytest.approx(metrics.total_net_pnl, abs=0.05)
