"""Unit tests for v2/benchmark.py (Section B and Amendments 3 and 5).

Every expected constant is hand-derived in comments without calling code under test.
"""

from __future__ import annotations

import pandas as pd
import pytest

from v2.benchmark import run_benchmark, solve_benchmark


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


def test_anchor_flat_prices_w06_day1_and_month_boundary():
    """Verify w=0.6, c=0.0003 on flat prices:
    - Day 1 (2002-08-01, also a month start): entry from cash V0 = 1.0,
      traded_notional = 1.0, trade_cost = 0.0003 * 1.0 = 0.0003,
      open_post_equity = 1.0 - 0.0003 = 0.9997, close_equity = 0.9997 (no double charge).
    - Day 2 (2002-08-30, same month): traded = False, trade_cost = 0.0,
      close_equity = 0.9997.
    - Day 3 (2002-09-03, next month's first trading day): drifted_open_spy_weight = 0.6,
      drift = |0.6 - 0.6| = 0.0, traded = True, traded_notional = 0.0, trade_cost = 0.0,
      close_equity = 0.9997.
    """
    dates = ["2002-08-01", "2002-08-30", "2002-09-03"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])

    led = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.6,
        start_date="2002-08-01",
        cost_rate=0.0003,
    )

    assert len(led) == 3
    assert bool(led.iloc[0]["traded"]) is True
    assert pytest.approx(led.iloc[0]["trade_cost"], rel=1e-12) == 0.0003
    assert pytest.approx(led.iloc[0]["close_equity"], rel=1e-12) == 0.9997

    assert bool(led.iloc[1]["traded"]) is False
    assert pytest.approx(led.iloc[1]["trade_cost"], abs=1e-15) == 0.0
    assert pytest.approx(led.iloc[1]["close_equity"], rel=1e-12) == 0.9997

    assert bool(led.iloc[2]["traded"]) is True
    assert pytest.approx(led.iloc[2]["drifted_open_spy_weight"], rel=1e-12) == 0.6
    assert pytest.approx(led.iloc[2]["traded_notional"], abs=1e-15) == 0.0
    assert pytest.approx(led.iloc[2]["trade_cost"], abs=1e-15) == 0.0
    assert pytest.approx(led.iloc[2]["close_equity"], rel=1e-12) == 0.9997


def test_anchor_w05_intraday_gain_and_month_rebalance_cost():
    """Verify the hand-derived monthly rebalance anchor from the brief:
    - w = 0.5, SPY open 100 and close 110 on Day 1 (2002-08-30), SHY flat at 100:
      1. With c = 0.0 and initial_equity = 1.0:
         Day 1 close_spy_val = 0.5 * (110/100) = 0.55, close_shy_val = 0.50,
         close_equity = 1.05.
         At next month's first open (2002-09-03, open = prior close = 110),
         open_pre_equity = 1.05, drifted_open_spy_weight = 0.55 / 1.05 = 11 / 21
         = 0.5238095238095238.
         weight_diff = 0.55 / 1.05 - 0.5 = 0.025 / 1.05.
         traded_notional = 2 * (0.025 / 1.05) * 1.05 = 2 * 0.025 = 0.05.
      2. With c = 0.0003 and post-entry Day 1 open equity = 1.0
         (initial_equity = 1.0 / (1.0 - 0.0003) = 1.0 / 0.9997):
         Day 1 close_equity = 1.05, Month 2 open_pre_equity = 1.05,
         drifted_open_spy_weight = 0.55 / 1.05 = 0.5238095238095238,
         traded_notional = 2 * 0.025 = 0.05,
         trade_cost = 2 * 0.0003 * 0.025 = 1.5e-5 (0.000015) exactly.
      3. With c = 0.0003 and initial_equity = 1.0:
         Day 1 open_post_equity = 0.9997, Day 1 close_equity = 0.9997 * 1.05 = 1.049685,
         Month 2 trade_cost = 1.5e-5 * 0.9997 = 0.0000149955.
    """
    dates = ["2002-08-30", "2002-09-03"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 110.0], [110.0, 110.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 100.0])

    # Case 1: c = 0.0, initial_equity = 1.0
    led_c0 = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.5,
        start_date="2002-08-30",
        cost_rate=0.0,
        initial_equity=1.0,
    )
    assert pytest.approx(led_c0.iloc[0]["close_equity"], rel=1e-12) == 1.05
    assert (
        pytest.approx(led_c0.iloc[1]["drifted_open_spy_weight"], rel=1e-12)
        == 0.5238095238095238
    )
    assert pytest.approx(led_c0.iloc[1]["traded_notional"], rel=1e-12) == 0.05

    # Case 2: c = 0.0003, Day 1 post-entry open equity = 1.0 -> trade_cost = 1.5e-5
    led_post1 = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.5,
        start_date="2002-08-30",
        cost_rate=0.0003,
        initial_equity=1.0 / 0.9997,
    )
    assert pytest.approx(led_post1.iloc[0]["close_equity"], rel=1e-12) == 1.05
    assert (
        pytest.approx(led_post1.iloc[1]["drifted_open_spy_weight"], rel=1e-12)
        == 0.5238095238095238
    )
    assert pytest.approx(led_post1.iloc[1]["traded_notional"], rel=1e-12) == 0.05
    assert pytest.approx(led_post1.iloc[1]["trade_cost"], rel=1e-12) == 1.5e-5

    # Case 3: c = 0.0003, initial_equity = 1.0 -> scaled by 0.9997
    led_v1 = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.5,
        start_date="2002-08-30",
        cost_rate=0.0003,
        initial_equity=1.0,
    )
    assert pytest.approx(led_v1.iloc[0]["close_equity"], rel=1e-12) == 1.049685
    assert pytest.approx(led_v1.iloc[1]["traded_notional"], rel=1e-12) == 0.049985
    assert pytest.approx(led_v1.iloc[1]["trade_cost"], rel=1e-12) == 0.0000149955


def test_extreme_weights_w1_spy_and_w0_shy():
    """Verify w=1 with c=0 equals SPY close/first-open compounding and w=0 equals SHY.

    Hand derivation across a month boundary (2002-08-30, 2002-09-03, 2002-09-04):
    - SPY first open = 100.0; closes = [110.0, 99.0, 120.0] ->
      w=1 close_equity = [110/100, 99/100, 120/100] = [1.10, 0.99, 1.20].
    - SHY first open = 50.0; closes = [50.5, 51.0, 52.0] ->
      w=0 close_equity = [50.5/50, 51.0/50, 52.0/50] = [1.01, 1.02, 1.04].
    """
    dates = ["2002-08-30", "2002-09-03", "2002-09-04"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 108.0, 101.0], [110.0, 99.0, 120.0])
    shy_df = _make_synthetic_adj_df(dates, [50.0, 50.2, 51.5], [50.5, 51.0, 52.0])

    led_spy = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=1.0,
        start_date="2002-08-30",
        cost_rate=0.0,
    )
    assert pytest.approx(led_spy["close_equity"].tolist(), rel=1e-12) == [1.10, 0.99, 1.20]

    led_shy = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.0,
        start_date="2002-08-30",
        cost_rate=0.0,
    )
    assert pytest.approx(led_shy["close_equity"].tolist(), rel=1e-12) == [1.01, 1.02, 1.04]


def test_solve_benchmark_hits_tolerance_and_fixed_w_stress():
    """Verify solve_benchmark converges within tol=0.0001 on a known case and DEC-4
    stress runs reuse the solved fixed weight w.

    Hand derivation (2 dates: 2002-08-01, 2002-08-02, cost_rate = 0.0):
    - Day 1: SPY 100 -> 100, SHY 100 -> 100 -> close_equity = 1.0 for all w.
    - Day 2: SPY 100 -> 80 (-20%), SHY 100 -> 100 ->
      close_equity(w) = w * 0.80 + (1 - w) * 1.0 = 1.0 - 0.20 * w,
      so max_dd(w) = 0.20 * w.
    - For target_max_dd = 0.075:
      Exact root w* = 0.075 / 0.20 = 0.375 (3/8).
      Bisection steps:
        Iter 1: mid = 0.500 -> DD = 0.100 > 0.075 -> hi = 0.500
        Iter 2: mid = 0.250 -> DD = 0.050 < 0.075 -> lo = 0.250
        Iter 3: mid = 0.375 -> DD = 0.075 -> |0.075 - 0.075| = 0.0 <= 0.0001.
      Converges at iteration 3 with spy_weight = 0.375, max_dd = 0.075,
      Day 2 close_equity = 1.0 - 0.075 = 0.925.
    """
    dates = ["2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 80.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 100.0])

    solved = solve_benchmark(
        spy_df,
        shy_df,
        start_date="2002-08-01",
        target_max_dd=0.075,
        cost_rate=0.0,
        tol=0.0001,
    )

    assert solved["iterations"] == 3
    assert pytest.approx(solved["spy_weight"], rel=1e-12) == 0.375
    assert pytest.approx(solved["max_dd"], rel=1e-12) == 0.075
    assert abs(solved["max_dd"] - 0.075) <= 0.0001
    assert pytest.approx(solved["ledger"]["close_equity"].tolist(), rel=1e-12) == [1.0, 0.925]

    # DEC-4: Stress runs reuse the fixed w = 0.375 from the base solve
    stress_bench = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=solved["spy_weight"],
        start_date="2002-08-01",
        cost_rate=0.0,
    )
    pd.testing.assert_frame_equal(stress_bench, solved["ledger"], check_exact=True)


def test_solve_benchmark_target_outside_range_non_monotone_and_nonconvergence_raise():
    """Verify solve_benchmark raises ValueError when:
    1. target_max_dd is outside [DD(w=0), DD(w=1)].
    2. DD(w) is non-monotone (Amendment 5):
       - Day 1: SPY 100 -> 125 (+25%), SHY 100 -> 90 (-10%).
       - Day 2: SPY 125 -> 100 (-20%), SHY 90 -> 103.5 (+15%).
       - Hand derivation (cost_rate = 0.0):
         w = 0.0: close_equity = [0.90, 1.035] -> DD(0.0) = (1.0 - 0.90)/1.0 = 0.10.
         w = 1.0: close_equity = [1.25, 1.00]  -> DD(1.0) = (1.25 - 1.00)/1.25 = 0.20.
         w = 0.5: Day 1 close_equity = 0.5*1.25 + 0.5*0.90 = 1.075;
                  Day 2 close_equity = 0.5*1.00 + 0.5*1.035 = 1.0175;
                  DD(0.5) = (1.075 - 1.0175)/1.075 = 0.0575/1.075 = 0.053488372093023255 < DD(0.0).
         For target_max_dd = 0.15 in [0.10, 0.20], mid = 0.5 violates monotonicity and raises.
    3. Bisection does not converge within max_iter iterations.
    """
    dates = ["2002-08-01", "2002-08-02"]
    spy_linear = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 80.0])
    shy_linear = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 98.0])

    # 1. Target below DD(w=0) = 0.02 or above DD(w=1) = 0.20 raises
    with pytest.raises(ValueError, match="outside"):
        solve_benchmark(
            spy_linear,
            shy_linear,
            start_date="2002-08-01",
            target_max_dd=0.01,
            cost_rate=0.0,
        )
    with pytest.raises(ValueError, match="outside"):
        solve_benchmark(
            spy_linear,
            shy_linear,
            start_date="2002-08-01",
            target_max_dd=0.25,
            cost_rate=0.0,
        )

    # 2. Non-monotone toy case (Amendment 5)
    spy_nm = _make_synthetic_adj_df(dates, [100.0, 125.0], [125.0, 100.0])
    shy_nm = _make_synthetic_adj_df(dates, [100.0, 90.0], [90.0, 103.5])
    with pytest.raises(ValueError, match="non-monotone"):
        solve_benchmark(
            spy_nm,
            shy_nm,
            start_date="2002-08-01",
            target_max_dd=0.15,
            cost_rate=0.0,
        )

    # 3. Non-convergence within max_iter=2 for target_max_dd=0.075 (needs 3 iterations)
    shy_flat = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 100.0])
    with pytest.raises(ValueError, match="did not converge"):
        solve_benchmark(
            spy_linear,
            shy_flat,
            start_date="2002-08-01",
            target_max_dd=0.075,
            cost_rate=0.0,
            tol=0.0001,
            max_iter=2,
        )


def test_month_start_rebalance_uses_overnight_drifted_open_weight():
    """Verify month-start rebalance cost uses drifted_open_w_spy after the overnight move
    from prior month's close to current month's open (kills mutation B5 replacing
    drifted_open_w_spy = spy_open_pre_val / open_pre_equity with
    prev_close_spy_val / (prev_close_spy_val + prev_close_shy_val)).

    Hand derivation (2 dates crossing month boundary 2002-08-30 -> 2002-09-03,
    spy_weight w = 0.5, cost_rate c = 0.01, initial_equity V0 = 1.0):
    - Day 1 (2002-08-30):
      SPY open = 100.0, close = 100.0; SHY open = 100.0, close = 100.0.
      open_pre_equity = 1.0, traded_notional = 1.0, trade_cost = 0.01 * 1.0 = 0.01,
      open_post_equity = 1.0 - 0.01 = 0.99.
      Intraday flat -> close_spy_val = 0.99 * 0.5 = 0.495, close_shy_val = 0.99 * 0.5 = 0.495,
      close_equity = 0.99, close_spy_weight = 0.5.
    - Day 2 (2002-09-03, new calendar month):
      Overnight SPY gaps up +10% (100.0 -> 110.0) and stays flat intraday (close = 110.0);
      SHY is flat (open = 100.0, close = 100.0).
      spy_open_pre_val = 0.495 * (110.0 / 100.0) = 0.5445,
      shy_open_pre_val = 0.495 * (100.0 / 100.0) = 0.4950,
      open_pre_equity = 0.5445 + 0.4950 = 1.0395.
      Correct drifted_open_w_spy = 0.5445 / 1.0395 = 11 / 21 = 0.5238095238095238.
      weight_diff = |0.5 - 11/21| = 1 / 42 = 0.023809523809523808.
      traded_notional = 2.0 * (1 / 42) * 1.0395 = 0.0495.
      trade_cost = 0.01 * 0.0495 = 0.000495.
      open_post_equity = 1.0395 - 0.000495 = 1.039005.
      Intraday flat (110 -> 110, 100 -> 100) -> close_equity = 1.039005.
    - Under mutation B5 (using prior close weight 0.495 / 0.99 = 0.5):
      drifted_open_w_spy_mut = 0.5, weight_diff_mut = 0.0, trade_cost_mut = 0.0,
      close_equity_mut = 1.0395.
      Margin = |1.0395 - 1.039005| = 0.000495 = 4.95e-4, which is 495,000,000 times
      the assertion tolerance atol = 1e-12 (>= 100x required).
    """
    dates = ["2002-08-30", "2002-09-03"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 110.0], [100.0, 110.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 100.0])

    led = run_benchmark(
        spy_df,
        shy_df,
        spy_weight=0.5,
        start_date="2002-08-30",
        cost_rate=0.01,
        initial_equity=1.0,
    )

    assert pytest.approx(led.loc["2002-09-03", "drifted_open_spy_weight"], abs=1e-12) == 11.0 / 21.0
    assert pytest.approx(led.loc["2002-09-03", "traded_notional"], abs=1e-12) == 0.0495
    assert pytest.approx(led.loc["2002-09-03", "trade_cost"], abs=1e-12) == 0.000495
    assert pytest.approx(led.loc["2002-09-03", "close_equity"], abs=1e-12) == 1.039005


def test_solve_benchmark_non_dyadic_root_tight_tolerance():
    """Verify solve_benchmark default tol=0.0001 on non-dyadic root w* = 1/3 (kills
    mutation B6 changing default tol: float = 0.0001 -> 0.01).

    Hand derivation from engine accounting rules (2 dates: 2002-08-01, 2002-08-02,
    cost_rate c = 0.0, initial_equity V0 = 1.0):
    - Day 1 (2002-08-01): SPY 100 -> 100, SHY 100 -> 100.
      open_pre_equity = 1.0, trade_cost = 0.0, open_post_equity = 1.0, close_equity = 1.0.
    - Day 2 (2002-08-02, same month, traded = False):
      SPY drops d = 0.30 intraday (open 100 -> close 70); SHY flat (100 -> 100).
      close_spy_val = w * (70.0 / 100.0) = 0.70 * w,
      close_shy_val = (1.0 - w) * (100.0 / 100.0) = 1.0 - w,
      close_equity(w) = 1.0 - 0.30 * w.
      With initial_peak = 1.0, never-reset max DD is DD(w) = (1.0 - (1.0 - 0.30 * w)) / 1.0 = 0.30 * w.
    - Choose target_max_dd = 0.10 so exact root is w* = 0.10 / 0.30 = 1/3 (non-dyadic).
    - Because solve_benchmark stops when |DD(w) - target_max_dd| <= tol and DD(w) = d * w
      with d = 0.30, the guaranteed weight bound for tol = 0.0001 is:
      |w - 1/3| = |DD(w) - 0.10| / 0.30 <= tol / d = 0.0001 / 0.30 = 1 / 3000 = 0.0003333333333333333.
      Specifically, under tol = 0.0001 bisection runs:
        Iter 1: mid = 1/2 = 0.5          -> DD = 0.15        (|diff| = 0.05)
        Iter 2: mid = 1/4 = 0.25         -> DD = 0.075       (|diff| = 0.025)
        Iter 3: mid = 3/8 = 0.375        -> DD = 0.1125      (|diff| = 0.0125)
        Iter 4: mid = 5/16 = 0.3125      -> DD = 0.09375     (|diff| = 0.00625)
        Iter 5: mid = 11/32 = 0.34375        -> DD = 0.103125      (|diff| = 0.003125)
        Iter 6: mid = 21/64 = 0.328125       -> DD = 0.0984375     (|diff| = 0.0015625)
        Iter 7: mid = 43/128 = 0.3359375     -> DD = 0.10078125    (|diff| = 0.00078125)
        Iter 8: mid = 85/256 = 0.33203125    -> DD = 0.099609375   (|diff| = 0.000390625)
        Iter 9: mid = 171/512 = 0.333984375  -> DD = 0.1001953125  (|diff| = 0.0001953125)
        Iter 10: mid = 341/1024 = 0.3330078125 -> DD = 0.09990234375 (|diff| = 9.765625e-5 <= 0.0001),
        returning w = 341/1024 = 0.3330078125 with |w - 1/3| = 1/3072 = 0.0003255208333333333 <= 1/3000.
    - Under mutation B6 (default tol = 0.01), bisection stops at Iter 4 (mid = 5/16 = 0.3125)
      where |DD(0.3125) - 0.10| = 0.00625 <= 0.01, giving |0.3125 - 1/3| = 1/48 = 0.020833333333333332,
      which exceeds the bound tol / d = 1/3000 by a factor of 62.5x and fails the assertion.
    """
    dates = ["2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 70.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0], [100.0, 100.0])

    solved = solve_benchmark(
        spy_df,
        shy_df,
        start_date="2002-08-01",
        target_max_dd=0.10,
        cost_rate=0.0,
    )

    w_bound = 0.0001 / 0.30
    assert abs(solved["spy_weight"] - (1.0 / 3.0)) <= w_bound
    assert abs(solved["max_dd"] - 0.10) <= 0.0001


def test_run_benchmark_rejects_unsorted_spy_dates():
    """Verify run_benchmark raises ValueError when spy_df dates are not strictly increasing."""
    dates_unsorted = ["2002-08-05", "2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(dates_unsorted, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    shy_df = _make_synthetic_adj_df(["2002-08-01", "2002-08-02", "2002-08-05"], [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])

    with pytest.raises(ValueError, match="strictly increasing"):
        run_benchmark(spy_df, shy_df, spy_weight=0.5, start_date="2002-08-01")


def test_run_benchmark_rejects_unsorted_shy_dates():
    """Verify run_benchmark raises ValueError when spy_df is sorted but shy_df dates are not strictly increasing."""
    spy_dates = ["2002-08-01", "2002-08-02", "2002-08-05"]
    shy_dates = ["2002-08-05", "2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(spy_dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    shy_df = _make_synthetic_adj_df(shy_dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])

    with pytest.raises(ValueError, match="strictly increasing"):
        run_benchmark(spy_df, shy_df, spy_weight=0.5, start_date="2002-08-01")


