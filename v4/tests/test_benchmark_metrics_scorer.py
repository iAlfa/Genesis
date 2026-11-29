"""TDD Layer 2 synthetic tests for v4 metrics, benchmark solver, episodes, v3_reference, and scorer."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from v4.benchmark import run_scaled_benchmark, solve_benchmark
from v4.episodes import check_episode_tie_tripwire, compute_episode_drawdowns, find_series_episodes
from v4.metrics import (
    cagr_gap_pp,
    compute_annualized_turnover,
    compute_cagr,
    compute_excess_returns_over_cash,
    compute_max_drawdown,
    compute_multi_asset_exposure_stats,
    compute_sharpe_from_returns,
)
from v4.scorer import score_basket_gate2, score_global_gate2
from v4.trend_signal import compute_multi_asset_trend_weights
from v4.v3_reference import run_v3_spy_reference


def _make_dates(start: str, periods: int) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start=start, periods=periods)]


def _make_ohlc(dates: list[str], closes: np.ndarray | list[float], opens: np.ndarray | list[float] | None = None) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = c.copy() if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame(
        {
            "open": o,
            "high": np.maximum(o, c) * 1.002,
            "low": np.minimum(o, c) * 0.998,
            "close": c,
            "volume": np.full(len(c), 500_000.0),
        },
        index=pd.Index(dates, name="date"),
    )


def _make_synthetic_crash_basket(periods: int = 320) -> dict[str, pd.DataFrame]:
    """Synthetic 3-asset + BIL basket with a clean mid-sample drawdown so DD(alpha) is strictly increasing."""
    rng = np.random.default_rng(123)
    dates = _make_dates("2008-01-02", periods)
    rets_a = rng.normal(0.0005, 0.008, size=periods)
    rets_b = rng.normal(0.0004, 0.010, size=periods)
    rets_c = rng.normal(0.0003, 0.012, size=periods)
    # Inject synchronized drawdown in bars 120..150
    rets_a[120:150] = -0.007
    rets_b[120:150] = -0.009
    rets_c[120:150] = -0.011
    rets_bil = np.full(periods, 0.0001)

    frames: dict[str, pd.DataFrame] = {}
    for t, r in (("A", rets_a), ("B", rets_b), ("C", rets_c), ("BIL", rets_bil)):
        c = 100.0 * np.cumprod(1.0 + r)
        frames[t] = _make_ohlc(dates, c, c)
    return frames


def test_metrics_hand_verified_cagr_maxdd_excess_sr_and_exposure() -> None:
    """Verify CAGR, never-reset Max DD, excess returns over BIL, and exposure quantiles."""
    dates = ["2008-05-30", "2008-06-02", "2008-06-03", "2008-06-04", "2008-06-05"]
    # Strategy close_equity: 1.0 -> 1.10 -> 0.88 (20% DD from 1.10) -> 0.99 -> 1.21
    ledger = pd.DataFrame(
        {
            "signal_date": dates[0:4],
            "open_pre_equity": [1.0, 1.10, 0.88, 0.99],
            "traded": [True, False, False, False],
            "traded_notional": [1.0, 0.0, 0.0, 0.0],
            "trade_cost": [0.0005, 0.0, 0.0, 0.0],
            "open_post_equity": [0.9995, 1.10, 0.88, 0.99],
            "close_equity": [1.10, 0.88, 0.99, 1.21],
            "close_w_A": [0.4, 0.0, 0.4, 0.4],
            "close_w_B": [0.3, 0.0, 0.3, 0.3],
            "close_w_C": [0.3, 0.0, 0.3, 0.3],
            "close_w_BIL": [0.0, 1.0, 0.0, 0.0],
            "target_w_A": [0.4, 0.0, 0.4, 0.4],
            "target_w_B": [0.3, 0.0, 0.3, 0.3],
            "target_w_C": [0.3, 0.0, 0.3, 0.3],
            "target_w_BIL": [0.0, 1.0, 0.0, 0.0],
        },
        index=pd.Index(dates[1:], name="date"),
    )
    bil_df = _make_ohlc(dates, [100.0, 101.0, 102.01, 103.0301, 104.060401])  # +1%/day exact

    assert math.isclose(compute_max_drawdown(ledger, 1.0), 0.20, abs_tol=1e-12)
    assert math.isclose(compute_cagr(ledger, 1.0), (1.21 ** (252.0 / 4.0)) - 1.0, abs_tol=1e-12)
    assert math.isclose(cagr_gap_pp(0.08, 0.095), -1.5, abs_tol=1e-12)
    assert math.isclose(compute_annualized_turnover(ledger), (1.0 / 4.0) * 252.0, abs_tol=1e-12)

    ex = compute_excess_returns_over_cash(ledger, bil_df, initial_equity=1.0)
    # Day 1 r_p = +10%, r_bil = +1% -> r_ex = +9%
    assert math.isclose(float(ex.iloc[0]), 0.09, abs_tol=1e-12)
    assert math.isfinite(compute_sharpe_from_returns(ex))

    exp = compute_multi_asset_exposure_stats(ledger, ("A", "B", "C"), "BIL")
    assert math.isclose(exp["pct_days_all_cash"], 0.25, abs_tol=1e-12)
    assert math.isclose(exp["pct_days_all_risky_on"], 0.75, abs_tol=1e-12)
    assert math.isclose(exp["per_asset"]["A"]["mean_weight"], 0.30, abs_tol=1e-12)


def test_benchmark_bisection_endpoints_match_and_non_bracket_handling() -> None:
    """solve_benchmark matches target DD within 0.0001, short-circuits endpoints, and flags > dd_1."""
    prices = _make_synthetic_crash_basket(periods=240)
    sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=20, vol_window=20)
    unmasked = sig["unmasked_weights"]

    # Endpoint alpha=0.0 and alpha=1.0
    led_0 = run_scaled_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", alpha=0.0, cost_rate=0.0005)
    led_1 = run_scaled_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", alpha=1.0, cost_rate=0.0005)
    dd_0 = compute_max_drawdown(led_0)
    dd_1 = compute_max_drawdown(led_1)
    assert dd_1 > dd_0 + 0.05

    res_zero = solve_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", target_max_dd=dd_0, cost_rate=0.0005)
    assert res_zero["bracket_status"] == "OK"
    assert res_zero["alpha"] == 0.0
    assert res_zero["iterations"] == 0

    res_one = solve_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", target_max_dd=dd_1, cost_rate=0.0005)
    assert res_one["bracket_status"] == "OK"
    assert res_one["alpha"] == 1.0
    assert res_one["iterations"] == 0

    mid_target = 0.5 * (dd_0 + dd_1)
    res_mid = solve_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", target_max_dd=mid_target, cost_rate=0.0005)
    assert res_mid["bracket_status"] == "OK"
    assert abs(res_mid["matched_max_dd"] - mid_target) <= 0.0001
    assert 0.0 < res_mid["alpha"] < 1.0

    # Target > dd_1 must NOT silently clamp: must report EXCEEDS_UNMASKED_MAX_DD
    res_over = solve_benchmark(prices, unmasked, ("A", "B", "C"), "BIL", "2008-03-03", target_max_dd=min(0.95, dd_1 + 0.05), cost_rate=0.0005)
    assert res_over["bracket_status"] == "EXCEEDS_UNMASKED_MAX_DD"
    assert res_over["alpha"] is None


def test_episodes_dec2_pre_sample_peak_dec6_truncated_and_tie_tripwire() -> None:
    """DEC-2 initializes true pre-sample peak; DEC-6 keeps truncated episode; 1e-9 tie tripwire fires."""
    dates = _make_dates("2008-05-26", 12)
    # Peak at index 0 (100) before sample start index 4; trough 70 (-30%) at index 5; recovers to 105 at index 6
    # Second episode: 105 -> 84 (-20%) -> 110; third: 110 -> 88 (-20.0000000000%, tie within 1e-9!)
    closes = [100.0, 95.0, 90.0, 80.0, 75.0, 70.0, 105.0, 84.0, 110.0, 88.0, 112.0, 115.0]
    series = pd.Series(closes, index=pd.Index(dates, name="date"), dtype=float)

    eps = find_series_episodes(series, start_date=dates[4], top_k=3)
    assert len(eps) == 3
    assert eps[0]["truncated"] is True
    assert math.isclose(eps[0]["depth"], 0.30, abs_tol=1e-12)
    assert eps[0]["status"] == "RECOVERED"

    tripwire = check_episode_tie_tripwire(series, start_date=dates[4], top_k=3)
    assert tripwire["status"] == "TRIGGERED"

    # Break tie cleanly -> CLEAR
    closes_clear = list(closes)
    closes_clear[9] = 95.0  # -13.64% instead of -20%
    series_clear = pd.Series(closes_clear, index=pd.Index(dates, name="date"), dtype=float)
    assert check_episode_tie_tripwire(series_clear, start_date=dates[4], top_k=3)["status"] == "CLEAR"

    # Verify compute_episode_drawdowns aligns with synthetic ledger
    led = pd.DataFrame({"close_equity": closes_clear[4:]}, index=pd.Index(dates[4:], name="date"))
    ep_dds = compute_episode_drawdowns(led, find_series_episodes(series_clear, dates[4], top_k=2), initial_peak=closes_clear[4])
    assert len(ep_dds) == 2
    assert ep_dds[0]["window_local_dd"] >= 0.0


def test_v3_reference_synthetic_behavior_and_parity_guard() -> None:
    """Zero-import v3 reference engine runs cleanly on synthetic SPY/SHY and rejects parity mismatch."""
    dates = _make_dates("2002-05-01", 120)
    rng = np.random.default_rng(7)
    spy_c = 100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.012, size=120))
    shy_c = 100.0 * np.cumprod(1.0 + np.full(120, 0.0001))
    spy_df = _make_ohlc(dates, spy_c)
    shy_df = _make_ohlc(dates, shy_c)

    res = run_v3_spy_reference(
        spy_df=spy_df,
        shy_df=shy_df,
        start_date=dates[50],
        expected_cagr=None,
        expected_max_dd=None,
    )
    assert len(res["daily_returns"]) == 120 - 50
    assert math.isfinite(res["cagr"])
    assert 0.0 <= res["max_dd"] < 1.0

    # Deliberate wrong parity expectation must raise AssertionError / ValueError
    with pytest.raises(ValueError, match="parity"):
        run_v3_spy_reference(
            spy_df=spy_df,
            shy_df=shy_df,
            start_date=dates[50],
            expected_cagr=res["cagr"] + 0.05,
            expected_max_dd=res["max_dd"],
        )


def test_scorer_enforces_all_binding_gate2_rules_and_c3_diversification() -> None:
    """Gate 2 scorer requires BOTH baskets (18% primary / 25% OOS, >=7/9 plateau, stresses, tripwire) + C3 <= 0.30."""
    def _variant(l: int, n: int, gap: float, dd: float = 0.14, bracket_ok: bool = True) -> dict[str, object]:
        return {
            "lookback": l,
            "vol_window": n,
            "max_dd": dd,
            "cagr_gap_pp": gap,
            "bracket_status": "OK" if bracket_ok else "EXCEEDS_UNMASKED_MAX_DD",
        }

    grid_9_pass = [_variant(l, n, -0.5) for l in (126, 189, 252) for n in (20, 40, 60)]
    stress_ok = {"late_fill": {"max_dd": 0.15, "cagr_gap_pp": -0.2}, "doubled_cost": {"max_dd": 0.15, "cagr_gap_pp": -0.3}}
    trip_ok = {"status": "CLEAR", "min_adjacent_depth_diff": 0.01}

    p_score = score_basket_gate2("PRIMARY", grid_9_pass, stress_ok, trip_ok, max_dd_limit=0.18)
    assert p_score["basket_passed"] is True

    # OOS passes at 23% DD (<= 25%), still reports cleared_20pct = False transparently
    grid_oos = [_variant(l, n, 0.2, dd=0.23) for l in (126, 189, 252) for n in (20, 40, 60)]
    stress_oos = {"late_fill": {"max_dd": 0.235, "cagr_gap_pp": 0.4}, "doubled_cost": {"max_dd": 0.232, "cagr_gap_pp": 0.3}}
    o_score = score_basket_gate2("OOS", grid_oos, stress_oos, trip_ok, max_dd_limit=0.25)
    assert o_score["basket_passed"] is True
    assert o_score["centre_cleared_20pct_dd"] is False

    # Global PASS when corr <= 0.30
    g_pass = score_global_gate2(p_score, o_score, corr_primary_v3=0.12)
    assert g_pass["global_verdict"] == "PASS"
    assert g_pass["c3_diversification_passed"] is True

    # Global FAIL when corr > 0.30 (C3 fails even if both baskets pass!)
    g_fail_c3 = score_global_gate2(p_score, o_score, corr_primary_v3=0.31)
    assert g_fail_c3["global_verdict"] == "FAIL"
    assert g_fail_c3["c3_diversification_passed"] is False

    # Plateau FAIL when only 6/9 pass C2
    grid_6 = list(grid_9_pass)
    for idx in (0, 1, 2):
        grid_6[idx] = _variant(126, (20, 40, 60)[idx], 1.20)
    p_fail_plat = score_basket_gate2("PRIMARY", grid_6, stress_ok, trip_ok, max_dd_limit=0.18)
    assert p_fail_plat["basket_passed"] is False
    assert p_fail_plat["c2b_plateau_passed"] is False

    # Non-bracketed centre must FAIL C2a
    grid_nb = list(grid_9_pass)
    grid_nb[4] = _variant(189, 40, 0.0, dd=0.14, bracket_ok=False)
    p_fail_nb = score_basket_gate2("PRIMARY", grid_nb, stress_ok, trip_ok, max_dd_limit=0.18)
    assert p_fail_nb["basket_passed"] is False
    assert p_fail_nb["c2a_centre_gap_passed"] is False
