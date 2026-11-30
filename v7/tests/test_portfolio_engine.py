"""100%-synthetic TDD tests for Genesis v7 monthly_inertia & periodic_21d_exact engine."""

from __future__ import annotations

import pandas as pd
import pytest

from v7.ewmac_signal import CANONICAL_EWMAC_PAIRS, compute_v7_target_weights
from v7.portfolio_engine import run_engine
from v7.tests.conftest import (
    SYNTH_PRIMARY_PILLAR_WEIGHTS,
    make_business_dates,
    make_synthetic_12asset_frames,
    make_synthetic_ohlcv,
)


def test_monthly_inertia_skips_dust_trades_and_counts_legs() -> None:
    dates = make_business_dates("2020-01-02", 30)
    flat_a = make_synthetic_ohlcv(dates, [100.0] * 30)
    flat_b = make_synthetic_ohlcv(dates, [100.0] * 30)
    cash = make_synthetic_ohlcv(dates, [100.0] * 30)

    # Start at [0.30, 0.30, 0.40]. On step_idx=1 (offset=0 scheduled day),
    # A shifts by +1 pp (<= 2 pp inertia -> SKIP!), B shifts by +5 pp (> 2 pp -> TRADE!)
    tw = pd.DataFrame(
        {
            "A": [0.30] * 30,
            "B": [0.30] * 30,
            "SHV": [0.40] * 30,
        },
        index=pd.Index(dates, name="date"),
    )
    tw.iloc[5:, 0] = 0.31  # +1 pp (inside 2 pp inertia)
    tw.iloc[5:, 1] = 0.35  # +5 pp (breaches 2 pp inertia)
    tw.iloc[5:, 2] = 0.34

    res = run_engine(
        risky_frames={"A": flat_a, "B": flat_b},
        cash_df=cash,
        target_weights=tw,
        start_date=dates[5],
        rebalance_mode="monthly_inertia",
        inertia_band=0.02,
        rebalance_offset=0,
        cost_rate=0.0003,
        fill_delay=1,
        cash_ticker="SHV",
    )
    led = res["ledger"]
    # Day 0 (dates[5]): entry cost = 0.0003 * 1.0 -> close_equity = 0.9997
    assert led.loc[dates[5], "close_equity"] == pytest.approx(0.9997, abs=1e-12)
    # Day 1 (dates[6], step_idx=1, (1-1)%21 == 0): A stays at 0.30, B moves to 0.35, SHV becomes 0.35 (2 legs traded!)
    assert led.loc[dates[6], "open_post_w_A"] == pytest.approx(0.30, abs=1e-12)
    assert led.loc[dates[6], "open_post_w_B"] == pytest.approx(0.35, abs=1e-12)
    assert led.loc[dates[6], "open_post_w_SHV"] == pytest.approx(0.35, abs=1e-12)
    assert int(led.loc[dates[6], "traded_legs"]) == 2
    assert bool(led.loc[dates[6], "traded"]) is True

    # Non-schedule day (dates[7]) must NOT trade even if target changes drastically
    assert bool(led.loc[dates[7], "traded"]) is False
    assert int(led.loc[dates[7], "traded_legs"]) == 0


def test_monthly_inertia_simplex_overflow_falls_back_to_clean_reset() -> None:
    dates = make_business_dates("2020-01-02", 10)
    flat_a = make_synthetic_ohlcv(dates, [100.0] * 10)
    flat_b = make_synthetic_ohlcv(dates, [100.0] * 10)
    cash = make_synthetic_ohlcv(dates, [100.0] * 10)
    tw = pd.DataFrame(
        {"A": [0.45] * 10, "B": [0.50] * 10, "SHV": [0.05] * 10},
        index=pd.Index(dates, name="date"),
    )
    # Target shifts A down by 1 pp (inside 2 pp inertia) and B up by 6 pp (outside inertia):
    # keeping A=0.45 and updating B=0.56 sums to 1.01 > 1.0 -> must reset cleanly to [0.44, 0.56, 0.0]
    tw.iloc[2:, 0] = 0.44
    tw.iloc[2:, 1] = 0.56
    tw.iloc[2:, 2] = 0.00
    res = run_engine(
        {"A": flat_a, "B": flat_b},
        cash,
        tw,
        start_date=dates[2],
        rebalance_mode="monthly_inertia",
        inertia_band=0.02,
        rebalance_offset=0,
        cost_rate=0.0,
        fill_delay=1,
        cash_ticker="SHV",
    )
    led = res["ledger"]
    assert led.loc[dates[3], "open_post_w_A"] == pytest.approx(0.44, abs=1e-12)
    assert led.loc[dates[3], "open_post_w_B"] == pytest.approx(0.56, abs=1e-12)
    assert led.loc[dates[3], "open_post_w_SHV"] == pytest.approx(0.0, abs=1e-12)


def test_fill_delay_two_cash_collision_and_prefix_invariance() -> None:
    dates, risky, cash = make_synthetic_12asset_frames(n_days=140, seed=31)
    sig = compute_v7_target_weights(risky, SYNTH_PRIMARY_PILLAR_WEIGHTS, 0.08, CANONICAL_EWMAC_PAIRS, cash_ticker="SHV")

    with pytest.raises(ValueError, match="cash_ticker"):
        run_engine({"SHV": risky["SPY"]}, cash, sig["target_weights"], start_date=dates[70], cash_ticker="SHV")
    with pytest.raises(ValueError, match="fill_delay"):
        run_engine(risky, cash, sig["target_weights"], start_date=dates[1], fill_delay=2, cash_ticker="SHV")

    res_base = run_engine(
        risky, cash, sig["target_weights"], start_date=dates[70], rebalance_mode="monthly_inertia", cost_rate=0.0003, fill_delay=1, cash_ticker="SHV"
    )
    res_t2 = run_engine(
        risky, cash, sig["target_weights"], start_date=dates[70], rebalance_mode="monthly_inertia", cost_rate=0.0003, fill_delay=2, cash_ticker="SHV"
    )
    assert res_base["ledger"].iloc[0]["signal_date"] == dates[69]
    assert res_t2["ledger"].iloc[0]["signal_date"] == dates[68]

    # Prefix invariance: shock prices after active day 35 -> ledger[:36] bit-identical
    cut_global = 70 + 35
    shocked_r = {t: df.copy() for t, df in risky.items()}
    for df_s in shocked_r.values():
        df_s.iloc[cut_global + 1 :, :4] *= 0.45
    shocked_c = cash.copy()
    shocked_c.iloc[cut_global + 1 :, :4] *= 1.05
    sig_s = compute_v7_target_weights(shocked_r, SYNTH_PRIMARY_PILLAR_WEIGHTS, 0.08, CANONICAL_EWMAC_PAIRS, cash_ticker="SHV")
    res_s = run_engine(
        shocked_r, shocked_c, sig_s["target_weights"], start_date=dates[70], rebalance_mode="monthly_inertia", cost_rate=0.0003, fill_delay=1, cash_ticker="SHV"
    )
    pd.testing.assert_frame_equal(res_base["ledger"].iloc[:36], res_s["ledger"].iloc[:36], atol=1e-15, rtol=0.0)


def test_hand_calculated_non_flat_ohlc_and_periodic_exact_offset() -> None:
    dates = make_business_dates("2020-01-02", 12)
    # Day 0..11 with distinct open and close prices to verify overnight & intraday accounting
    a_opens = [100.0, 100.0, 110.0, 105.0] + [105.0] * 8
    a_closes = [100.0, 105.0, 100.0, 110.0] + [105.0] * 8
    c_opens = [100.0] * 12
    c_closes = [100.0] * 12
    df_a = make_synthetic_ohlcv(dates, a_closes, a_opens)
    df_c = make_synthetic_ohlcv(dates, c_closes, c_opens)
    tw = pd.DataFrame({"A": [0.60] * 12, "SHV": [0.40] * 12}, index=pd.Index(dates, name="date"))
    tw.iloc[1:, 0] = 0.50
    tw.iloc[1:, 1] = 0.50

    # Start on dates[1]: sig=dates[0] -> w=[0.60, 0.40], cost=0.001*1.0=0.001, open_post=0.999
    # Day 0 close: A = 0.999*0.60*(105/100)=0.62937, SHV = 0.999*0.40=0.39960 -> close_eq = 1.02897
    # Day 1 (dates[2], step_idx=1, offset=0 -> exact reset to [0.50, 0.50]):
    #   open_pre: A = 0.62937*(110/105)=0.65934, SHV = 0.39960 -> open_pre_eq = 1.05894
    #   w_pre_A = 0.65934 / 1.05894; traded_notional = 2 * |0.50 - w_pre_A| * open_pre_eq
    res = run_engine(
        {"A": df_a},
        df_c,
        tw,
        start_date=dates[1],
        rebalance_mode="periodic_21d_exact",
        rebalance_offset=0,
        cost_rate=0.001,
        fill_delay=1,
        cash_ticker="SHV",
    )
    led = res["ledger"]
    assert led.loc[dates[1], "close_equity"] == pytest.approx(1.02897, abs=1e-12)
    exp_open_pre = 0.999 * 0.60 * (105.0 / 100.0) * (110.0 / 105.0) + 0.999 * 0.40
    assert led.loc[dates[2], "open_pre_equity"] == pytest.approx(exp_open_pre, abs=1e-12)
    w_pre_a = (0.999 * 0.60 * 1.10) / exp_open_pre
    exp_tn = exp_open_pre * 2.0 * abs(0.50 - w_pre_a)
    assert led.loc[dates[2], "traded_notional"] == pytest.approx(exp_tn, abs=1e-12)
    assert led.loc[dates[2], "open_post_equity"] == pytest.approx(exp_open_pre - 0.001 * exp_tn, abs=1e-12)

    # Non-zero rebalance_offset=5 -> must NOT trade on step_idx=1..5, MUST trade on step_idx=6 (dates[7])
    res_off5 = run_engine(
        {"A": df_a},
        df_c,
        tw,
        start_date=dates[1],
        rebalance_mode="periodic_21d_exact",
        rebalance_offset=5,
        cost_rate=0.001,
        fill_delay=1,
        cash_ticker="SHV",
    )
    led5 = res_off5["ledger"]
    assert not bool(led5.iloc[1:6]["traded"].any())
    assert bool(led5.iloc[6]["traded"]) is True

