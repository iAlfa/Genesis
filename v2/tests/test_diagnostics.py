"""Synthetic unit tests for v2/diagnostics.py (Phase 4A — ZERO real CSV reads).

Every expected value is hand-derived from synthetic inputs without reading v2/data/*.csv.
"""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from v2.diagnostics import (
    EULER_MASCHERONI_GAMMA,
    compute_deflated_sharpe_ratio,
    compute_diagnostic_c2,
    compute_diagnostic_c4,
    compute_diagnostic_c5,
    compute_return_moments_and_daily_sharpe,
    make_kill_switch_policy,
    run_diagnostic_c1a,
    run_diagnostic_c1b,
    run_diagnostic_c3,
)
from v2.portfolio_engine import run_portfolio_engine


def _make_ohlcv_df(
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    """Build an adjusted 6-column OHLCV DataFrame from synthetic dates, opens, and closes."""
    highs = [max(o, c) * 1.001 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.999 for o, c in zip(opens, closes)]
    volumes = [1_000_000 for _ in dates]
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


def _warmup_dates_before_2002_08(count: int = 66) -> list[str]:
    """Return `count` weekday date strings strictly before 2002-08-01."""
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-05-01", periods=count)]
    assert dates[-1] < "2002-08-01"
    return dates


def test_c1a_vol_only_no_kill_switch_and_hand_derived_metrics():
    """Verify C1a runs 9 (target_vol, N) pairs with kill_switch_policy=None (15 columns),
    never triggers a pause on a -20% drop, and matches hand-derived equity/metrics.

    Hand derivation (2 active days: 2002-08-01, 2002-08-02):
    - Warm-up (66 days) + 2002-08-01 all flat at 100.0 -> realized_vol = 0 -> w_SPY = 1.0.
    - Day 1 (2002-08-01): open=100, close=100 -> V1 = 1.0 * (1 - 0.0003) = 0.9997.
    - Day 2 (2002-08-02): open=100, close=80 -> V2 = 0.9997 * 0.8 = 0.79976.
    - Max DD = 1 - 0.79976 = 0.20024 (no kill switch).
    - CAGR = (0.79976) ** (252 / 2) - 1.
    - Turnover = ((1.0 / 1.0) + 0.0) / 2 * 252 = 126.0.
    """
    warm_dates = _warmup_dates_before_2002_08(66)
    active_dates = ["2002-08-01", "2002-08-02"]
    all_dates = warm_dates + active_dates
    spy_opens = [100.0] * len(warm_dates) + [100.0, 100.0]
    spy_closes = [100.0] * len(warm_dates) + [100.0, 80.0]
    shy_prices = [100.0] * len(all_dates)

    spy_df = _make_ohlcv_df(all_dates, spy_opens, spy_closes)
    shy_df = _make_ohlcv_df(all_dates, shy_prices, shy_prices)

    res = run_diagnostic_c1a(spy_adj_df=spy_df, shy_adj_df=shy_df, start_date="2002-08")
    assert len(res["summary"]) == 9
    assert len(res["ledgers"]) == 9

    expected_cagr = (0.79976 ** (252.0 / 2.0)) - 1.0
    for row in res["summary"]:
        key = (row["target_vol"], row["N"])
        led = res["ledgers"][key]
        assert len(led.columns) == 15
        assert "kill_active" not in led.columns
        assert pytest.approx(row["max_dd"], abs=1e-12) == 0.20024
        assert pytest.approx(row["cagr"], rel=1e-12) == expected_cagr
        assert pytest.approx(row["annualized_turnover"], abs=1e-12) == 126.0
        assert pytest.approx(row["avg_spy_exposure"], abs=1e-12) == 1.0


def test_c1b_kill_switch_only_100_pct_spy_and_dec16_incomplete():
    """Verify C1b runs K in (0.07, 0.08, 0.09) on 100% SPY, reports trigger_count
    and DEC-16 is_incomplete accurately.

    Hand derivation:
    - Day 1 (2002-08-01): SPY 100->100 -> V1 = 0.9997.
    - Day 2 (2002-08-02): SPY 100->91.5 -> V2 = 0.9997 * 0.915 = 0.9147255;
      DD = 1 - 0.9147255 = 0.0852745 -> triggers K=0.07 and K=0.08, NOT K=0.09.
    - Day 3 (2002-08-05): Pause Day 1 for K=0.07/0.08 -> ends mid-pause (is_incomplete=True),
      trigger_count=1. K=0.09 never triggers -> trigger_count=0, is_incomplete=False.
    """
    warm_dates = _warmup_dates_before_2002_08(66)
    active_dates = ["2002-08-01", "2002-08-02", "2002-08-05"]
    all_dates = warm_dates + active_dates
    spy_opens = [100.0] * len(warm_dates) + [100.0, 100.0, 91.5]
    spy_closes = [100.0] * len(warm_dates) + [100.0, 91.5, 91.5]
    shy_prices = [100.0] * len(all_dates)

    spy_df = _make_ohlcv_df(all_dates, spy_opens, spy_closes)
    shy_df = _make_ohlcv_df(all_dates, shy_prices, shy_prices)

    res = run_diagnostic_c1b(spy_adj_df=spy_df, shy_adj_df=shy_df, start_date="2002-08")
    assert len(res["summary"]) == 3
    by_k = {r["K"]: r for r in res["summary"]}

    assert by_k[0.07]["trigger_count"] == 1
    assert by_k[0.07]["is_incomplete"] is True
    assert by_k[0.08]["trigger_count"] == 1
    assert by_k[0.08]["is_incomplete"] is True
    assert by_k[0.09]["trigger_count"] == 0
    assert by_k[0.09]["is_incomplete"] is False
    assert pytest.approx(by_k[0.09]["avg_spy_exposure"], abs=1e-12) == 1.0


def test_c2_overshoot_reset_chain_pending_and_calendar_vol():
    """Verify C2 overnight-gap overshoot, stacked reset-chain trough & recovery,
    PENDING_END_OF_DATA trigger, and cross-year calendar realized volatility.

    Hand derivation (pause_days=2, K=0.08, cost_rate=0.0003, 100% SPY target):
    - 2002-12-30 (Day 1): SPY 100->100 -> V1 = 0.9997.
    - 2002-12-31 (Day 2, Trigger 1 close): SPY 100->91 -> V2 = 0.909727,
      op_dd = 1 - 0.909727 = 0.090273.
    - 2003-01-02 (Day 3, Pause Day 1 with -5% overnight gap):
      SPY open = 91 * 0.95 = 86.45 -> open_pre = 0.909727 * 0.95 = 0.86424065.
      Exit to 100% SHY pays 0.0006 -> open_post = 0.86424065 * 0.9994 = 0.86372210561 = V3.
      post_entry_open_dd = 1 - 0.86372210561 = 0.13627789439.
      overshoot = 0.13627789439 - 0.090273 = 0.04600489439.
    - 2003-01-03 (Day 4, Pause Day 2): V4 = V3; op_peak resets to V3 at close.
    - 2003-01-06 (Day 5, Resume): trades back to SPY, V5 = V4 * 0.9994.
    - 2003-01-07 (Day 6, Trigger 2 close): SPY closes 78.0 -> V6 = V5 * (78.0 / 86.45).
    - 2003-01-08 (Day 7, Pause Day 1 of Trigger 2): V7 = V6 * 0.9994 (trough of chain!).
    - 2003-01-09 (Day 8, Pause Day 2 of Trigger 2): V8 = V7.
    - 2003-01-10 (Day 9, Resume 2): SPY closes 105.0 -> V9 = V8 * 0.9994 * (105 / 78) > 1.0 (recovers!).
    """
    dates = [
        "2002-12-27",
        "2002-12-30",
        "2002-12-31",
        "2003-01-02",
        "2003-01-03",
        "2003-01-06",
        "2003-01-07",
        "2003-01-08",
        "2003-01-09",
        "2003-01-10",
    ]
    spy_opens = [100.0, 100.0, 100.0, 86.45, 86.45, 86.45, 86.45, 78.0, 78.0, 78.0]
    spy_closes = [100.0, 100.0, 91.0, 86.45, 86.45, 86.45, 78.0, 78.0, 78.0, 105.0]
    shy_prices = [100.0] * len(dates)

    spy_df = _make_ohlcv_df(dates, spy_opens, spy_closes)
    shy_df = _make_ohlcv_df(dates, shy_prices, shy_prices)
    weights = pd.Series(1.0, index=dates, dtype=float)

    ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        weights,
        start_date="2002-12-30",
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        initial_equity=1.0,
        fill_delay=1,
        kill_switch_policy=make_kill_switch_policy(0.08, pause_days=2, initial_peak=1.0),
    )

    c2 = compute_diagnostic_c2(
        ledger, K=0.08, target_vol=0.10, fill_delay=1, pause_days=2, initial_peak=1.0
    )

    assert c2["trigger_event_count"] == 2
    assert c2["is_incomplete"] is False
    ev1 = c2["events"][0]
    assert ev1["status"] == "EXECUTED"
    assert ev1["trigger_date"] == "2002-12-31"
    assert ev1["entry_date"] == "2003-01-02"
    assert ev1["recovery_date"] == "2003-01-10"
    assert ev1["recovered"] is True

    expected_v1 = 0.9997
    expected_v2 = expected_v1 * 0.91
    expected_v3 = expected_v2 * 0.95 * 0.9994
    expected_v5 = expected_v3 * 0.9994
    expected_v6 = expected_v5 * (78.0 / 86.45)
    expected_v7 = expected_v6 * 0.9994
    expected_ev1_trig_dd = 1.0 - expected_v2
    expected_ev1_open_dd = 1.0 - expected_v3
    expected_ev1_overshoot = expected_ev1_open_dd - expected_ev1_trig_dd
    expected_chain_trough_dd = 1.0 - expected_v7

    assert pytest.approx(ev1["trigger_close_op_dd"], abs=1e-12) == expected_ev1_trig_dd
    assert pytest.approx(ev1["post_entry_open_dd"], abs=1e-12) == expected_ev1_open_dd
    assert pytest.approx(ev1["single_event_overshoot_dd"], abs=1e-12) == expected_ev1_overshoot
    assert pytest.approx(ev1["chain_trough_dd"], abs=1e-12) == expected_chain_trough_dd
    assert pytest.approx(c2["largest_single_event_overshoot_dd"], abs=1e-12) == expected_ev1_overshoot
    assert pytest.approx(c2["worst_reset_chain_dd"], abs=1e-12) == expected_chain_trough_dd

    # Verify cross-year realized vol: 2002 returns = [-0.0003, -0.09], 2003 includes Dec31->Jan02
    r_2002 = np.array([expected_v1 / 1.0 - 1.0, expected_v2 / expected_v1 - 1.0])
    expected_vol_2002 = float(np.std(r_2002, ddof=1) * np.sqrt(252.0))
    by_year = {r["year"]: r for r in c2["annual_realized_vol"]}
    assert by_year[2002]["trading_days"] == 2
    assert by_year[2003]["trading_days"] == 7
    assert pytest.approx(by_year[2002]["realized_vol"], rel=1e-12) == expected_vol_2002

    # Pending end-of-data trigger subtest (end at 2002-12-31)
    ledger_pending = run_portfolio_engine(
        spy_df.iloc[:3],
        shy_df.iloc[:3],
        weights.iloc[:3],
        start_date="2002-12-30",
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        initial_equity=1.0,
        fill_delay=1,
        kill_switch_policy=make_kill_switch_policy(0.08, pause_days=2, initial_peak=1.0),
    )
    c2_pend = compute_diagnostic_c2(
        ledger_pending, K=0.08, target_vol=0.10, fill_delay=1, pause_days=2, initial_peak=1.0
    )
    assert c2_pend["is_incomplete"] is True
    assert c2_pend["trigger_event_count"] == 1
    ev_p = c2_pend["events"][0]
    assert ev_p["status"] == "PENDING_END_OF_DATA"
    assert ev_p["trigger_date"] == "2002-12-31"
    assert np.isnan(ev_p["post_entry_open_dd"])
    assert np.isnan(ev_p["single_event_overshoot_dd"])
    assert pytest.approx(ev_p["trigger_close_op_dd"], abs=1e-12) == expected_ev1_trig_dd
    assert pytest.approx(ev_p["chain_trough_dd"], abs=1e-12) == expected_ev1_trig_dd
    assert ev_p["recovered"] is False
    assert c2_pend["largest_single_event_overshoot_dd"] == 0.0
    assert pytest.approx(c2_pend["worst_reset_chain_dd"], abs=1e-12) == expected_ev1_trig_dd


def test_c3_raw_shy_9col_projection_and_cagr_diff_sign():
    """Verify C3 projects 9-column raw SHY CSV schema to 6 columns and produces
    positive cagr_diff_pp = (cagr_adj_shy - cagr_raw_shy) * 100 when adj SHY > raw SHY.

    Hand derivation:
    - SPY oscillates so realized_vol > target_vol (strategy holds significant SHY weight).
    - shy_adj grows +0.001 (+10 bps) per day; shy_raw stays flat at 100.0 (while its 9-col
      adj_close grows like shy_adj, proving C3 uses raw open/close and ignores adj_close).
    """
    warm_dates = _warmup_dates_before_2002_08(66)
    active_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-08-01", periods=10)]
    all_dates = warm_dates + active_dates
    n_all = len(all_dates)

    # Oscillating SPY (+/- 2% daily) gives annualized vol ~31.7%, keeping w_SPY < 0.40
    spy_closes = [100.0 * (1.02 if i % 2 == 0 else 0.98) for i in range(n_all)]
    spy_df = _make_ohlcv_df(all_dates, spy_closes, spy_closes)

    shy_adj_prices = [100.0 * (1.001 ** i) for i in range(n_all)]
    shy_adj_df = _make_ohlcv_df(all_dates, shy_adj_prices, shy_adj_prices)

    shy_raw_6 = _make_ohlcv_df(all_dates, [100.0] * n_all, [100.0] * n_all)
    shy_raw_9 = shy_raw_6.copy()
    shy_raw_9["adj_close"] = shy_adj_prices
    shy_raw_9["dividends"] = 0.0
    shy_raw_9["stock_splits"] = 0.0
    shy_raw_9 = shy_raw_9[
        ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits"]
    ]

    res = run_diagnostic_c3(
        spy_adj_df=spy_df,
        shy_raw_df=shy_raw_9,
        shy_adj_df=shy_adj_df,
        start_date="2002-08",
    )
    assert len(res["summary"]) == 27
    for row in res["summary"]:
        assert row["cagr_diff_pp"] > 0.0
        assert isinstance(row["trigger_count"], int)
        assert isinstance(row["is_incomplete"], bool)


def test_c4_method_a_rebasing_across_slice_boundary():
    """Verify C4 Method A rebasing sets v0_slice = prior trading day's close_equity
    (catching off-by-one normalization to iloc[0]).

    Hand derivation:
    - Ledger dates: 2009-12-30 (1.20), 2009-12-31 (1.25), 2010-01-04 (1.125),
      2010-01-05 (1.25), 2010-01-06 (1.35).
    - Slice 2 (2010-01-01..2010-01-06) uses v0_slice = 1.25 (2009-12-31 close):
      - Returns inside Slice 2: [-0.10, +1/9, +0.08].
      - CAGR = (1.35 / 1.25) ** (252 / 3) - 1 = (1.08 ** 84) - 1.
      - Max DD = (1.25 - 1.125) / 1.25 = 0.10 (whereas iloc[0] rebasing would give 0.0).
    """
    dates = ["2009-12-30", "2009-12-31", "2010-01-04", "2010-01-05", "2010-01-06"]
    strat_eq = [1.20, 1.25, 1.125, 1.25, 1.35]
    bench_eq = [1.10, 1.20, 1.26, 1.20, 1.32]
    strat_ledger = pd.DataFrame({"close_equity": strat_eq}, index=dates)
    bench_ledger = pd.DataFrame({"close_equity": bench_eq}, index=dates)

    c4 = compute_diagnostic_c4(
        strat_ledger,
        bench_ledger,
        slices=(("2009-12-30", "2009-12-31"), ("2010-01-01", "2010-01-06")),
        initial_equity=1.0,
    )
    assert len(c4["slices"]) == 2

    s2 = c4["slices"][1]
    r_s2 = np.array([-0.10, 1.0 / 9.0, 0.08])
    expected_cagr = (1.08 ** 84.0) - 1.0
    expected_vol = float(np.std(r_s2, ddof=1) * np.sqrt(252.0))
    expected_sharpe = float((np.mean(r_s2) / np.std(r_s2, ddof=1)) * np.sqrt(252.0))

    assert s2["trading_days"] == 3
    assert pytest.approx(s2["strategy_v0_slice"], abs=1e-12) == 1.25
    assert pytest.approx(s2["strategy_cagr"], rel=1e-12) == expected_cagr
    assert pytest.approx(s2["strategy_vol"], rel=1e-12) == expected_vol
    assert pytest.approx(s2["strategy_sharpe"], rel=1e-12) == expected_sharpe
    assert pytest.approx(s2["strategy_max_dd"], abs=1e-12) == 0.10
    assert pytest.approx(s2["benchmark_v0_slice"], abs=1e-12) == 1.20
    assert pytest.approx(s2["benchmark_cagr"], rel=1e-12) == ((1.32 / 1.20) ** 84.0) - 1.0


def test_c5_hand_derived_moments_normal_kurtosis_and_dsr_monotonic_in_m():
    """Verify C5 population moments (ddof=0, gamma_4=3.0 under symmetric normal kurtosis
    and skewed fat-tail case), exact NormalDist DSR formula, and strict decrease as M grows
    across M=(27, 39, 68).

    Hand derivation 1 (Normal kurtosis):
    - r = [-0.01, 0, 0, 0, 0, +0.01] + 0.002 -> mean=0.002, m2=0.0002/6, m3=0 -> gamma_3=0,
      m4=2e-8/6 -> gamma_4 = (2e-8/6) / (0.0002/6)^2 = 3.0 exactly;
      std(ddof=1) = sqrt(0.0002/5) = sqrt(0.00004), sr_daily = 0.002 / sqrt(0.00004) = sqrt(0.1).

    Hand derivation 2 (Skewed fat-tail):
    - r = [-0.03, 0.01, 0.01, 0.01, 0.02, 0.04] -> mean=0.01, d=[-0.04, 0, 0, 0, 0.01, 0.03].
    - m2 = 0.0026/6, m3 = -0.000036/6 = -6e-6, m4 = 0.00000338/6.
    - std(ddof=1) = sqrt(0.0026/5) = sqrt(0.00052), sr_daily = 0.01 / sqrt(0.00052).
    """
    r_norm = np.array([-0.01, 0.0, 0.0, 0.0, 0.0, 0.01]) + 0.002
    st_norm = compute_return_moments_and_daily_sharpe(r_norm)
    assert st_norm["T"] == 6
    assert pytest.approx(st_norm["gamma_3"], abs=1e-12) == 0.0
    assert pytest.approx(st_norm["gamma_4"], abs=1e-12) == 3.0
    assert pytest.approx(st_norm["sr_daily"], rel=1e-12) == math.sqrt(0.1)

    r_fat = np.array([-0.03, 0.01, 0.01, 0.01, 0.02, 0.04])
    st_fat = compute_return_moments_and_daily_sharpe(r_fat)
    m2 = 0.0026 / 6.0
    m3 = -0.000036 / 6.0
    m4 = 0.00000338 / 6.0
    expected_g3 = m3 / (m2 ** 1.5)
    expected_g4 = m4 / (m2 ** 2)
    expected_sr = 0.01 / math.sqrt(0.0026 / 5.0)
    assert pytest.approx(st_fat["gamma_3"], rel=1e-12) == expected_g3
    assert pytest.approx(st_fat["gamma_4"], rel=1e-12) == expected_g4
    assert pytest.approx(st_fat["sr_daily"], rel=1e-12) == expected_sr

    # Verify DSR formula against stdlib NormalDist and M=27, 39, 68
    v_sr = 1e-4
    nd = NormalDist()
    dsr_vals = []
    for m_val in (27, 39, 68):
        out = compute_deflated_sharpe_ratio(
            sr_hat=expected_sr,
            v_sr=v_sr,
            t_obs=6,
            gamma_3=expected_g3,
            gamma_4=expected_g4,
            m_trials=m_val,
        )
        sr0_manual = math.sqrt(v_sr) * (
            (1.0 - EULER_MASCHERONI_GAMMA) * nd.inv_cdf(1.0 - 1.0 / m_val)
            + EULER_MASCHERONI_GAMMA * nd.inv_cdf(1.0 - 1.0 / (m_val * math.e))
        )
        denom = math.sqrt(
            1.0 - expected_g3 * expected_sr + ((expected_g4 - 1.0) / 4.0) * (expected_sr ** 2)
        )
        dsr_manual = nd.cdf(((expected_sr - sr0_manual) * math.sqrt(5.0)) / denom)
        assert pytest.approx(out["sr_0"], rel=1e-12) == sr0_manual
        assert pytest.approx(out["dsr"], rel=1e-12) == dsr_manual
        dsr_vals.append(out["dsr"])

    assert dsr_vals[0] > dsr_vals[1] > dsr_vals[2]

    # End-to-end compute_diagnostic_c5 over 27 distinct synthetic ledgers
    dates = ["2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06", "2002-08-07", "2002-08-08"]
    base_ledgers: dict[tuple[float, int, float], pd.DataFrame] = {}
    idx = 0
    for tv in (0.08, 0.10, 0.12):
        for n_val in (20, 40, 60):
            for k_val in (0.07, 0.08, 0.09):
                idx += 1
                rets = r_fat + (idx * 0.0005)
                eq = np.cumprod(1.0 + rets)
                base_ledgers[(tv, n_val, k_val)] = pd.DataFrame({"close_equity": eq}, index=dates)

    c5 = compute_diagnostic_c5(base_ledgers, trial_counts=(27, 39, 68), initial_equity=1.0)
    assert c5["best_variant"]["variant"] == {"target_vol": 0.12, "N": 60, "K": 0.09}
    assert c5["center_variant"]["variant"] == {"target_vol": 0.10, "N": 40, "K": 0.08}
    assert c5["trial_breakdown"]["M_27"]["total"] == 27
    assert c5["trial_breakdown"]["M_39"]["total"] == 39
    assert c5["trial_breakdown"]["M_68"]["total"] == 68
    best_dsr = c5["best_variant"]["dsr_by_m"]
    assert best_dsr[27]["dsr"] > best_dsr[39]["dsr"] > best_dsr[68]["dsr"]
