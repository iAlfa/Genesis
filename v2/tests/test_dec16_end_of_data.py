"""Characterization tests for DEC-16 (data ending mid-pause or with trigger pending).

Implements DEC-16:
- If data ends during a pause (run S), the engine completes without error,
  recording observed equity and drawdown, with days_in_pause < pause_days.
- If data ends with a trigger pending at close (run T), the engine completes
  without error, recording observed equity and drawdown >= K, with kill_active
  False and days_in_pause 0 on the final row (entry would be on the unobserved next open).
- Both short runs satisfy prefix invariance with the full run (check_exact=True).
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


def test_data_ends_mid_pause():
    """Verify DEC-16: when data ends mid-pause, run S executes without raising,
    has 3 rows and 21 columns, reports observed pause state on rows 1 and 2,
    matches hand-written expected values, has days_in_pause < pause_days (3),
    and exactly matches the first 3 rows of the full run (prefix invariance).
    """
    dates = pd.bdate_range("2002-07-31", periods=8).strftime("%Y-%m-%d").tolist()
    opens = [100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4]
    closes = [100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4, 86.4]

    spy_full = _make_synthetic_adj_df(dates, opens, closes)
    shy_full = _make_synthetic_adj_df(dates, [100.0] * 8, [100.0] * 8)
    target_w_full = pd.Series(1.0, index=dates)

    full_run = run_portfolio_engine(
        spy_full,
        shy_full,
        target_w_full,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Run S (short): first 4 dates only (dates[0] prior signal, dates[1..3] ledger rows 0..2)
    dates_s = dates[:4]
    spy_s = _make_synthetic_adj_df(dates_s, opens[:4], closes[:4])
    shy_s = _make_synthetic_adj_df(dates_s, [100.0] * 4, [100.0] * 4)
    target_w_s = target_w_full.loc[dates_s]

    run_s = run_portfolio_engine(
        spy_s,
        shy_s,
        target_w_s,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Run S does not raise; ledger has 3 rows and 21 columns
    assert len(run_s) == 3
    assert len(run_s.columns) == 21

    # Row 1: kill_active True, days_in_pause 1; Row 2: kill_active True, days_in_pause 2
    assert bool(run_s.iloc[1]["kill_active"]) is True
    assert int(run_s.iloc[1]["days_in_pause"]) == 1
    assert bool(run_s.iloc[2]["kill_active"]) is True
    assert int(run_s.iloc[2]["days_in_pause"]) == 2

    # Hand-written constants on row 2:
    # 100% SPY on Day 1 (row 0) drops 10% (100 -> 90), producing close_equity = 90/100 = 0.90.
    # Rows 1 and 2 hold 100% SHY flat at 100 with zero cost, so equity remains 0.90.
    # Peak is 1.0, so drawdown is (1.0 - 0.90) / 1.0 = 0.10. Headline peak never resets = 1.0.
    expected_close_equity = 0.90
    expected_op_peak = 1.0
    expected_op_drawdown = 0.10
    expected_headline_peak = 1.0

    assert pytest.approx(run_s.iloc[2]["close_equity"], rel=1e-12) == expected_close_equity
    assert pytest.approx(run_s.iloc[2]["operational_peak"], rel=1e-12) == expected_op_peak
    assert pytest.approx(run_s.iloc[2]["operational_drawdown"], rel=1e-12) == expected_op_drawdown
    assert pytest.approx(run_s.iloc[2]["headline_peak"], rel=1e-12) == expected_headline_peak

    # Last row days_in_pause (2) is less than pause_days (3): data-ends-mid-pause condition
    assert int(run_s.iloc[2]["days_in_pause"]) < 3

    # Prefix invariance: Run S matches exactly the first 3 rows of full run
    pd.testing.assert_frame_equal(run_s, full_run.iloc[:3], check_exact=True)


def test_data_ends_with_trigger_pending():
    """Verify DEC-16: when data ends with a trigger pending at close, run T executes
    without raising, has 1 row and 21 columns, records observed drop and drawdown >= K,
    leaves kill_active False and days_in_pause 0 on row 0, and satisfies prefix invariance.
    """
    dates = pd.bdate_range("2002-07-31", periods=8).strftime("%Y-%m-%d").tolist()
    opens = [100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4]
    closes = [100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4, 86.4]

    spy_full = _make_synthetic_adj_df(dates, opens, closes)
    shy_full = _make_synthetic_adj_df(dates, [100.0] * 8, [100.0] * 8)
    target_w_full = pd.Series(1.0, index=dates)

    full_run = run_portfolio_engine(
        spy_full,
        shy_full,
        target_w_full,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Run T (tiny): first 2 dates only (dates[0] prior signal, dates[1] single ledger row)
    dates_t = dates[:2]
    spy_t = _make_synthetic_adj_df(dates_t, opens[:2], closes[:2])
    shy_t = _make_synthetic_adj_df(dates_t, [100.0] * 2, [100.0] * 2)
    target_w_t = target_w_full.loc[dates_t]

    run_t = run_portfolio_engine(
        spy_t,
        shy_t,
        target_w_t,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Run T does not raise; ledger has 1 row and 21 columns
    assert len(run_t) == 1
    assert len(run_t.columns) == 21

    # Hand-written expected constants on row 0:
    # 100% SPY drops from 100 to 90 -> close equity = 0.90
    # Operational drawdown = (1.0 - 0.90) / 1.0 = 0.10 >= K=0.08 -> trigger fires at close.
    # Since trigger fires at close, kill_active is False and days_in_pause is 0 on today's row.
    # The forced entry would be on the next open, which is outside the data.
    expected_close_equity = 0.90
    expected_op_drawdown = 0.10

    assert pytest.approx(run_t.iloc[0]["close_equity"], rel=1e-12) == expected_close_equity
    assert pytest.approx(run_t.iloc[0]["operational_drawdown"], rel=1e-12) == expected_op_drawdown
    assert bool(run_t.iloc[0]["kill_active"]) is False
    assert int(run_t.iloc[0]["days_in_pause"]) == 0

    # Prefix invariance: Run T matches exactly the first row of full run
    pd.testing.assert_frame_equal(run_t, full_run.iloc[:1], check_exact=True)

    # The same trigger is real: on full run row 1, kill switch entered pause
    assert bool(full_run.iloc[1]["kill_active"]) is True
