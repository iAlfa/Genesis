"""Session 2 unit tests for Building Block B4: Kill switch (`v2/kill_switch.py`)
and stress-run hooks (`fill_delay=2`, `cost_rate=0.0006`) in `v2/portfolio_engine.py`.

All tests use synthetic, hand-checkable data only. No real data files are read or used.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from v2.kill_switch import (
    KILL_SWITCH_EPS,
    KillSwitchPolicy,
    PassThroughPolicy,
)
from v2.portfolio_engine import run_portfolio_engine
from v2.vol_signal import compute_vol_target_weights


# ---------------------------------------------------------------------------
# Helpers for synthetic fixtures and deliberate sabotage control
# ---------------------------------------------------------------------------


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


class _SabotagedPeekingKillSwitchPolicy(KillSwitchPolicy):
    """Deliberately sabotaged policy that decides at close `half - 1` by peeking one day
    ahead at close `half` via a side channel of the honest close equity path.
    """

    def __init__(
        self,
        drawdown_threshold: float,
        *,
        peek_at_date: str,
        next_date: str,
        honest_close_equities: dict[str, float],
        pause_days: int = 21,
        initial_peak: float = 1.0,
    ) -> None:
        super().__init__(
            drawdown_threshold,
            pause_days=pause_days,
            initial_peak=initial_peak,
        )
        self._peek_at_date = peek_at_date
        self._next_date = next_date
        self._honest_close_equities = honest_close_equities

    def on_close(
        self,
        date: str,
        close_equity: float,
        fill_delay: int = 1,
    ) -> dict[str, Any]:
        # SABOTAGE: At close `half - 1` (`_peek_at_date`), substitute close `half`'s
        # equity (`_next_date`) when evaluating the trigger decision.
        effective_equity = (
            float(self._honest_close_equities[self._next_date])
            if date == self._peek_at_date
            else float(close_equity)
        )
        return super().on_close(date, effective_equity, fill_delay=fill_delay)


# ---------------------------------------------------------------------------
# Test 1: Trigger at exactly K and just below K
# ---------------------------------------------------------------------------


def test_kill_switch_trigger_at_exact_k_and_just_below():
    """Verify the kill switch triggers at an exact K drawdown (with 1e-12 guard)
    and does NOT trigger just below K.
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05"]
    k_thresh = 0.08

    # Confirm IEEE-754 floating-point representation of (1.0 - 0.92) / 1.0 is slightly < 0.08
    # so the 1e-12 guard (ASSUMPTION 1) is required for an exact 8% drop from 1.0 to 0.92.
    raw_fp_dd = (1.0 - 0.92) / 1.0
    assert raw_fp_dd < k_thresh
    assert raw_fp_dd >= k_thresh - KILL_SWITCH_EPS

    # Path A (exact K = 8% drop on Day 2 close): 100 -> 100 -> 92.0 -> 92.0
    spy_exact = _make_synthetic_adj_df(
        dates, [100.0, 100.0, 100.0, 92.0], [100.0, 100.0, 92.0, 92.0]
    )
    # Path B (just below K = 7.999% drop on Day 2 close): 100 -> 100 -> 92.001 -> 92.001
    spy_below = _make_synthetic_adj_df(
        dates, [100.0, 100.0, 100.0, 92.001], [100.0, 100.0, 92.001, 92.001]
    )
    shy_df = _make_synthetic_adj_df(dates, [100.0] * 4, [100.0] * 4)
    target_w = pd.Series([1.0, 1.0, 1.0, 1.0], index=dates)

    led_exact = run_portfolio_engine(
        spy_exact,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        kill_switch_policy=KillSwitchPolicy(k_thresh, pause_days=21),
    )
    led_below = run_portfolio_engine(
        spy_below,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        kill_switch_policy=KillSwitchPolicy(k_thresh, pause_days=21),
    )

    # Exact K triggers at 2002-08-02 close -> moves to 100% SHY at 2002-08-05 open
    assert pytest.approx(led_exact.loc["2002-08-02", "operational_drawdown"], rel=1e-12) == 0.08
    assert bool(led_exact.loc["2002-08-05", "kill_active"]) is True
    assert bool(led_exact.loc["2002-08-05", "forced_trade"]) is True
    assert bool(led_exact.loc["2002-08-05", "traded"]) is True
    assert led_exact.loc["2002-08-05", "target_spy_weight"] == 0.0
    assert led_exact.loc["2002-08-05", "open_post_spy_weight"] == 0.0
    assert led_exact.loc["2002-08-05", "open_post_shy_weight"] == 1.0
    assert led_exact.loc["2002-08-05", "days_in_pause"] == 1

    # Just below K does NOT trigger
    assert led_below.loc["2002-08-02", "operational_drawdown"] < k_thresh - KILL_SWITCH_EPS
    assert bool(led_below.loc["2002-08-05", "kill_active"]) is False
    assert bool(led_below.loc["2002-08-05", "forced_trade"]) is False
    assert bool(led_below.loc["2002-08-05", "traded"]) is False
    assert led_below.loc["2002-08-05", "target_spy_weight"] == 1.0
    assert led_below.loc["2002-08-05", "open_post_spy_weight"] == 1.0
    assert led_below.loc["2002-08-05", "days_in_pause"] == 0


# ---------------------------------------------------------------------------
# Test 2: Forced trade when drifted weight is already within 5 pp
# ---------------------------------------------------------------------------


def test_kill_switch_forced_trade_within_5pp_buffer():
    """Verify the kill-switch entry into 100% SHY bypasses the 5 pp buffer (D4)
    even when the drifted SPY weight at the open is already <= 5 pp.
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    # Day 1 enters at 3% SPY / 97% SHY (already within 5 pp of 0% SPY).
    # Intraday drop on Day 1 pushes total net equity down by > 8% (K = 0.08).
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 80.0], [100.0, 80.0, 80.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 91.0], [100.0, 91.0, 91.0])
    # Volatility signal wants 0.0 SPY on 2002-08-01 close, which without kill switch
    # would NOT trade because drifted SPY weight (~2.65%) is within 5 pp of 0.0.
    target_w = pd.Series([0.03, 0.0, 0.0], index=dates)

    led_no_ks = run_portfolio_engine(
        spy_df, shy_df, target_w, start_date="2002-08-01", cost_rate=0.0003
    )
    led_with_ks = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0003,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=21),
    )

    drifted_w = led_with_ks.loc["2002-08-02", "drifted_open_spy_weight"]
    assert 0.0 < drifted_w <= 0.05

    # Without kill switch: drift <= 5 pp does not trade
    assert bool(led_no_ks.loc["2002-08-02", "traded"]) is False
    assert led_no_ks.loc["2002-08-02", "trade_cost"] == 0.0
    assert pytest.approx(led_no_ks.loc["2002-08-02", "open_post_spy_weight"]) == drifted_w

    # With kill switch: forced_trade=True bypasses the 5 pp buffer and trades to 0.0 SPY
    d2 = led_with_ks.loc["2002-08-02"]
    assert bool(d2["kill_active"]) is True
    assert bool(d2["forced_trade"]) is True
    assert bool(d2["traded"]) is True
    assert d2["open_post_spy_weight"] == 0.0
    assert d2["open_post_shy_weight"] == 1.0
    expected_cost = 2.0 * 0.0003 * drifted_w * d2["open_pre_equity"]
    assert pytest.approx(d2["trade_cost"], rel=1e-12) == expected_cost


# ---------------------------------------------------------------------------
# Test 3: Pause length under fill delay 1 and fill delay 2 (D10, CL-1)
# ---------------------------------------------------------------------------


def test_kill_switch_pause_length_delay1_and_delay2_cl1():
    """Verify the pause lasts exactly 21 held closes in 100% SHY under both fill_delay=1
    (days t+1..t+21, resume at open t+22) and fill_delay=2 (day t+1 still risk-on,
    days t+2..t+22 held in SHY per CL-1, resume at open t+23).
    """
    dates = pd.bdate_range("2002-07-29", periods=30).strftime("%Y-%m-%d").tolist()
    # Start date is index 2 ('2002-07-31' is index 2; use '2002-08-01' at index 3)
    start_date = "2002-08-01"
    # On 2002-08-01 (ledger row 0, t=0), SPY drops 15% intraday (100 -> 85),
    # producing 0.60 x 15% = 9% portfolio drawdown, triggering K=8%
    opens = [100.0] * 3 + [100.0] + [85.0] * (len(dates) - 4)
    closes = [100.0] * 3 + [85.0] + [85.0] * (len(dates) - 4)
    spy_df = _make_synthetic_adj_df(dates, opens, closes)
    shy_df = _make_synthetic_adj_df(dates, [100.0] * len(dates), [100.0] * len(dates))
    target_w = pd.Series(0.60, index=dates)

    # --- Fill Delay 1 ---
    led_d1 = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=21),
    )
    assert pytest.approx(led_d1.iloc[0]["operational_drawdown"], rel=1e-9) == 0.09
    assert led_d1.iloc[0]["operational_drawdown"] >= 0.08 - 1e-12
    # Row 0 (t=0): trigger close, still risk-on
    assert bool(led_d1.iloc[0]["kill_active"]) is False
    assert led_d1.iloc[0]["days_in_pause"] == 0
    assert led_d1.iloc[0]["open_post_spy_weight"] == 0.60

    # Rows 1..21 (t+1..t+21): 21 days held in 100% SHY
    assert list(led_d1.iloc[1:22]["days_in_pause"]) == list(range(1, 22))
    assert led_d1.iloc[1:22]["kill_active"].all()
    assert (led_d1.iloc[1:22]["open_post_spy_weight"] == 0.0).all()
    assert bool(led_d1.iloc[1]["forced_trade"]) is True
    assert not led_d1.iloc[2:22]["forced_trade"].any()

    # Row 22 (t+22): resumes volatility rule at open t+22
    assert bool(led_d1.iloc[22]["kill_active"]) is False
    assert led_d1.iloc[22]["days_in_pause"] == 0
    assert bool(led_d1.iloc[22]["forced_trade"]) is False
    assert pytest.approx(led_d1.iloc[22]["open_post_spy_weight"], rel=1e-12) == 0.60

    # --- Fill Delay 2 (CL-1) ---
    led_d2 = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=2,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=21),
    )
    assert pytest.approx(led_d2.iloc[0]["operational_drawdown"], rel=1e-9) == 0.09
    assert led_d2.iloc[0]["operational_drawdown"] >= 0.08 - 1e-12
    # Row 0 (t=0): trigger close
    assert bool(led_d2.iloc[0]["kill_active"]) is False
    assert led_d2.iloc[0]["days_in_pause"] == 0
    # Row 1 (t+1): in-flight day, still risk-on (CL-1: does not count as pause day)
    assert bool(led_d2.iloc[1]["kill_active"]) is False
    assert led_d2.iloc[1]["days_in_pause"] == 0
    assert bool(led_d2.iloc[1]["forced_trade"]) is False
    assert pytest.approx(led_d2.iloc[1]["open_post_spy_weight"], rel=1e-12) == 51.0 / 91.0
    assert bool(led_d2.iloc[1]["traded"]) is False

    # Rows 2..22 (t+2..t+22): 21 days actually held in 100% SHY
    assert list(led_d2.iloc[2:23]["days_in_pause"]) == list(range(1, 22))
    assert led_d2.iloc[2:23]["kill_active"].all()
    assert (led_d2.iloc[2:23]["open_post_spy_weight"] == 0.0).all()
    assert bool(led_d2.iloc[2]["forced_trade"]) is True
    assert not led_d2.iloc[3:23]["forced_trade"].any()

    # Row 23 (t+23): resumes volatility rule at open t+23
    assert bool(led_d2.iloc[23]["kill_active"]) is False
    assert led_d2.iloc[23]["days_in_pause"] == 0
    assert bool(led_d2.iloc[23]["forced_trade"]) is False
    assert pytest.approx(led_d2.iloc[23]["open_post_spy_weight"], rel=1e-12) == 0.60


# ---------------------------------------------------------------------------
# Test 4: Resume + peak reset (no re-trigger when below old peak > K but above reset*(1-K))
# ---------------------------------------------------------------------------


def test_kill_switch_resume_and_operational_peak_reset_no_false_retrigger():
    """Verify Q3 and D2: Pause Day 21 shows the pre-reset operational peak; the reset
    first appears on the resume day as max(V_pause_end, V_resume_close); and a resume-day
    equity more than K below the old peak but within K of the reset peak does NOT re-trigger.
    """
    dates = pd.bdate_range("2002-07-31", periods=8).strftime("%Y-%m-%d").tolist()
    # Using pause_days=3 for a compact hand-checkable table:
    # Row 0 (2002-08-01, t=0): 100% SPY drops 10% (100 -> 90), V=0.90, op_dd=10% >= K=8% -> triggers
    # Rows 1, 2, 3 (Pause Days 1, 2, 3): held in 100% SHY at V=0.90; pre-reset op_peak = 1.0
    # Row 4 (Resume Day): resumes 100% SPY at open (90.0), closes at 86.4 (-4% from 90.0):
    #   V_resume = 0.864, which is 13.6% below old peak 1.0 (> 8%), but only 4.0% below
    #   reset peak 0.90 (< 8%), so must NOT re-trigger on Row 5!
    opens = [100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4]
    closes = [100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4, 86.4]
    spy_df = _make_synthetic_adj_df(dates, opens, closes)
    shy_df = _make_synthetic_adj_df(dates, [100.0] * len(dates), [100.0] * len(dates))
    target_w = pd.Series(1.0, index=dates)

    ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Pause Day 3 (last pause day, iloc[3]): still shows pre-reset operational_peak == 1.0 (Q3)
    last_pause_row = ledger.iloc[3]
    assert bool(last_pause_row["kill_active"]) is True
    assert last_pause_row["days_in_pause"] == 3
    assert pytest.approx(last_pause_row["operational_peak"], rel=1e-12) == 1.0
    assert pytest.approx(last_pause_row["operational_drawdown"], rel=1e-12) == 0.10
    assert pytest.approx(last_pause_row["headline_peak"], rel=1e-12) == 1.0

    # Resume Day (iloc[4]): operational_peak resets to max(0.90, 0.864) = 0.90; op_dd = 0.04 < 0.08
    resume_row = ledger.iloc[4]
    assert bool(resume_row["kill_active"]) is False
    assert resume_row["days_in_pause"] == 0
    assert pytest.approx(resume_row["close_equity"], rel=1e-12) == 0.864
    assert pytest.approx(resume_row["operational_peak"], rel=1e-12) == 0.90
    assert pytest.approx(resume_row["operational_drawdown"], rel=1e-12) == 0.04
    assert pytest.approx(resume_row["headline_peak"], rel=1e-12) == 1.0

    # Day after Resume Day (iloc[5]): no false re-trigger!
    next_row = ledger.iloc[5]
    assert bool(next_row["kill_active"]) is False
    assert next_row["days_in_pause"] == 0
    assert pytest.approx(next_row["open_post_spy_weight"], rel=1e-12) == 1.0


# ---------------------------------------------------------------------------
# Test 5: Stacking per D15 with headline drawdown computable from the ledger
# ---------------------------------------------------------------------------


def test_kill_switch_back_to_back_stacking_d15_headline_vs_operational_peak():
    """Verify D15: back-to-back K=8% triggers separated by a 21-day pause reset the
    operational peak at resume while headline_peak never resets, stacking headline
    drawdown to 1 - 0.92^2 = 15.36% (> 10%).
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

    ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date=dates[1],
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=21),
    )

    # Row 22 (Resume Day): second 8% drop from reset peak 0.92 -> V = 0.8464
    r_resume = ledger.iloc[22]
    assert pytest.approx(r_resume["close_equity"], rel=1e-12) == 0.92 * 0.92
    assert pytest.approx(r_resume["operational_peak"], rel=1e-12) == 0.92
    assert pytest.approx(r_resume["operational_drawdown"], rel=1e-12) == 0.08
    assert pytest.approx(r_resume["headline_peak"], rel=1e-12) == 1.0

    # Headline drawdown computed directly from ledger columns stacks past 10% to 15.36%
    headline_dd_series = (ledger["headline_peak"] - ledger["close_equity"]) / ledger["headline_peak"]
    assert pytest.approx(headline_dd_series.iloc[22], rel=1e-12) == 1.0 - (0.92 ** 2)
    assert headline_dd_series.iloc[22] > 0.10

    # Row 23 enters second pause
    assert bool(ledger.iloc[23]["kill_active"]) is True
    assert bool(ledger.iloc[23]["forced_trade"]) is True
    assert ledger.iloc[23]["days_in_pause"] == 1
    assert ledger.iloc[23]["open_post_spy_weight"] == 0.0


# ---------------------------------------------------------------------------
# Test 6: Delay-2 fill timing and overnight accounting on a hand-checkable path
# ---------------------------------------------------------------------------


def test_delay2_fill_timing_and_overnight_accounting_hand_checkable():
    """Verify fill_delay=2 uses spy_dates[d_idx - 2] for signal lookup while keeping
    spy_dates[d_idx - 1] for overnight return scaling, and verify the signal_date column
    for both fill_delay=1 and fill_delay=2.
    """
    dates = [
        "2002-07-30",  # d_idx = 0
        "2002-07-31",  # d_idx = 1
        "2002-08-01",  # d_idx = 2 (first_trade_idx)
        "2002-08-02",  # d_idx = 3
        "2002-08-05",  # d_idx = 4
    ]
    spy_df = _make_synthetic_adj_df(
        dates=dates,
        opens=[100.0, 100.0, 100.0, 104.04, 110.0],
        closes=[100.0, 100.0, 102.0, 109.242, 110.0],
    )
    shy_df = _make_synthetic_adj_df(
        dates=dates,
        opens=[100.0, 100.0, 100.0, 100.0, 101.0],
        closes=[100.0, 100.0, 100.0, 101.0, 101.0],
    )
    # Distinct weights on each date so any wrong-day lookup is immediately caught
    target_w = pd.Series([0.50, 0.80, 0.25, 0.60, 0.90], index=dates)

    led_d1 = run_portfolio_engine(
        spy_df, shy_df, target_w, start_date="2002-08-01", cost_rate=0.0003, fill_delay=1
    )
    led_d2 = run_portfolio_engine(
        spy_df, shy_df, target_w, start_date="2002-08-01", cost_rate=0.0003, fill_delay=2
    )

    # Assert signal_date equals spy_dates[d_idx - fill_delay] for both delay 1 and delay 2
    assert list(led_d1["signal_date"]) == [dates[i - 1] for i in range(2, 5)]
    assert list(led_d2["signal_date"]) == [dates[i - 2] for i in range(2, 5)]

    # Under fill_delay=2:
    # - On 2002-08-01 (d_idx=2), signal comes from 2002-07-30 (0.50)
    # - On 2002-08-02 (d_idx=3), signal comes from 2002-07-31 (0.80), while overnight
    #   scaling from 2002-08-01 close (102.0) to 2002-08-02 open (104.04) is +2%!
    assert pytest.approx(led_d2.loc["2002-08-01", "target_spy_weight"], rel=1e-12) == 0.50
    assert pytest.approx(led_d2.loc["2002-08-02", "target_spy_weight"], rel=1e-12) == 0.80
    assert pytest.approx(led_d2.loc["2002-08-05", "target_spy_weight"], rel=1e-12) == 0.25

    # Hand-check 2002-08-02 overnight & close equity under fill_delay=2:
    # Day 1 close: SPY val = 0.49985 * (102/100) = 0.509847, SHY val = 0.49985
    # Day 2 overnight uses 2002-08-01 close (102.0 -> 104.04, ratio 1.02), NOT 2002-07-31 close (100.0)!
    expected_open_pre_d2 = 0.509847 * (104.04 / 102.0) + 0.49985
    assert pytest.approx(led_d2.loc["2002-08-02", "open_pre_equity"], rel=1e-12) == expected_open_pre_d2


# ---------------------------------------------------------------------------
# Test 7: 6 bps with kill-switch trades and fill_delay=2 (including Q2 resume buffer)
# ---------------------------------------------------------------------------


def test_kill_switch_with_6bps_costs_and_delay2():
    """Verify 6 bps costs with KillSwitchPolicy and fill_delay=2 on:
    (a) a path where the resume target weight is > 5 pp (0.60), so a resume trade occurs
        with forced_trade=False and pays 6 bps per side on both ETFs; and
    (b) a second path where the resume target weight is <= 5 pp (0.04), so no trade occurs
        at the resume open (Q2: only entry into 100% SHY is a forced trade).
    """
    dates = pd.bdate_range("2002-07-29", periods=10).strftime("%Y-%m-%d").tolist()
    start_date = "2002-08-01"  # dates[3]
    # On dates[3] (ledger row 0), SPY drops 15% intraday (100 -> 85) with 60% weight -> -9% > K=8%
    opens = [100.0, 100.0, 100.0, 100.0] + [85.0] * 6
    closes = [100.0, 100.0, 100.0, 85.0] + [85.0] * 6
    spy_df = _make_synthetic_adj_df(dates, opens, closes)
    shy_df = _make_synthetic_adj_df(dates, [100.0] * 10, [100.0] * 10)

    # --- Case A: Resume target = 0.60 (> 5 pp) with pause_days=3, fill_delay=2 ---
    # Row 0 (dates[3]): trigger close (6 bps Day 1 entry cost = 0.0006)
    # Row 1 (dates[4]): in-flight day
    # Rows 2, 3, 4 (dates[5, 6, 7]): Pause Days 1, 2, 3 (Row 2 pays 6 bps forced exit on 0.60 SPY)
    # Row 5 (dates[8]): Resume Day, signal from dates[6] = 0.60 > 0.05 -> trades, pays 6 bps!
    w_above = pd.Series(0.60, index=dates)
    led_6bps = run_portfolio_engine(
        spy_df,
        shy_df,
        w_above,
        start_date=start_date,
        cost_rate=0.0006,
        fill_delay=2,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )
    led_3bps = run_portfolio_engine(
        spy_df,
        shy_df,
        w_above,
        start_date=start_date,
        cost_rate=0.0003,
        fill_delay=2,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )

    # Day 1 entry cost (row 0)
    assert pytest.approx(led_6bps.iloc[0]["trade_cost"], rel=1e-12) == 0.0006
    # Pause Day 1 forced exit cost (row 2)
    r_exit_6 = led_6bps.iloc[2]
    assert bool(r_exit_6["kill_active"]) is True
    assert bool(r_exit_6["forced_trade"]) is True
    assert bool(r_exit_6["traded"]) is True
    expected_exit_cost_6 = 2.0 * 0.0006 * r_exit_6["drifted_open_spy_weight"] * r_exit_6["open_pre_equity"]
    assert pytest.approx(r_exit_6["trade_cost"], rel=1e-12) == expected_exit_cost_6
    # Pause Days 2 and 3 (rows 3, 4): zero trade cost
    assert (led_6bps.iloc[3:5]["trade_cost"] == 0.0).all()
    # Resume Day (row 5): forced_trade is False, but target 0.60 > 0.05 so it trades and pays 6 bps
    r_res_6 = led_6bps.iloc[5]
    r_res_3 = led_3bps.iloc[5]
    assert bool(r_res_6["kill_active"]) is False
    assert bool(r_res_6["forced_trade"]) is False
    assert bool(r_res_6["traded"]) is True
    expected_res_cost_6 = 2.0 * 0.0006 * 0.60 * r_res_6["open_pre_equity"]
    assert pytest.approx(r_res_6["trade_cost"], rel=1e-12) == expected_res_cost_6
    assert (
        pytest.approx(
            (r_res_6["trade_cost"] / r_res_6["open_pre_equity"])
            / (r_res_3["trade_cost"] / r_res_3["open_pre_equity"]),
            rel=1e-12,
        )
        == 2.0
    )

    # --- Case B: Resume target = 0.04 (<= 5 pp of 0) -> no trade on Resume Day (Q2) ---
    w_within_5pp = pd.Series(0.60, index=dates)
    # Signal for Resume Day (row 5, dates[8]) under fill_delay=2 comes from dates[6]
    w_within_5pp.loc[dates[6]] = 0.04
    led_no_res_trade = run_portfolio_engine(
        spy_df,
        shy_df,
        w_within_5pp,
        start_date=start_date,
        cost_rate=0.0006,
        fill_delay=2,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=3),
    )
    r_no_trade = led_no_res_trade.iloc[5]
    assert bool(r_no_trade["kill_active"]) is False
    assert bool(r_no_trade["forced_trade"]) is False
    assert pytest.approx(r_no_trade["target_spy_weight"], rel=1e-12) == 0.04
    assert bool(r_no_trade["traded"]) is False
    assert r_no_trade["trade_cost"] == 0.0
    assert r_no_trade["open_post_spy_weight"] == 0.0


# ---------------------------------------------------------------------------
# Test 8: PassThroughPolicy equals no policy (Q1)
# ---------------------------------------------------------------------------


def test_passthrough_policy_equals_no_policy_exact():
    """Verify Q1: With kill_switch_policy=None the ledger has the exact 15 Session 1 columns;
    with PassThroughPolicy() the first 15 columns match with check_exact=True and the 6 extra
    columns track close_equity with all kill/forced/pause flags False/0.
    """
    dates = pd.bdate_range("2002-07-25", periods=15).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(7)
    spy_closes = 100.0 * np.cumprod(1.0 + rng.normal(0.0, 0.015, size=len(dates)))
    spy_opens = np.concatenate([[100.0], spy_closes[:-1] * 1.001])
    shy_closes = 100.0 * np.cumprod(np.full(len(dates), 1.0001))
    shy_opens = np.concatenate([[100.0], shy_closes[:-1]])

    spy_df = _make_synthetic_adj_df(dates, spy_opens.tolist(), spy_closes.tolist())
    shy_df = _make_synthetic_adj_df(dates, shy_opens.tolist(), shy_closes.tolist())
    target_w = pd.Series(np.linspace(0.30, 0.80, len(dates)), index=dates)

    led_none = run_portfolio_engine(spy_df, shy_df, target_w, start_date="2002-08-01")
    led_pt = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        kill_switch_policy=PassThroughPolicy(),
    )

    assert len(led_none.columns) == 15
    assert len(led_pt.columns) == 21
    assert list(led_pt.columns[:15]) == list(led_none.columns)

    # Compare the 15 original columns with check_exact=True
    pd.testing.assert_frame_equal(led_pt[led_none.columns], led_none, check_exact=True)

    # Separately assert the 6 extra columns
    assert not led_pt["kill_active"].any()
    assert not led_pt["forced_trade"].any()
    assert (led_pt["days_in_pause"] == 0).all()

    expected_peak = np.maximum(1.0, led_pt["close_equity"].cummax())
    expected_dd = (expected_peak - led_pt["close_equity"]) / expected_peak
    pd.testing.assert_series_equal(led_pt["operational_peak"], expected_peak, check_names=False)
    pd.testing.assert_series_equal(led_pt["headline_peak"], expected_peak, check_names=False)
    pd.testing.assert_series_equal(led_pt["operational_drawdown"], expected_dd, check_names=False)


# ---------------------------------------------------------------------------
# Test 9: Kill-switch look-ahead invariance and sabotage control (Blocking Change a-d)
# ---------------------------------------------------------------------------


def test_kill_switch_lookahead_invariance_and_sabotage_control():
    """Verify kill-switch look-ahead invariance and sabotage control per Blocking Change (a)-(d):
    (a) World A and World B differ first at the CLOSE of ledger row `half` (opens identical,
        intraday move differs); World B's drawdown is just below K at close `half - 1` and
        above K at close `half` (while World A's drawdown stays below K at close `half`).
    (b) All 21 columns match through row `half - 1`; on row `half`, the 13 columns fixed
        before the close of `half` match with check_exact=True.
    (c) A sabotaged policy that decides at close `half - 1` using close `half` sees
        different peeked values between worlds, makes a different decision in the compared
        pre-close columns on row `half`, and fails the invariance assertion inside
        pytest.raises(AssertionError).
    """
    dates = pd.bdate_range("2002-07-01", periods=35).strftime("%Y-%m-%d").tolist()
    start_date = "2002-08-01"  # index 23 in `dates` (ledger row 0)
    half = 4  # ledger row 4 ('2002-08-07' is dates[27]); row half-1 is ledger row 3 ('2002-08-06', dates[26])
    k_thresh = 0.08

    # Construct warm-up closes (indices 0..22) so compute_vol_target_weights(window=20) gives
    # a high target weight (1.0 SPY) entering 2002-08-01.
    warmup_closes = [100.0 * (1.001 ** i) for i in range(23)]
    base_close = warmup_closes[-1]

    # Active period starting at dates[23] ('2002-08-01', ledger row 0):
    # Ledger row 0 (dates[23]): open = close = base_close (V = 1.0, op_dd = 0.0)
    # Ledger row 1 (dates[24]): drops 3% -> V = 0.97, op_dd = 0.03
    # Ledger row 2 (dates[25]): drops to 0.94 * base_close -> V = 0.94, op_dd = 0.06
    # Ledger row 3 (dates[26], row half-1): drops to 0.925 * base_close -> V = 0.925, op_dd = 0.075 (just below K=0.08!)
    # Ledger row 4 (dates[27], row half):
    #   OPEN is identical in World A and World B: 0.925 * base_close
    #   CLOSE differs:
    #     World A rebounds intraday to 0.95 * base_close (op_dd = 0.05 < K=0.08)
    #     World B drops intraday to 0.90 * base_close (op_dd = 0.10 > K=0.08 -> triggers!)
    active_opens = [
        base_close,
        base_close,
        base_close * 0.97,
        base_close * 0.94,
        base_close * 0.925,  # row `half` open (identical in A and B!)
    ] + [base_close * 0.925] * 7

    active_closes_a = [
        base_close,
        base_close * 0.97,
        base_close * 0.94,
        base_close * 0.925,  # row `half - 1` close (identical in A and B: 7.5% drawdown < 8%)
        base_close * 0.95,   # row `half` close in World A: rebounds to 5.0% drawdown < 8%
    ] + [base_close * 0.95] * 7

    active_closes_b = [
        base_close,
        base_close * 0.97,
        base_close * 0.94,
        base_close * 0.925,  # row `half - 1` close (identical in A and B: 7.5% drawdown < 8%)
        base_close * 0.90,   # row `half` close in World B: drops to 10.0% drawdown > 8%
    ] + [base_close * 0.90] * 7

    opens_a = warmup_closes + active_opens
    opens_b = warmup_closes + active_opens
    closes_a = warmup_closes + active_closes_a
    closes_b = warmup_closes + active_closes_b

    spy_df_a = _make_synthetic_adj_df(dates, opens_a, closes_a)
    spy_df_b = _make_synthetic_adj_df(dates, opens_b, closes_b)
    shy_df = _make_synthetic_adj_df(dates, [100.0] * len(dates), [100.0] * len(dates))

    sig_a = compute_vol_target_weights(
        pd.Series(closes_a, index=dates), target_vol=0.12, window=20
    )["target_spy_weight"]
    sig_b = compute_vol_target_weights(
        pd.Series(closes_b, index=dates), target_vol=0.12, window=20
    )["target_spy_weight"]

    ledger_a = run_portfolio_engine(
        spy_df_a,
        shy_df,
        sig_a,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(k_thresh, pause_days=21),
    )
    ledger_b = run_portfolio_engine(
        spy_df_b,
        shy_df,
        sig_b,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(k_thresh, pause_days=21),
    )

    d_half_minus_1 = ledger_a.index[half - 1]
    d_half = ledger_a.index[half]

    # --- Verify (a): Worlds identical through open of `half`, differ first at close of `half` ---
    pd.testing.assert_frame_equal(
        spy_df_a.set_index("date").loc[:d_half_minus_1],
        spy_df_b.set_index("date").loc[:d_half_minus_1],
        check_exact=True,
    )
    assert spy_df_a.set_index("date").loc[d_half, "open"] == spy_df_b.set_index("date").loc[d_half, "open"]
    assert spy_df_a.set_index("date").loc[d_half, "close"] != spy_df_b.set_index("date").loc[d_half, "close"]

    # World B's drawdown is just below K at close `half - 1` (0.075 < 0.08) and above K at close `half` (0.10 > 0.08)
    assert 0.07 < ledger_b.iloc[half - 1]["operational_drawdown"] < k_thresh - KILL_SWITCH_EPS
    assert ledger_b.iloc[half]["operational_drawdown"] > k_thresh
    assert ledger_a.iloc[half]["operational_drawdown"] < k_thresh - KILL_SWITCH_EPS

    # --- Verify (b): Compare all columns through row `half - 1`, and the 13 pre-close columns on row `half` ---
    pd.testing.assert_frame_equal(ledger_a.iloc[:half], ledger_b.iloc[:half], check_exact=True)

    # The 13 columns on row `half` that are fixed before the close of `half` (one-line reason each):
    pre_close_cols = [
        "signal_date",             # 1. Fixed by trading calendar (d_idx - fill_delay) before open of `half`
        "target_spy_weight",       # 2. Fixed at open of `half` from prior close signal and open policy state
        "forced_trade",            # 3. Fixed at open of `half` by whether kill-switch entry triggers at open `half`
        "kill_active",             # 4. Fixed at open of `half` by whether 100% SHY pause is held during day `half`
        "days_in_pause",           # 5. Fixed at open of `half` by the count of pause days through day `half`
        "drifted_open_spy_weight", # 6. Fixed at open of `half` from close `half - 1` and open `half` prices
        "traded",                  # 7. Fixed at open of `half` by the open rebalance decision
        "traded_notional",         # 8. Fixed at open of `half` by the open rebalance notional
        "trade_cost",              # 9. Fixed at open of `half` by the open transaction cost deducted
        "open_pre_equity",         # 10. Fixed at open of `half` after overnight return from close `half - 1`
        "open_post_equity",        # 11. Fixed at open of `half` after deducting `trade_cost`
        "open_post_spy_weight",    # 12. Fixed at open of `half` after any open rebalance
        "open_post_shy_weight",    # 13. Fixed at open of `half` after any open rebalance
    ]
    assert len(pre_close_cols) == 13
    pd.testing.assert_series_equal(
        ledger_a.iloc[half][pre_close_cols],
        ledger_b.iloc[half][pre_close_cols],
        check_exact=True,
    )

    # --- Verify (c): Sabotaged policy peeks at close `half` when deciding at close `half - 1` ---
    honest_eq_a = ledger_a["close_equity"].to_dict()
    honest_eq_b = ledger_b["close_equity"].to_dict()

    # Assert that the peeked value at close `half` differs between World A and World B
    assert honest_eq_a[d_half] != honest_eq_b[d_half]

    sab_policy_a = _SabotagedPeekingKillSwitchPolicy(
        k_thresh,
        peek_at_date=d_half_minus_1,
        next_date=d_half,
        honest_close_equities=honest_eq_a,
        pause_days=21,
    )
    sab_policy_b = _SabotagedPeekingKillSwitchPolicy(
        k_thresh,
        peek_at_date=d_half_minus_1,
        next_date=d_half,
        honest_close_equities=honest_eq_b,
        pause_days=21,
    )

    sab_led_a = run_portfolio_engine(
        spy_df_a,
        shy_df,
        sig_a,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=sab_policy_a,
    )
    sab_led_b = run_portfolio_engine(
        spy_df_b,
        shy_df,
        sig_b,
        start_date=start_date,
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=sab_policy_b,
    )

    # Assert that the sabotaged decision differs in the compared pre-close columns on row `half`
    assert sab_led_a.iloc[half]["target_spy_weight"] != sab_led_b.iloc[half]["target_spy_weight"]
    assert sab_led_a.iloc[half]["forced_trade"] != sab_led_b.iloc[half]["forced_trade"]
    assert sab_led_a.iloc[half]["kill_active"] != sab_led_b.iloc[half]["kill_active"]
    assert sab_led_a.iloc[half]["days_in_pause"] != sab_led_b.iloc[half]["days_in_pause"]

    with pytest.raises(AssertionError) as exc_info:
        pd.testing.assert_series_equal(
            sab_led_a.iloc[half][pre_close_cols],
            sab_led_b.iloc[half][pre_close_cols],
            check_exact=True,
        )
    print(f"\n{exc_info.value}")
    assert "2002-08-07" in str(exc_info.value) or "Series are different" in str(exc_info.value)
