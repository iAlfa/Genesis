"""T5 unit tests for Building Block B4 kill-switch default pause and net-of-cost trigger.

Two tests:
1. test_default_pause_days_is_21: Verifies KillSwitchPolicy default pause_days is 21
   by comparing against KillSwitchPolicy(0.08, pause_days=21) with check_exact=True,
   and verifying kill_active is True on rows 1..21 and False on row 22.
2. test_trigger_uses_net_of_cost_drawdown: Verifies the kill switch triggers on net
   close equity after costs rather than gross equity when gross drawdown (7.99%) is
   below K=8% but 3 bps transaction cost pushes net drawdown (8.017603%) over K=8%.
"""

from __future__ import annotations

import pandas as pd
import pytest

from v2.kill_switch import KillSwitchPolicy
from v2.portfolio_engine import run_portfolio_engine


def _make_synthetic_adj_df(
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    """Create a valid adjusted OHLCV DataFrame from synthetic open and close lists."""
    highs = [max(o, c) * 1.005 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.995 for o, c in zip(opens, closes)]
    volumes = [1000000 for _ in dates]
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


def test_default_pause_days_is_21():
    """Verify KillSwitchPolicy defaults to pause_days=21 by running the back-to-back
    stacking scenario with default pause_days and explicit pause_days=21.
    """
    dates = pd.bdate_range("2002-07-31", periods=26).strftime("%Y-%m-%d").tolist()
    # Index 0 is 2002-07-31 (prior signal date).
    # Ledger row 0 (dates[1]): SPY drops 8% (100 -> 92) -> triggers Pause 1
    # Ledger rows 1..21 (dates[2..22]): 21 pause days in SHY, SPY flat at 92
    # Ledger row 22 (dates[23], Resume Day): SPY drops another 8% (92 -> 84.64) -> triggers Pause 2
    # Ledger row 23 (dates[24], Pause 2 Day 1): moves to 100% SHY
    opens = [100.0, 100.0] + [92.0] * 21 + [92.0, 84.64, 84.64]
    closes = [100.0, 92.0] + [92.0] * 21 + [84.64, 84.64, 84.64]
    assert len(dates) == len(opens) == len(closes)
    spy_df = _make_synthetic_adj_df(dates, opens, closes)
    shy_df = _make_synthetic_adj_df(dates, [100.0] * len(dates), [100.0] * len(dates))
    target_w = pd.Series(1.0, index=dates)

    ledger_default = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date=dates[1],
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08),
    )
    ledger_explicit = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date=dates[1],
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=21),
    )

    pd.testing.assert_frame_equal(ledger_default, ledger_explicit, check_exact=True)
    assert ledger_default.iloc[1:22]["kill_active"].all()
    assert bool(ledger_default.iloc[22]["kill_active"]) is False


def test_trigger_uses_net_of_cost_drawdown():
    """Verify that kill-switch trigger evaluates net-of-cost drawdown rather than gross:
    SPY drops 7.99% gross on Day 1 (100 -> 92.01). With 3 bps entry cost (cost_rate=0.0003),
    net close equity is 0.9997 * 0.9201 = 0.91982397, producing 8.017603% net drawdown
    which exceeds K=8% and triggers the kill switch for Day 2.
    Under zero cost (cost_rate=0.0), drawdown is exactly 7.99% < 8%, so no trigger occurs.
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05"]
    spy_df = _make_synthetic_adj_df(
        dates,
        [100.0, 100.0, 92.01, 92.01],
        [100.0, 92.01, 92.01, 92.01],
    )
    shy_df = _make_synthetic_adj_df(dates, [100.0] * 4, [100.0] * 4)
    target_w = pd.Series(1.0, index=dates)

    # Run A: with 3 bps cost rate
    led_a = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0003,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Hand-written expected constants:
    # Day 1 open equity after 3 bps entry cost = 1.0 * (1 - 0.0003) = 0.9997
    # Intraday SPY drop = 92.01 / 100.0 = 0.9201
    # Day 1 net close equity = 0.9997 * 0.9201 = 0.9201 - 0.00027603 = 0.91982397
    # Day 1 net operational drawdown = (1.0 - 0.91982397) / 1.0 = 0.08017603
    expected_close_equity = 0.91982397
    expected_drawdown = 0.08017603

    assert pytest.approx(led_a.iloc[0]["close_equity"], rel=1e-12) == expected_close_equity
    assert pytest.approx(led_a.iloc[0]["operational_drawdown"], rel=1e-12) == expected_drawdown
    assert bool(led_a.iloc[1]["kill_active"]) is True

    # Run B (control): zero cost rate
    led_b = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Under zero cost, drawdown is 7.99% < 8%, so kill_active is False on every row
    assert not led_b["kill_active"].any()
