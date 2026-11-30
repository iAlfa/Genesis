"""Synthetic tests for v9/portfolio_engine.py (`monthly_boyd_l1_topk` + Systemic Crash Valve, TDD RED phase)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v9.portfolio_engine import run_portfolio_engine
from v9.tests.conftest import make_business_dates, make_synthetic_ohlc


def test_boyd_l1_topk_normal_month_l1_cap_topk_and_dust_filter() -> None:
    dates = make_business_dates("2020-01-02", 50)
    frames = {
        t: make_synthetic_ohlc(dates, np.full(50, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    # Day 0 entry: A=0.10, B=0.10, C=0.10, D=0.05, SHV=0.65 (sum risky = 0.35)
    tw["A"], tw["B"], tw["C"], tw["D"], tw["SHV"] = 0.10, 0.10, 0.10, 0.05, 0.65

    # Rebalance 1 (step=21 -> dates[22], signal dates[21]):
    # A->0.20 (+0.10), B->0.18 (+0.08), C->0.14 (+0.04), D->0.055 (+0.005 < 1pp dust)
    # Normal month (derisk_need < 0.25): Top-2 picks A (+0.10) & B (+0.08); C & D stay at 0.10 & 0.05!
    # Raw two-way trade = |+0.10| + |+0.08| + |-0.18 SHV| = 0.36 > tau_norm=0.10 -> scales by lam = 0.10/0.36 = 5/18!
    # New weights: A = 0.10 + 0.10*(5/18), B = 0.10 + 0.08*(5/18), C = 0.10, D = 0.05, SHV = 0.65 - 0.18*(5/18) = 0.60
    tw.loc[dates[21]:, "A"] = 0.20
    tw.loc[dates[21]:, "B"] = 0.18
    tw.loc[dates[21]:, "C"] = 0.14
    tw.loc[dates[21]:, "D"] = 0.055
    tw.loc[dates[21]:, "SHV"] = 0.425

    res = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau_norm=0.10, top_k_norm=2, min_trade=0.01,
        crash_valve_thresh=0.25, tau_crash=0.40, top_k_crash=6,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    w22 = res["weights"].loc[dates[22]]
    lam = 0.10 / 0.36
    assert w22["A"] == pytest.approx(0.10 + 0.10 * lam, abs=1e-12)
    assert w22["B"] == pytest.approx(0.10 + 0.08 * lam, abs=1e-12)
    assert w22["C"] == pytest.approx(0.10, abs=1e-12)
    assert w22["D"] == pytest.approx(0.05, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.60, abs=1e-12)
    # Exact L1 norm == 0.10 and traded legs == 3 (A, B, SHV)
    trn_frac = float(res["ledger"].loc[dates[22], "traded_notional"] / res["ledger"].loc[dates[22], "open_pre_equity"])
    assert trn_frac == pytest.approx(0.10, abs=1e-12)
    assert int(res["ledger"].loc[dates[22], "traded_legs"]) == 3
    assert int(res["crash_valve_count"]) == 0


def test_systemic_crash_valve_sell_only_and_higher_l1_budget() -> None:
    dates = make_business_dates("2020-01-02", 30)
    frames = {
        t: make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    # Day 0: A=0.20, B=0.20, C=0.20, D=0.05, SHV=0.35 (sum risky = 0.65)
    tw["A"], tw["B"], tw["C"], tw["D"], tw["SHV"] = 0.20, 0.20, 0.20, 0.05, 0.35

    # Step 21 (dates[22], signal dates[21]): Crash! A,B,C drop to 0.0, D rises to 0.15 (sum risky = 0.15 -> derisk_need = 0.50 >= 0.25!)
    # Crash valve MUST fire: sell-only -> D MUST NOT BUY (stays 0.05!), A,B,C sell -0.20 each (raw_to = 1.20 > tau_crash=0.40)
    # Scaled by 0.40/1.20 = 1/3 -> each of A,B,C sells -0.20/3, total risky sold = 0.20, SHV += 0.20 -> exact L1 = 0.40!
    tw.loc[dates[21]:, "A"] = 0.00
    tw.loc[dates[21]:, "B"] = 0.00
    tw.loc[dates[21]:, "C"] = 0.00
    tw.loc[dates[21]:, "D"] = 0.15
    tw.loc[dates[21]:, "SHV"] = 0.85

    res = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau_norm=0.10, top_k_norm=2, min_trade=0.01,
        crash_valve_thresh=0.25, tau_crash=0.40, top_k_crash=6,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    w22 = res["weights"].loc[dates[22]]
    assert int(res["crash_valve_count"]) == 1
    assert w22["D"] == pytest.approx(0.05, abs=1e-12)  # zero buys during crash valve!
    assert w22["A"] == pytest.approx(0.20 - 0.20 / 3.0, abs=1e-12)
    assert w22["B"] == pytest.approx(0.20 - 0.20 / 3.0, abs=1e-12)
    assert w22["C"] == pytest.approx(0.20 - 0.20 / 3.0, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.55, abs=1e-12)
    trn_frac = float(res["ledger"].loc[dates[22], "traded_notional"] / res["ledger"].loc[dates[22], "open_pre_equity"])
    assert trn_frac == pytest.approx(0.40, abs=1e-12)


def test_non_flat_ohlc_fill_delay_dec3_day0_and_buy_only_simplex() -> None:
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

    res = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=1,
    )
    exp_d0 = 0.999 * (0.5 * (105.0 / 104.0) + 0.5)
    assert res["equity"].loc[dates[2]] == pytest.approx(exp_d0, rel=1e-12)
    assert float(res["weights"].loc[dates[7], "A"]) > 0.75

    # fill_delay=2 must read dates[5]=0.50 (kills off-by-one lookahead)
    res_d2 = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=2,
    )
    assert float(res_d2["weights"].loc[dates[7], "A"]) < 0.55

    # DEC-3 / DEC-7 Day-0 notional == 1.0 across 0% and 80% risky weights
    for wa in (0.0, 0.80):
        tw_c = pd.DataFrame({"A": wa, "SHV": 1.0 - wa}, index=pd.Index(dates, name="date"))
        rc = run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw_c, active_start=dates[2], active_end=dates[4], cost_rate=0.001)
        assert float(rc["ledger"].iloc[0]["traded_notional"]) == pytest.approx(1.0, abs=1e-12)

    with pytest.raises(ValueError, match="disjoint"):
        run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A", "SHV"), "SHV", tw, active_start=dates[2], active_end=dates[8])


def test_buy_only_simplex_trim_zero_exit_bypass_topk_tiebreak_and_guards() -> None:
    dates = make_business_dates("2020-01-02", 30)
    frames = {
        t: make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }

    # 1. Buy-only simplex trim:
    # Start fully invested: A=0.40, B=0.30, C=0.295, D=0.005, SHV=0.00 (sum=1.00)
    # Rebalance (step=21): A wants +0.15 (->0.55), B wants +0.15 (->0.45), C wants -0.10 (->0.195), D wants 0.00 (zero-exit bypass <1pp!)
    # Top-2 picks A (+0.15) & B (+0.15) (tie-break by index 0, 1 over C -0.10 & D -0.005)
    # Candidate sum = 0.55 + 0.45 + 0.295 + 0.005 = 1.30 > 1.0! Buy-only trim reduces ONLY buys A & B by 0.15 each -> stays at 0.40, 0.30!
    # Now instead let C sell -0.20 (->0.095) and A buy +0.25 (->0.65) with top_k=2, tau=1.0:
    # Raw candidate sum = 0.65 + 0.30 + 0.095 + 0.005 = 1.05 > 1.0 -> excess=0.05 trimmed ONLY from buy A (0.65 -> 0.60), sell C stays 0.095!
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw["A"], tw["B"], tw["C"], tw["D"], tw["SHV"] = 0.40, 0.30, 0.295, 0.005, 0.00
    tw.loc[dates[21]:, "A"] = 0.65
    tw.loc[dates[21]:, "B"] = 0.15
    tw.loc[dates[21]:, "C"] = 0.095
    tw.loc[dates[21]:, "D"] = 0.00
    tw.loc[dates[21]:, "SHV"] = 0.105
    res_trim = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau_norm=1.0, top_k_norm=2, min_trade=0.01,
        crash_valve_thresh=0.25, tau_crash=0.40, top_k_crash=6,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
    )
    w22 = res_trim["weights"].loc[dates[22]]
    assert w22["A"] == pytest.approx(0.60, abs=1e-12)
    assert w22["B"] == pytest.approx(0.30, abs=1e-12)
    assert w22["C"] == pytest.approx(0.095, abs=1e-12)
    assert w22["D"] == pytest.approx(0.005, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.00, abs=1e-12)

    # 2. Zero-exit bypass (< 1pp position D=0.005 exits cleanly to 0.00) & Deterministic Top-K tie-break (A, B, C all +0.05 -> A & B win by index!)
    tw_tie = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw_tie["A"], tw_tie["B"], tw_tie["C"], tw_tie["D"], tw_tie["SHV"] = 0.10, 0.10, 0.10, 0.005, 0.695
    tw_tie.loc[dates[21]:, "A"] = 0.15
    tw_tie.loc[dates[21]:, "B"] = 0.15
    tw_tie.loc[dates[21]:, "C"] = 0.15
    tw_tie.loc[dates[21]:, "D"] = 0.00
    tw_tie.loc[dates[21]:, "SHV"] = 0.55
    res_tie = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw_tie,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau_norm=1.0, top_k_norm=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
    )
    wt = res_tie["weights"].loc[dates[22]]
    assert wt["A"] == pytest.approx(0.15, abs=1e-12)
    assert wt["B"] == pytest.approx(0.15, abs=1e-12)
    assert wt["C"] == pytest.approx(0.10, abs=1e-12)  # lost tie-break to A & B

    tw_z = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw_z["A"], tw_z["B"], tw_z["C"], tw_z["D"], tw_z["SHV"] = 0.10, 0.10, 0.10, 0.005, 0.695
    tw_z.loc[dates[21]:, "D"] = 0.00
    tw_z.loc[dates[21]:, "SHV"] = 0.70
    res_z = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw_z,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau_norm=1.0, top_k_norm=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
    )
    assert res_z["weights"].loc[dates[22], "D"] == pytest.approx(0.0, abs=1e-12)

    # 3. Crash valve boundary (derisk_need = 0.249 -> normal vs 0.250 -> crash) & crash_valve_thresh=None
    for derisk, thresh, exp_count in ((0.249, 0.25, 0), (0.250, 0.25, 1), (0.300, None, 0)):
        tw_c = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
        tw_c["A"], tw_c["B"], tw_c["C"], tw_c["D"], tw_c["SHV"] = 0.25, 0.25, 0.10, 0.00, 0.40
        tw_c.loc[dates[21]:, "A"] = 0.25 - derisk / 2.0
        tw_c.loc[dates[21]:, "B"] = 0.25 - derisk / 2.0
        tw_c.loc[dates[21]:, "SHV"] = 0.40 + derisk
        rc = run_portfolio_engine(
            frames, ("A", "B", "C", "D"), "SHV", tw_c,
            active_start=dates[1], active_end=dates[25],
            mode="monthly_boyd_l1_topk", tau_norm=0.10, top_k_norm=2, min_trade=0.01,
            crash_valve_thresh=thresh, tau_crash=0.40, top_k_crash=6,
            rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
        )
        assert int(rc["crash_valve_count"]) == exp_count

    # 4. Fail-closed guards: tau_norm==0, tau_crash==0, negative/non-simplex tw, non-positive OHLC
    with pytest.raises(ValueError, match="tau_norm"):
        run_portfolio_engine(frames, ("A", "B", "C", "D"), "SHV", tw_z, active_start=dates[1], active_end=dates[10], tau_norm=0.0)
    with pytest.raises(ValueError, match="tau_crash"):
        run_portfolio_engine(frames, ("A", "B", "C", "D"), "SHV", tw_z, active_start=dates[1], active_end=dates[10], tau_crash=0.0)
    tw_neg = tw_z.copy()
    tw_neg.loc[dates[0], "A"] = -0.10
    tw_neg.loc[dates[0], "SHV"] = 0.795
    with pytest.raises(ValueError, match="simplex"):
        run_portfolio_engine(frames, ("A", "B", "C", "D"), "SHV", tw_neg, active_start=dates[1], active_end=dates[10])
    bad_frames = {k: v.copy() for k, v in frames.items()}
    bad_frames["A"].iloc[2, bad_frames["A"].columns.get_loc("open")] = -5.0
    with pytest.raises(ValueError, match="OHLC"):
        run_portfolio_engine(bad_frames, ("A", "B", "C", "D"), "SHV", tw_z, active_start=dates[1], active_end=dates[10])

