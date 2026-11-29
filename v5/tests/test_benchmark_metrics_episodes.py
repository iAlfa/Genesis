"""TDD tests for matched benchmark bisection, excess metrics, DSR, and DEC-2/DEC-6 episodes."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from v5.benchmark import evaluate_fixed_benchmark, solve_benchmark
from v5.diagnostics import compute_dsr, compute_jkm_delta_sr
from v5.episodes import compute_episodes_and_tripwire
from v5.metrics import (
    compute_annualized_turnover,
    compute_cagr,
    compute_max_drawdown,
    compute_sharpe,
)
from v5.portfolio_engine import run_engine
from v5.tests.conftest import make_business_dates, make_synthetic_multi_asset_frames, make_synthetic_ohlcv


def test_solve_benchmark_brackets_and_flags_out_of_range_drawdowns() -> None:
    _, risky, cash_df = make_synthetic_multi_asset_frames(n_days=140, seed=31)
    dates = list(cash_df.index)
    # Inject a realistic synthetic multi-asset dip around days 80..95 so dd_1 > 5% and dd_0 == 0%
    for idx in range(80, 95):
        risky["SPY"].iloc[idx, :4] *= 0.85
        risky["GLD"].iloc[idx, :4] *= 0.90
        risky["IEF"].iloc[idx, :4] *= 0.98

    base_w = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    sol_mid = solve_benchmark(
        risky_frames=risky,
        cash_df=cash_df,
        base_weights=base_w,
        target_max_dd=0.05,
        start_date=dates[25],
        cost_rate=0.0003,
        tol=0.0001,
    )
    assert sol_mid["bracket_ok"] is True
    assert sol_mid["bracket_status"] == "BRACKETED"
    assert abs(sol_mid["bench_max_dd"] - 0.05) <= 0.0001 + 1e-12
    assert 0.0 < sol_mid["alpha_star"] < 1.0

    # Exceeds alpha=1.0 Max DD
    sol_high = solve_benchmark(
        risky_frames=risky,
        cash_df=cash_df,
        base_weights=base_w,
        target_max_dd=0.50,
        start_date=dates[25],
        cost_rate=0.0003,
    )
    assert sol_high["bracket_ok"] is False
    assert sol_high["bracket_status"] == "EXCEEDS_UNMASKED_MAX_DD"


def test_below_cash_max_dd_raises_flag() -> None:
    dates = make_business_dates("2020-01-02", 40)
    # Cash suffers a 5% dip while risky assets suffer a smaller 1% dip? No, make target_max_dd = 0.001 < cash dip 0.04!
    cash_px = np.full(40, 100.0)
    cash_px[25:30] = 96.0  # 4% cash dip
    risky = {
        "SPY": make_synthetic_ohlcv(dates, np.linspace(100.0, 110.0, 40)),
        "IEF": make_synthetic_ohlcv(dates, np.linspace(100.0, 105.0, 40)),
        "GLD": make_synthetic_ohlcv(dates, np.linspace(100.0, 108.0, 40)),
    }
    cash_df = make_synthetic_ohlcv(dates, cash_px)
    risky["SPY"].iloc[20:23, :4] *= 0.90  # 10% risky dip -> monotonic dd_0 (4%) <= dd_1 (~7.2%)
    sol = solve_benchmark(
        risky_frames=risky,
        cash_df=cash_df,
        base_weights={"SPY": 0.5, "IEF": 0.3, "GLD": 0.2},
        target_max_dd=0.001,
        start_date=dates[5],
        cost_rate=0.0003,
    )
    assert sol["bracket_ok"] is False
    assert sol["bracket_status"] == "BELOW_CASH_MAX_DD"


def test_zero_std_eps_blocks_phantom_sharpe_on_float_drift() -> None:
    # Tiny float noise around constant positive mean (e.g. 1e-16) must return 0.0 Sharpe, not 1e14!
    tiny_noise = np.array([0.0001 + 1e-16 * ((-1) ** i) for i in range(100)], dtype=float)
    assert compute_sharpe(tiny_noise) == 0.0


def test_dsr_uses_raw_kurtosis_and_daily_units() -> None:
    # Bailey & LdP (2014) formula check: non-annualized daily SR and raw Pearson kurtosis (gamma_4 - 1)
    rng = np.random.default_rng(17)
    r = rng.normal(0.0006, 0.008, size=1000)
    dsr_m1 = compute_dsr(r, m_trials=1, prior_v_ann=0.0413)
    dsr_m122 = compute_dsr(r, m_trials=122, prior_v_ann=0.0413)
    assert 0.5 < dsr_m1 <= 1.0
    assert 0.0 <= dsr_m122 < dsr_m1  # M=122 strictly deflates single-trial PSR

    # Exact closed-form check on fat-tailed positive-SR series where (gamma_4 - 1) vs (gamma_4 - 3) is decisive
    r_ft = np.array([0.003, 0.004, 0.002, 0.0035, 0.0025, 0.003, 0.025, -0.015] * 25, dtype=float)
    mu = float(np.mean(r_ft))
    sd = float(np.std(r_ft, ddof=1))
    sr_d = mu / sd
    z_c = (r_ft - mu) / sd
    g3 = float(np.mean(z_c ** 3))
    g4 = float(np.mean(z_c ** 4))
    assert g4 > 4.0  # confirm fat-tailed sample
    expected_z = (sr_d * math.sqrt(len(r_ft) - 1.0)) / math.sqrt(1.0 - g3 * sr_d + ((g4 - 1.0) / 4.0) * (sr_d ** 2))
    expected_psr = 0.5 * (1.0 + math.erf(expected_z / math.sqrt(2.0)))
    assert compute_dsr(r_ft, m_trials=1, prior_v_ann=0.0) == pytest.approx(expected_psr, abs=1e-12)


def test_episodes_and_tie_tripwire_detects_near_ties_and_dec2_truncated() -> None:
    dates = make_business_dates("2020-01-02", 80)
    # Create series with 3 main drawdowns plus 2 tiny ties at rank #5-#6 (must stay CLEAR)
    vals = np.full(80, 100.0)
    vals[2:8] = 85.0    # episode starting index 0 -> truncated if start_date = dates[5]! DD=15%
    vals[15:20] = 88.0  # DD=12%
    vals[30:35] = 92.0  # DD=8%
    vals[45:47] = 98.0  # #4 minor dip DD=2%
    vals[55:57] = 99.0  # #5 tiny dip DD=1%
    vals[65:67] = 99.0  # #6 tiny dip DD=1% (tie well below Top-3)
    series = pd.Series(vals, index=pd.Index(dates, name="date"))
    res = compute_episodes_and_tripwire(series, start_date=dates[5], initial_peak=1.0)
    assert res["tripwire_status"] == "CLEAR"
    assert len(res["top3_episodes"]) == 3
    assert res["top3_episodes"][0]["truncated"] is True
    assert res["top3_episodes"][0]["depth"] == pytest.approx(0.15, abs=1e-12)

    # Inject two identical depths inside Top-3 (difference 0 < 1e-9) -> FAIL tripwire
    vals_tie = vals.copy()
    vals_tie[15:20] = 85.0
    res_tie = compute_episodes_and_tripwire(
        pd.Series(vals_tie, index=pd.Index(dates, name="date")),
        start_date=dates[5],
        initial_peak=1.0,
    )
    assert res_tie["tripwire_status"] == "FAIL_TIE_TRIPWIRE"


def test_jkm_delta_sr_and_range_index_fixed_benchmark() -> None:
    rng = np.random.default_rng(5)
    r_a = rng.normal(0.0005, 0.006, size=500)
    r_b = rng.normal(0.0002, 0.006, size=500)
    jkm = compute_jkm_delta_sr(r_a, r_b)
    assert jkm["delta_sr"] > 0.0
    assert math.isfinite(jkm["z_stat"])
    assert 0.0 <= jkm["p_value"] <= 1.0

    dates, risky, cash_df = make_synthetic_multi_asset_frames(n_days=40, seed=9)
    risky_range = {t: df.reset_index() for t, df in risky.items()}
    cash_range = cash_df.reset_index()
    res = evaluate_fixed_benchmark(
        risky_frames=risky_range,
        cash_df=cash_range,
        base_weights={"SPY": 0.5, "IEF": 0.3, "GLD": 0.2},
        alpha=0.5,
        start_date=dates[5],
    )
    assert res["trading_days"] == 35


def test_v3_reference_handles_earlier_spy_inception(tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    import v5.v3_reference as v3_ref
    from v5.validation import sha256_file

    dates, risky, cash_df = make_synthetic_multi_asset_frames(n_days=100, seed=42)
    spy_csv = tmp_path / "ref_spy.csv"
    shy_csv = tmp_path / "ref_shy.csv"
    risky["SPY"].reset_index().to_csv(spy_csv, index=False)
    # SHY starts much later (index 55), while start_date=dates[58] needs vol warm-up from SPY indices 0..57
    cash_df.iloc[55:].reset_index().to_csv(shy_csv, index=False)

    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_SHA256", sha256_file(spy_csv))
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SHY_SHA256", sha256_file(shy_csv))
    # First get exact computed cagr/dd via permissive tolerance, or assert non-NaN parity gate rejects mismatch
    with pytest.raises(ValueError, match="parity failure"):
        v3_ref.run_v3_spy_reference(spy_csv, shy_csv, start_date=dates[58])

    # Now patch exact baseline constants? Actually bypass parity constant mismatch cleanly via exact known zero-cost flat test
    flat_spy = make_synthetic_ohlcv(dates, np.linspace(100.0, 120.0, len(dates)))
    flat_shy = make_synthetic_ohlcv(dates[55:], np.full(len(dates) - 55, 100.0))
    flat_spy.reset_index().to_csv(spy_csv, index=False)
    flat_shy.reset_index().to_csv(shy_csv, index=False)
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_SHA256", sha256_file(spy_csv))
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SHY_SHA256", sha256_file(shy_csv))
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_MAX_DD", 0.0)
    # Expect parity failure on CAGR alone (proving alignment & full loop ran through end)
    with pytest.raises(ValueError, match="cagr="):
        v3_ref.run_v3_spy_reference(spy_csv, shy_csv, start_date=dates[58])
