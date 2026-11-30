"""Synthetic tests for v8/portfolio_engine.py (`monthly_carver_prop_edge`, TDD RED phase)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v8.portfolio_engine import run_portfolio_engine
from v8.tests.conftest import make_business_dates, make_synthetic_ohlc


def test_carver_prop_edge_clean_zero_exit_and_min_trade_floor() -> None:
    # 50 flat days (1.0 price everywhere) so drifted weights stay exact
    dates = make_business_dates("2020-01-02", 50)
    frames = {
        "A": make_synthetic_ohlc(dates, np.full(50, 100.0), high_mult=1.0, low_mult=1.0),
        "B": make_synthetic_ohlc(dates, np.full(50, 100.0), high_mult=1.0, low_mult=1.0),
        "SHV": make_synthetic_ohlc(dates, np.full(50, 100.0), high_mult=1.0, low_mult=1.0),
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "SHV"], dtype=float)
    # Day 0 signal (dates[0]) -> active start dates[1]: A=0.20, B=0.012, SHV=0.788
    tw["A"] = 0.20
    tw["B"] = 0.012
    tw["SHV"] = 0.788

    # On first rebalance (step=21 -> active day dates[22], signal dates[21]):
    # - A target rises to 0.30 -> prop edge [0.15, 0.45]; current 0.20 is INSIDE -> HOLD 0.20!
    # - B target drops to 0.0 -> CLEAN ZERO EXIT must exit 0.012 -> 0.0 EVEN THOUGH 0.012 < 0.02 min_trade!
    tw.loc[dates[21]:, "A"] = 0.30
    tw.loc[dates[21]:, "B"] = 0.00
    tw.loc[dates[21]:, "SHV"] = 0.70

    # On second rebalance (step=42 -> active day dates[43], signal dates[42]):
    # - A target jumps to 0.60 -> prop edge [0.30, 0.90]; current 0.20 < 0.30 -> edge move = 0.10 >= 0.02 -> trades ONLY to 0.30!
    # - B target rises to 0.03 -> prop edge [0.015, 0.045]; current 0.0 < 0.015 -> edge move 0.015 < 0.02 min_trade -> SKIPS (stays 0.0)!
    tw.loc[dates[42]:, "A"] = 0.60
    tw.loc[dates[42]:, "B"] = 0.03
    tw.loc[dates[42]:, "SHV"] = 0.37

    res = run_portfolio_engine(
        frames, ("A", "B"), "SHV", tw,
        active_start=dates[1], active_end=dates[48],
        mode="monthly_carver_prop_edge", prop_buffer=0.50, min_trade=0.02,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    w_df = res["weights"]
    # Step 21 (dates[22]): A held 0.20, B clean-exited to 0.00
    assert w_df.loc[dates[22], "A"] == pytest.approx(0.20, abs=1e-12)
    assert w_df.loc[dates[22], "B"] == pytest.approx(0.00, abs=1e-12)
    assert w_df.loc[dates[22], "SHV"] == pytest.approx(0.80, abs=1e-12)

    # Step 42 (dates[43]): A clipped to nearest edge 0.30 (NOT center 0.60!), B skipped (< 2pp)
    assert w_df.loc[dates[43], "A"] == pytest.approx(0.30, abs=1e-12)
    assert w_df.loc[dates[43], "B"] == pytest.approx(0.00, abs=1e-12)
    assert w_df.loc[dates[43], "SHV"] == pytest.approx(0.70, abs=1e-12)

    # Ongoing traded legs: step 21 traded B+SHV (2 legs), step 42 traded A+SHV (2 legs) = 4 total ongoing legs
    assert int(res["ledger"]["traded_legs"].iloc[1:].sum()) == 4


def test_buy_only_simplex_cap_trims_only_buys_without_resetting_unchanged() -> None:
    dates = make_business_dates("2020-01-02", 30)
    frames = {
        "A": make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0),
        "B": make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0),
        "SHV": make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0),
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "SHV"], dtype=float)
    # Initial entry: A=0.60, B=0.20, SHV=0.20
    tw["A"], tw["B"], tw["SHV"] = 0.60, 0.20, 0.20
    # Step 21 (dates[22], signal dates[21]):
    # A target=0.42 -> prop edge [0.21, 0.63] -> current 0.60 is INSIDE -> A MUST STAY UNCHANGED AT 0.60!
    # B target=1.00 (wait, valid simplex: A=0.42, B=0.58 -> wait, B prop edge [0.29, 0.87], 0.20 < 0.29 -> buy 0.09 -> sum=0.89 <= 1.0)
    # To trigger buy-only simplex trim: initial A=0.80, B=0.10, SHV=0.10;
    # At step 21: target A=0.55 (prop edge [0.275, 0.825] -> A=0.80 INSIDE!), target B=0.45 (prop edge [0.225, 0.675] -> B wants 0.225 -> buy +0.125!)
    # Sum = 0.80 + 0.225 = 1.025 > 1.0 (excess = 0.025). Buy-only trim MUST keep A=0.80 untouched and trim B to 0.20!
    tw["A"], tw["B"], tw["SHV"] = 0.80, 0.10, 0.10
    tw.loc[dates[21]:, "A"] = 0.55
    tw.loc[dates[21]:, "B"] = 0.45
    tw.loc[dates[21]:, "SHV"] = 0.00

    res = run_portfolio_engine(
        frames, ("A", "B"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_carver_prop_edge", prop_buffer=0.50, min_trade=0.02,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    assert res["weights"].loc[dates[22], "A"] == pytest.approx(0.80, abs=1e-12)
    assert res["weights"].loc[dates[22], "B"] == pytest.approx(0.20, abs=1e-12)
    assert res["weights"].loc[dates[22], "SHV"] == pytest.approx(0.00, abs=1e-12)
    # Only B and SHV traded (A completely untouched!) -> 2 legs
    assert int(res["ledger"].loc[dates[22], "traded_legs"]) == 2


def test_hand_calculated_non_flat_ohlc_fill_delay_and_periodic_exact_offset() -> None:
    dates = make_business_dates("2020-01-02", 12)
    a_df = pd.DataFrame(
        {
            "open":  [100.0, 102.0, 104.0, 106.0, 108.0, 110.0, 112.0, 120.0, 118.0, 119.0, 121.0, 122.0],
            "high":  [102.0, 105.0, 106.0, 108.0, 110.0, 112.0, 116.0, 122.0, 120.0, 121.0, 123.0, 124.0],
            "low":   [ 99.0, 101.0, 103.0, 105.0, 107.0, 109.0, 111.0, 117.0, 117.0, 118.0, 120.0, 121.0],
            "close": [101.0, 103.0, 105.0, 107.0, 109.0, 111.0, 115.0, 119.0, 119.0, 120.0, 122.0, 123.0],
            "volume": [1e5] * 12,
        },
        index=pd.Index(dates, name="date"),
    )
    shv_df = make_synthetic_ohlc(dates, np.full(12, 100.0), high_mult=1.0, low_mult=1.0)
    tw = pd.DataFrame({"A": 0.5, "SHV": 0.5}, index=pd.Index(dates, name="date"))
    tw.loc[dates[6], "A"], tw.loc[dates[6], "SHV"] = 0.8, 0.2
    tw.loc[dates[7]:, "A"], tw.loc[dates[7]:, "SHV"] = 0.1, 0.9

    # active starts at dates[2] (step=0), rebalance_cycle=5, rebalance_offset=5 -> step=5 is dates[7] (signal dates[6] = 0.8)
    res = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=1,
    )
    # Day 0 (dates[2]): enters 0.5 A, 0.5 SHV; turnover = 1.0; cost = 0.001; open_post = 0.999
    # Intraday dates[2]: A 104->105 (+1/104), SHV 1.0 -> close_eq = 0.999 * (0.5*(105/104) + 0.5)
    exp_d0 = 0.999 * (0.5 * (105.0 / 104.0) + 0.5)
    assert res["equity"].loc[dates[2]] == pytest.approx(exp_d0, rel=1e-12)
    # Rebalance MUST fire on step=5 (dates[7]) using signal from dates[6]=0.80 (NOT same-day dates[7]=0.10!)
    assert bool(res["ledger"].loc[dates[7], "rebalance_flag"]) is True
    assert float(res["weights"].loc[dates[7], "A"]) > 0.75

    # fill_delay=2 on dates[7] must read signal from dates[5]=0.50 (NOT dates[6]=0.80!)
    res_d2 = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=2,
    )
    assert float(res_d2["weights"].loc[dates[7], "A"]) < 0.55

    # DEC-3 / DEC-7 Day-0 initial entry notional MUST equal 1.0 regardless of risky weight (0.0 or 0.80)
    tw_80 = pd.DataFrame({"A": 0.80, "SHV": 0.20}, index=pd.Index(dates, name="date"))
    res_80 = run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw_80, active_start=dates[2], active_end=dates[4], cost_rate=0.001, fill_delay=1)
    assert float(res_80["ledger"].iloc[0]["traded_notional"]) == pytest.approx(1.0, abs=1e-12)
    tw_0 = pd.DataFrame({"A": 0.0, "SHV": 1.0}, index=pd.Index(dates, name="date"))
    res_0 = run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw_0, active_start=dates[2], active_end=dates[4], cost_rate=0.001, fill_delay=1)
    assert float(res_0["ledger"].iloc[0]["traded_notional"]) == pytest.approx(1.0, abs=1e-12)

    # Cash ticker colliding with risky tickers must fail closed
    with pytest.raises(ValueError, match="disjoint|cash"):
        run_portfolio_engine(
            {"A": a_df, "SHV": shv_df}, ("A", "SHV"), "SHV", tw,
            active_start=dates[2], active_end=dates[8],
        )
