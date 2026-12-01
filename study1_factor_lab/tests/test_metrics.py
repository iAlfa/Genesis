"""TDD tests for Study No. 1 empirical metrics, ensembles, costs, and crash diagnostics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from study1_factor_lab.metrics import (
    apply_annual_cost_haircut,
    build_monthly_rebalanced_portfolio,
    build_sma_timing_baseline,
    build_vol_target_baseline,
    compute_crash_metrics,
    compute_series_metrics,
    find_top_drawdowns,
)


def test_compute_series_metrics_constant_return() -> None:
    dates = pd.bdate_range("2020-01-01", periods=252).strftime("%Y-%m-%d").tolist()
    rets = pd.Series(np.full(252, 0.001), index=dates)
    rf = pd.Series(np.full(252, 0.0002), index=dates)
    m = compute_series_metrics(rets, rf)
    assert m["cagr"] == pytest.approx((1.001**252) - 1.0, rel=1e-9)
    assert m["max_dd"] == pytest.approx(0.0)
    assert m["ann_vol"] == pytest.approx(0.0)
    assert m["excess_sharpe"] == pytest.approx(0.0)


def test_compute_series_metrics_drawdown_and_duration() -> None:
    dates = ["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"]
    rets = pd.Series([0.0, 0.10, -0.20, 0.25, 0.0], index=dates)
    rf = pd.Series(np.zeros(5), index=dates)
    m = compute_series_metrics(rets, rf)
    assert m["max_dd"] == pytest.approx(0.20, rel=1e-9)
    assert m["max_dd_duration"] == 1


def test_monthly_rebalanced_portfolio_drifts_intra_month_and_resets() -> None:
    dates = ["2020-01-30", "2020-01-31", "2020-02-03"]
    df = pd.DataFrame(
        {
            "A": [1.00, 0.00, 0.10],
            "B": [0.00, 0.30, 0.00],
        },
        index=dates,
    )
    port = build_monthly_rebalanced_portfolio(df, {"A": 0.5, "B": 0.5})
    # Day 1 (2020-01-30): 0.5*1.0 + 0.5*0.0 = 0.50; end-of-day weights: A=(0.5*2)/1.5 = 2/3, B=1/3
    assert float(port.iloc[0]) == pytest.approx(0.50)
    # Day 2 (2020-01-31, same month): 2/3*0.0 + 1/3*0.30 = 0.10
    assert float(port.iloc[1]) == pytest.approx(0.10)
    # Day 3 (2020-02-03, new month): resets to 50/50 -> 0.5*0.10 + 0.5*0.0 = 0.05
    assert float(port.iloc[2]) == pytest.approx(0.05)


def test_apply_annual_cost_haircut_exact_compound_drag() -> None:
    dates = pd.bdate_range("2020-01-01", periods=252).strftime("%Y-%m-%d").tolist()
    rets = pd.Series(np.zeros(252), index=dates)
    net = apply_annual_cost_haircut(rets, annual_cost_rate=0.01)
    ending_nav = float((1.0 + net).prod())
    assert ending_nav == pytest.approx(0.99, rel=1e-9)


def test_crash_metrics_captures_conditional_stress_correlation() -> None:
    dates = pd.bdate_range("2020-01-01", periods=100).strftime("%Y-%m-%d").tolist()
    mkt_rf = pd.Series(np.linspace(0.02, -0.03, 100), index=dates)
    # Factor moves opposite to market specifically on stress days (< -1%), flat otherwise
    factor = pd.Series(
        [(-0.5 * m if m < -0.01 else 0.001) for m in mkt_rf],
        index=dates,
    )
    cm = compute_crash_metrics(factor, mkt_rf, stress_threshold=-0.01)
    assert cm["stress_days"] > 10
    assert cm["crash_corr_mkt"] < -0.90
    assert cm["stress_mean_daily"] > 0.0
    assert cm["stress_cum_return"] > 0.0


def test_find_top_drawdowns_returns_deepest_non_overlapping_episodes() -> None:
    dates = pd.bdate_range("2020-01-01", periods=7).strftime("%Y-%m-%d").tolist()
    # Peak at idx 1 (1.10), trough at idx 3 (0.88 -> -20%), recover at idx 4 (1.10),
    # then second drawdown idx 5 (-10%) unrecovered at idx 6
    rets = pd.Series([0.10, 0.0, -0.10, -0.1111111111, 0.25, -0.10, 0.0], index=dates)
    dds = find_top_drawdowns(rets, top_n=2)
    assert len(dds) == 2
    assert dds[0]["depth"] == pytest.approx(0.20, abs=1e-4)
    assert dds[0]["recovery_date"] == dates[4]
    assert dds[1]["depth"] == pytest.approx(0.10, abs=1e-4)
    assert dds[1]["recovery_date"] is None


def test_vol_target_and_sma_baselines_strictly_avoid_lookahead() -> None:
    dates = pd.bdate_range("2020-01-01", periods=260).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(7)
    mkt_rf = pd.Series(rng.normal(0.0004, 0.01, size=260), index=dates)
    rf = pd.Series(np.full(260, 0.0001), index=dates)
    mkt_tot = mkt_rf + rf

    vt_base, w_vt_base = build_vol_target_baseline(mkt_tot, rf, target_vol=0.08, window=40)
    sma_base, w_sma_base = build_sma_timing_baseline(mkt_tot, rf, sma_window=200)

    # Perturb the final day's return massively; weights up to the final day must be identical
    mkt_tot_pert = mkt_tot.copy()
    mkt_tot_pert.iloc[-1] = -0.50
    _, w_vt_pert = build_vol_target_baseline(mkt_tot_pert, rf, target_vol=0.08, window=40)
    _, w_sma_pert = build_sma_timing_baseline(mkt_tot_pert, rf, sma_window=200)

    assert np.allclose(w_vt_base.to_numpy(), w_vt_pert.to_numpy())
    assert np.allclose(w_sma_base.to_numpy(), w_sma_pert.to_numpy())
    assert len(vt_base) == 260
    assert len(sma_base) == 260
