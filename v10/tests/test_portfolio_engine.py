"""Synthetic tests for v10/portfolio_engine.py (Pure Symmetric Boyd L1 + Top-2, zero crash valve, TDD RED phase)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v10.portfolio_engine import run_portfolio_engine
from v10.tests.conftest import make_business_dates, make_synthetic_ohlc


def test_pure_boyd_l1_topk_cap_dust_filter_and_turnover_theorem() -> None:
    dates = make_business_dates("2020-01-02", 50)
    frames = {
        t: make_synthetic_ohlc(dates, np.full(50, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw["A"], tw["B"], tw["C"], tw["D"], tw["SHV"] = 0.10, 0.10, 0.10, 0.05, 0.65

    # Step 21 (dates[22], signal dates[21]):
    # A->0.20 (+0.10), B->0.18 (+0.08), C->0.14 (+0.04), D->0.055 (+0.005 < 1pp dust)
    # Top-2 picks A (+0.10) & B (+0.08); raw two-way = 0.36 > tau=0.115 -> lam = 0.115/0.36
    tw.loc[dates[21]:, "A"] = 0.20
    tw.loc[dates[21]:, "B"] = 0.18
    tw.loc[dates[21]:, "C"] = 0.14
    tw.loc[dates[21]:, "D"] = 0.055
    tw.loc[dates[21]:, "SHV"] = 0.425

    res = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau=0.115, top_k=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    w22 = res["weights"].loc[dates[22]]
    lam = 0.115 / 0.36
    assert w22["A"] == pytest.approx(0.10 + 0.10 * lam, abs=1e-12)
    assert w22["B"] == pytest.approx(0.10 + 0.08 * lam, abs=1e-12)
    assert w22["C"] == pytest.approx(0.10, abs=1e-12)
    assert w22["D"] == pytest.approx(0.05, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.65 - 0.18 * lam, abs=1e-12)
    trn_frac = float(res["ledger"].loc[dates[22], "traded_notional"] / res["ledger"].loc[dates[22], "open_pre_equity"])
    assert trn_frac == pytest.approx(0.115, abs=1e-12)
    assert int(res["ledger"].loc[dates[22], "traded_legs"]) == 3


def test_pure_l1_never_breaches_tau_or_topk_even_in_large_derisk_shock() -> None:
    """V10-DEC-1/V10-DEC-2: Zero crash valve — even if derisk_need == 0.60, L1 <= tau and legs <= top_k + 1."""
    dates = make_business_dates("2020-01-02", 30)
    frames = {
        t: make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }
    tw = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw["A"], tw["B"], tw["C"], tw["D"], tw["SHV"] = 0.20, 0.20, 0.20, 0.05, 0.35
    tw.loc[dates[21]:, "A"] = 0.00
    tw.loc[dates[21]:, "B"] = 0.00
    tw.loc[dates[21]:, "C"] = 0.00
    tw.loc[dates[21]:, "D"] = 0.05
    tw.loc[dates[21]:, "SHV"] = 0.95

    res = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau=0.115, top_k=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0003, fill_delay=1,
    )
    trn_frac = float(res["ledger"].loc[dates[22], "traded_notional"] / res["ledger"].loc[dates[22], "open_pre_equity"])
    assert trn_frac == pytest.approx(0.115, abs=1e-12)
    assert int(res["ledger"].loc[dates[22], "traded_legs"]) == 3
    w22 = res["weights"].loc[dates[22]]
    # Deterministic tie-break selects A & B (indices 0, 1), C stays untouched
    assert w22["C"] == pytest.approx(0.20, abs=1e-12)
    assert w22["A"] == pytest.approx(0.20 - 0.115 / 4.0, abs=1e-12)
    assert w22["B"] == pytest.approx(0.20 - 0.115 / 4.0, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.35 + 0.115 / 2.0, abs=1e-12)


def test_non_flat_ohlc_fill_delay_dec3_day0_buy_only_trim_zero_exit_and_guards() -> None:
    dates = make_business_dates("2020-01-02", 30)
    a_df = pd.DataFrame(
        {
            "open":  [100.0 + 2.0 * i for i in range(30)],
            "high":  [103.0 + 2.0 * i for i in range(30)],
            "low":   [ 99.0 + 2.0 * i for i in range(30)],
            "close": [101.0 + 2.0 * i for i in range(30)],
            "volume": [1e5] * 30,
        },
        index=pd.Index(dates, name="date"),
    )
    shv_df = make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0)
    tw1 = pd.DataFrame({"A": 0.5, "SHV": 0.5}, index=pd.Index(dates, name="date"))
    tw1.loc[dates[6], "A"], tw1.loc[dates[6], "SHV"] = 0.8, 0.2
    tw1.loc[dates[7]:, "A"], tw1.loc[dates[7]:, "SHV"] = 0.1, 0.9

    res = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw1,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=1,
    )
    exp_d0 = 0.999 * (0.5 * (105.0 / 104.0) + 0.5)
    assert res["equity"].loc[dates[2]] == pytest.approx(exp_d0, rel=1e-12)
    assert float(res["weights"].loc[dates[7], "A"]) > 0.75

    # fill_delay=2 kills lookahead
    res_d2 = run_portfolio_engine(
        {"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw1,
        active_start=dates[2], active_end=dates[8],
        mode="periodic_21d_exact", rebalance_cycle=5, rebalance_offset=5,
        cost_rate=0.001, fill_delay=2,
    )
    assert float(res_d2["weights"].loc[dates[7], "A"]) < 0.55

    # Day-0 DEC-3 notional == 1.0
    for wa in (0.0, 0.80):
        tw_c = pd.DataFrame({"A": wa, "SHV": 1.0 - wa}, index=pd.Index(dates, name="date"))
        rc = run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A",), "SHV", tw_c, active_start=dates[2], active_end=dates[4], cost_rate=0.001)
        assert float(rc["ledger"].iloc[0]["traded_notional"]) == pytest.approx(1.0, abs=1e-12)

    # Buy-only simplex trim + <1pp zero-exit dust bypass + fail-closed guards
    frames = {
        t: make_synthetic_ohlc(dates, np.full(30, 100.0), high_mult=1.0, low_mult=1.0)
        for t in ("A", "B", "C", "D", "SHV")
    }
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
        mode="monthly_boyd_l1_topk", tau=1.0, top_k=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
    )
    w22 = res_trim["weights"].loc[dates[22]]
    assert w22["A"] == pytest.approx(0.60, abs=1e-12)
    assert w22["C"] == pytest.approx(0.095, abs=1e-12)
    assert w22["SHV"] == pytest.approx(0.00, abs=1e-12)

    tw_z = pd.DataFrame(index=pd.Index(dates, name="date"), columns=["A", "B", "C", "D", "SHV"], dtype=float)
    tw_z["A"], tw_z["B"], tw_z["C"], tw_z["D"], tw_z["SHV"] = 0.10, 0.10, 0.10, 0.005, 0.695
    tw_z.loc[dates[21]:, "D"] = 0.00
    tw_z.loc[dates[21]:, "SHV"] = 0.70
    res_z = run_portfolio_engine(
        frames, ("A", "B", "C", "D"), "SHV", tw_z,
        active_start=dates[1], active_end=dates[25],
        mode="monthly_boyd_l1_topk", tau=1.0, top_k=2, min_trade=0.01,
        rebalance_cycle=21, rebalance_offset=0, cost_rate=0.0, fill_delay=1,
    )
    assert res_z["weights"].loc[dates[22], "D"] == pytest.approx(0.0, abs=1e-12)

    with pytest.raises(ValueError, match="disjoint"):
        run_portfolio_engine({"A": a_df, "SHV": shv_df}, ("A", "SHV"), "SHV", tw1, active_start=dates[2], active_end=dates[8])
    with pytest.raises(ValueError, match="tau"):
        run_portfolio_engine(frames, ("A", "B", "C", "D"), "SHV", tw_z, active_start=dates[1], active_end=dates[10], tau=0.0)
    tw_neg = tw_z.copy()
    tw_neg.loc[dates[0], "A"] = -0.10
    tw_neg.loc[dates[0], "SHV"] = 0.795
    with pytest.raises(ValueError, match="simplex"):
        run_portfolio_engine(frames, ("A", "B", "C", "D"), "SHV", tw_neg, active_start=dates[1], active_end=dates[10])
    bad_frames = {k: v.copy() for k, v in frames.items()}
    bad_frames["A"].iloc[2, bad_frames["A"].columns.get_loc("open")] = -5.0
    with pytest.raises(ValueError, match="OHLC"):
        run_portfolio_engine(bad_frames, ("A", "B", "C", "D"), "SHV", tw_z, active_start=dates[1], active_end=dates[10])
