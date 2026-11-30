"""Synthetic tests for v8/benchmark.py, metrics.py, episodes.py, and v3_reference.py (TDD RED phase)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v8.benchmark import (
    compute_static_rp_weights,
    run_static_rp_benchmark,
    solve_dd_matched_alpha,
)
from v8.episodes import analyze_top3_episodes
from v8.metrics import compute_core_metrics, compute_dsr_tiers, compute_jkm_cer
from v8.tests.conftest import make_business_dates, make_gbm_basket, make_synthetic_ohlc
from v8.v3_reference import replay_frozen_v3_on_overlap


def test_static_rp_benchmark_asymmetric_vol_bisection_and_fail_closed() -> None:
    dates = make_business_dates("2018-01-02", 420)
    basket = make_gbm_basket(("A", "B", "C"), "SHV", dates, seed=77)
    p_w = {"A": 1.0 / 3.0, "B": 1.0 / 3.0, "C": 1.0 / 3.0}
    rp_w = compute_static_rp_weights(basket, ("A", "B", "C"), p_w, first_signal_date=dates[260], use_asymmetric_vol=True)
    assert np.allclose(rp_w.loc[dates[260]:].sum(axis=1).to_numpy(), 1.0, atol=1e-12)

    hi_res = run_static_rp_benchmark(
        basket, ("A", "B", "C"), "SHV", rp_w, alpha=1.0,
        active_start=dates[265], active_end=dates[-1],
    )
    target_dd = hi_res["max_dd"] * 0.55
    sol = solve_dd_matched_alpha(
        basket, ("A", "B", "C"), "SHV", rp_w, target_dd=target_dd,
        active_start=dates[265], active_end=dates[-1], tol=0.0001,
    )
    assert sol["bracket_ok"] is True
    assert abs(sol["bench_max_dd"] - target_dd) <= 0.0001

    # Exact CAGR & Max DD parity between compute_core_metrics and run_static_rp_benchmark on identical equity
    m_b = compute_core_metrics(hi_res["equity"], basket["SHV"]["close"], hi_res["total_turnover"], hi_res["total_ongoing_legs"])
    assert m_b["cagr"] == pytest.approx(hi_res["cagr"], abs=1e-14)
    assert m_b["max_dd"] == pytest.approx(hi_res["max_dd"], abs=1e-14)

    # Impossible DD above 100% static RP -> must fail closed with bracket_ok=False
    sol_bad = solve_dd_matched_alpha(
        basket, ("A", "B", "C"), "SHV", rp_w, target_dd=hi_res["max_dd"] + 0.25,
        active_start=dates[265], active_end=dates[-1],
    )
    assert sol_bad["bracket_ok"] is False

    # Bad alpha out of [0, 1] -> ValueError
    with pytest.raises(ValueError, match="alpha"):
        run_static_rp_benchmark(basket, ("A", "B", "C"), "SHV", rp_w, alpha=1.5, active_start=dates[265], active_end=dates[-1])


def test_metrics_dsr_episodes_and_v3_reference_happy_and_guard() -> None:
    dates = make_business_dates("2018-01-02", 320)
    # Deterministic equity curve with 3 clearly separated drawdowns (10%, 6%, 3%)
    eq = np.ones(320, dtype=float)
    eq[20:40] = np.linspace(1.0, 0.90, 20)
    eq[40:60] = np.linspace(0.90, 1.05, 20)
    eq[60:100] = 1.05
    eq[100:120] = np.linspace(1.05, 1.05 * 0.94, 20)
    eq[120:140] = np.linspace(1.05 * 0.94, 1.12, 20)
    eq[140:180] = 1.12
    eq[180:200] = np.linspace(1.12, 1.12 * 0.97, 20)
    eq[200:] = np.linspace(1.12 * 0.97, 1.25, 120)

    eq_s = pd.Series(eq, index=pd.Index(dates, name="date"))
    ep = analyze_top3_episodes(eq_s)
    assert ep["tripwire_status"] == "CLEAR"
    assert ep["top3_episodes"][0]["depth"] == pytest.approx(0.10, abs=1e-9)
    assert ep["top3_episodes"][1]["depth"] == pytest.approx(0.06, abs=1e-9)

    shv_s = pd.Series(np.linspace(100.0, 102.0, 320), index=eq_s.index)
    m = compute_core_metrics(eq_s, shv_s, total_turnover=1.2, total_ongoing_legs=20)
    assert m["max_dd"] == pytest.approx(0.10, abs=1e-9)
    assert m["annualized_turnover"] > 0.0
    assert m["traded_legs_per_yr"] > 0.0

    dsr = compute_dsr_tiers(eq_s.pct_change().dropna().to_numpy(), [0.4, 0.5, 0.6], m_trials=(10, 152))
    assert "M=152" in dsr["tiers"]["sampling_floor_1_over_Tm1"]

    jkm = compute_jkm_cer(eq_s, eq_s * 0.99, shv_s)
    assert "jkm" in jkm and "cer_pp" in jkm

    # v3_reference happy path + first_idx < 1 guard
    rng = np.random.default_rng(5)
    spy_c = 100.0 * np.cumprod(1.0 + np.clip(0.0004 + rng.normal(0.0, 0.011, 320), -0.1, 0.1))
    shy_c = 100.0 * np.cumprod(1.0 + np.full(320, 0.00005))
    spy_df = make_synthetic_ohlc(dates, spy_c)
    shy_df = make_synthetic_ohlc(dates, shy_c)
    v3_out = replay_frozen_v3_on_overlap(spy_df, shy_df, overlap_dates=pd.Index(dates[100:], name="date"))
    assert len(v3_out["equity"]) == 220
    assert float(v3_out["equity"].iloc[0]) == pytest.approx(1.0, abs=1e-12)

    with pytest.raises(ValueError, match="first_idx|warm-up"):
        replay_frozen_v3_on_overlap(spy_df, shy_df, overlap_dates=pd.Index(dates[0:10], name="date"))
