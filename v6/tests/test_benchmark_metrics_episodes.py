"""100%-synthetic TDD tests for benchmark bisection, metrics, DSR, episodes, and v3 reference."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import v6.v3_reference as v3_ref
from v6.benchmark import evaluate_fixed_benchmark, solve_benchmark
from v6.diagnostics import (
    compute_demiguel_delta_cer_pp,
    compute_dsr,
    compute_jkm_delta_sr,
)
from v6.episodes import compute_episodes_and_tripwire
from v6.metrics import compute_sharpe
from v6.tests.conftest import (
    make_business_dates,
    make_synthetic_multi_asset_frames,
)
from v6.validation import sha256_file


def test_solve_benchmark_brackets_and_handles_out_of_range_and_range_index() -> None:
    dates, risky, cash_df = make_synthetic_multi_asset_frames(n_days=140, seed=31)
    for idx in range(80, 95):
        risky["SPY"].iloc[idx, :4] *= 0.85
        risky["GLD"].iloc[idx, :4] *= 0.90

    base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    res = solve_benchmark(risky, cash_df, base, target_max_dd=0.06, start_date=dates[40], rebalance_mode="daily_center_buffer")
    assert res["bracket_ok"] is True
    assert abs(res["bench_max_dd"] - 0.06) <= 0.0001 + 1e-12

    res_hi = solve_benchmark(risky, cash_df, base, target_max_dd=0.60, start_date=dates[40], rebalance_mode="daily_center_buffer")
    assert res_hi["bracket_ok"] is False
    assert res_hi["bracket_status"] == "EXCEEDS_UNMASKED_MAX_DD"

    # RangeIndex DataFrames accepted cleanly by evaluate_fixed_benchmark
    fixed = evaluate_fixed_benchmark(
        {t: df.reset_index() for t, df in risky.items()},
        cash_df.reset_index(),
        base,
        alpha=0.5,
        start_date=dates[40],
        rebalance_mode="daily_center_buffer",
    )
    assert fixed["trading_days"] == 100


def test_zero_std_eps_and_exact_dsr_raw_kurtosis() -> None:
    # Tiny float noise around constant -> ZERO_STD_EPS returns 0.0
    tiny = np.full(100, 1e-14)
    tiny[0] += 1e-15
    assert compute_sharpe(tiny) == 0.0

    r_ft = np.array([0.003, 0.004, 0.002, 0.0035, 0.0025, 0.003, 0.025, -0.015] * 25, dtype=float)
    mu = float(np.mean(r_ft))
    sd = float(np.std(r_ft, ddof=1))
    sr_d = mu / sd
    z_c = (r_ft - mu) / sd
    g3 = float(np.mean(z_c ** 3))
    g4 = float(np.mean(z_c ** 4))
    assert g4 > 4.0
    exp_z = (sr_d * math.sqrt(len(r_ft) - 1.0)) / math.sqrt(1.0 - g3 * sr_d + ((g4 - 1.0) / 4.0) * (sr_d ** 2))
    exp_psr = 0.5 * (1.0 + math.erf(exp_z / math.sqrt(2.0)))
    assert compute_dsr(r_ft, m_trials=1, prior_v_ann=0.0) == pytest.approx(exp_psr, abs=1e-12)
    assert compute_dsr(r_ft, m_trials=132, prior_v_ann=0.05) < exp_psr


def test_episodes_top_k_scope_and_jkm_cer() -> None:
    dates = make_business_dates("2020-01-02", 80)
    vals = np.full(80, 100.0)
    vals[2:8] = 85.0
    vals[15:20] = 88.0
    vals[30:35] = 92.0
    vals[45:47] = 98.0
    vals[55:57] = 99.0
    vals[65:67] = 99.0  # rank #5/#6 tie must NOT trip Top-3 tripwire
    res = compute_episodes_and_tripwire(pd.Series(vals, index=pd.Index(dates, name="date")), start_date=dates[5], initial_peak=1.0)
    assert res["tripwire_status"] == "CLEAR"
    assert res["top3_episodes"][0]["truncated"] is True

    vals_tie = vals.copy()
    vals_tie[15:20] = 85.0
    res_tie = compute_episodes_and_tripwire(pd.Series(vals_tie, index=pd.Index(dates, name="date")), start_date=dates[5], initial_peak=1.0)
    assert res_tie["tripwire_status"] == "FAIL_TIE_TRIPWIRE"

    rng = np.random.default_rng(5)
    ra = rng.normal(0.0005, 0.006, size=500)
    rb = rng.normal(0.0002, 0.006, size=500)
    jkm = compute_jkm_delta_sr(ra, rb)
    cer = compute_demiguel_delta_cer_pp(ra, rb)
    assert jkm["delta_sr"] > 0.0 and 0.0 <= jkm["p_value"] <= 1.0
    assert cer["gamma_2"] > 0.0


def test_v3_reference_handles_earlier_spy_inception(tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    dates, risky, cash_df = make_synthetic_multi_asset_frames(n_days=100, seed=42)
    spy_csv = tmp_path / "ref_spy.csv"
    shy_csv = tmp_path / "ref_shy.csv"
    risky["SPY"].reset_index().to_csv(spy_csv, index=False)
    cash_df.iloc[55:].reset_index().to_csv(shy_csv, index=False)

    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_SHA256", sha256_file(spy_csv))
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SHY_SHA256", sha256_file(shy_csv))
    with pytest.raises(ValueError, match="parity failure"):
        v3_ref.run_v3_spy_reference(spy_csv, shy_csv, start_date=dates[58])
