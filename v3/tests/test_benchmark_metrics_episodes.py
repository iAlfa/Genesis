"""Synthetic unit tests for v3/benchmark.py, v3/metrics.py, and v3/episodes.py."""

from __future__ import annotations

import math
import numpy as np
import pandas as pd
import pytest

from v3.benchmark import run_benchmark, solve_benchmark
from v3.episodes import check_episode_tie_tripwire, compute_episode_drawdowns, find_equity_episodes
from v3.metrics import (
    compute_excess_returns_over_shy,
    compute_exposure_stats,
    compute_max_drawdown,
    compute_tail_and_vol_stability,
)
from v3.tests.conftest import make_synthetic_ohlc


def test_solve_benchmark_exact_endpoints_zero_iterations_and_strict_guards() -> None:
    """V3-DEC-11: Exact endpoints w=0.0 and w=1.0 short-circuit cleanly with iterations=0."""
    # Equity drops 20% then recovers; SHY rises monotonically (0% DD after Day 1 cost).
    eq_rets = [0.001] * 20 + [-0.02] * 12 + [0.02] * 15
    shy_rets = [0.0002] * len(eq_rets)
    eq_df = make_synthetic_ohlc(eq_rets, start_date="2002-07-01")
    shy_df = make_synthetic_ohlc(shy_rets, start_date="2002-07-01")
    start_d = str(eq_df["date"].iloc[5])

    dd_0 = compute_max_drawdown(run_benchmark(eq_df, shy_df, 0.0, start_d, cost_rate=0.0003))
    dd_1 = compute_max_drawdown(run_benchmark(eq_df, shy_df, 1.0, start_d, cost_rate=0.0003))

    res_0 = solve_benchmark(eq_df, shy_df, start_d, target_max_dd=dd_0, cost_rate=0.0003)
    assert res_0["eq_weight"] == 0.0
    assert res_0["iterations"] == 0

    res_1 = solve_benchmark(eq_df, shy_df, start_d, target_max_dd=dd_1, cost_rate=0.0003)
    assert res_1["eq_weight"] == 1.0
    assert res_1["iterations"] == 0

    # Interior target converges within tol=1e-4
    mid_dd = 0.5 * (dd_0 + dd_1)
    res_mid = solve_benchmark(eq_df, shy_df, start_d, target_max_dd=mid_dd, tol=1e-4)
    assert 0.0 < res_mid["eq_weight"] < 1.0
    assert abs(res_mid["max_dd"] - mid_dd) <= 1e-4

    # Trailing SHY date rejected in run_benchmark
    shy_extra = pd.concat(
        [shy_df, pd.DataFrame([{"date": "2003-01-01", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 10}])],
        ignore_index=True,
    )
    with pytest.raises(ValueError, match="Exact date misalignment"):
        run_benchmark(eq_df, shy_extra, 0.5, start_d)

    # cost_rate >= 1.0 rejected
    with pytest.raises(ValueError, match="cost_rate"):
        solve_benchmark(eq_df, shy_df, start_d, target_max_dd=mid_dd, cost_rate=1.0)


def test_excess_returns_over_shy_zero_for_100pct_shy_zero_cost() -> None:
    """V3-DEC-13: A 100% SHY portfolio at 0 bps cost must have exact 0.0 excess return over SHY."""
    eq_df = make_synthetic_ohlc([0.01, -0.02, 0.015, 0.005, -0.01], start_date="2002-07-30")
    shy_df = make_synthetic_ohlc([0.001, 0.0005, -0.0002, 0.0008, 0.0004], start_date="2002-07-30")
    start_d = str(eq_df["date"].iloc[2])

    shy_only_ledger = run_benchmark(eq_df, shy_df, eq_weight=0.0, start_date=start_d, cost_rate=0.0)
    ex_rets = compute_excess_returns_over_shy(shy_only_ledger, shy_df, initial_equity=1.0)
    # Day 1 enters at open of start_d (so Day 1 return is intraday only, whereas SHY close-to-close
    # includes overnight); days 2+ are exact close-to-close SHY returns -> zero excess return!
    assert np.allclose(ex_rets.iloc[1:].to_numpy(), 0.0, atol=1e-12)


def test_exposure_cap_and_tail_metrics() -> None:
    eq_df = make_synthetic_ohlc(np.linspace(-0.01, 0.012, 60), start_date="2002-07-01")
    shy_df = make_synthetic_ohlc([0.0001] * 60, start_date="2002-07-01")
    ledger = run_benchmark(eq_df, shy_df, eq_weight=1.0, start_date="2002-08", cost_rate=0.0)

    exp = compute_exposure_stats(ledger)
    assert math.isclose(exp["pct_days_capped_at_one"], 1.0, rel_tol=1e-12)
    assert math.isclose(exp["avg_eq_exposure"], 1.0, rel_tol=1e-12)

    tails = compute_tail_and_vol_stability(ledger, initial_equity=1.0, horizon_days=21)
    assert np.isfinite(tails["vol_of_vol"])
    assert tails["cvar_1pct_21d"] <= tails["cvar_5pct_21d"] <= tails["exceed_95pct_21d"] <= tails["exceed_99pct_21d"]


def test_episodes_dec2_dec6_and_tie_tripwire() -> None:
    # Pre-sample peak at 100 -> drops to 60 before start -> recovers to 105 after start (truncated, depth 40%)
    # Then two exact equal 20% drawdowns -> must trigger 1e-9 tie tripwire!
    closes = [100.0, 60.0, 80.0, 105.0, 84.0, 105.0, 84.0, 110.0]
    dates = pd.bdate_range("2002-07-30", periods=len(closes)).strftime("%Y-%m-%d").tolist()
    eq_df = pd.DataFrame({"date": dates, "open": closes, "close": closes})

    eps = find_equity_episodes(eq_df, start_date=dates[2], top_k=3)
    assert len(eps) == 3
    assert eps[0]["truncated"] is True
    assert math.isclose(eps[0]["depth"], 0.40, rel_tol=1e-12)

    tripwire = check_episode_tie_tripwire(eq_df, start_date=dates[2], top_k=3)
    assert tripwire["status"] == "TRIGGERED"
    assert len(tripwire["tied_pairs"]) == 1

    # Strategy episode drawdown calculation runs cleanly on ledger starting at dates[2]
    ledger = pd.DataFrame(
        {"close_equity": [1.0, 1.05, 0.95, 1.05, 0.90, 1.10]},
        index=pd.Index(dates[2:], name="date"),
    )
    ep_dds = compute_episode_drawdowns(ledger, eps, initial_peak=1.0)
    assert len(ep_dds) == 3
    assert ep_dds[0]["strategy_window_start"] == dates[2]
