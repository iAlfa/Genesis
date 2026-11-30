"""100%-synthetic TDD tests for v7 static Equal-Risk benchmark, metrics, episodes, and v3 reference."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v7 import v3_reference as v3_ref
from v7.benchmark import build_static_rp_weights, solve_benchmark
from v7.episodes import compute_episodes_and_tripwire
from v7.metrics import compute_deflated_sharpe_ratio, compute_sharpe
from v7.tests.conftest import (
    SYNTH_PRIMARY_PILLAR_WEIGHTS,
    make_business_dates,
    make_synthetic_12asset_frames,
    make_synthetic_ohlcv,
)
from v7.validation import sha256_file


def test_static_rp_benchmark_bisection_and_fail_closed_bounds() -> None:
    dates, risky, cash = make_synthetic_12asset_frames(n_days=140, seed=12)
    rp_w = build_static_rp_weights(risky, SYNTH_PRIMARY_PILLAR_WEIGHTS, vol_window=40)
    np.testing.assert_allclose(rp_w.iloc[40:].sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert (rp_w.iloc[40:].to_numpy() > 0.0).all()

    res_hi = solve_benchmark(risky, cash, SYNTH_PRIMARY_PILLAR_WEIGHTS, target_max_dd=0.90, start_date=dates[65], cash_ticker="SHV")
    assert res_hi["bracket_ok"] is False
    assert res_hi["bracket_status"] == "EXCEEDS_UNMASKED_MAX_DD"

    mid_dd = 0.5 * (res_hi["dd_at_0"] + res_hi["dd_at_1"])
    res_ok = solve_benchmark(risky, cash, SYNTH_PRIMARY_PILLAR_WEIGHTS, target_max_dd=mid_dd, start_date=dates[65], cash_ticker="SHV")
    assert res_ok["bracket_ok"] is True
    assert abs(res_ok["bench_max_dd"] - mid_dd) <= 0.0001 + 1e-12

    # max_iter=1 with impossible tolerance must fail closed
    res_fail = solve_benchmark(
        risky, cash, SYNTH_PRIMARY_PILLAR_WEIGHTS, target_max_dd=mid_dd, start_date=dates[65], tol=1e-9, max_iter=1, cash_ticker="SHV"
    )
    assert res_fail["bracket_status"] == "MAX_ITER_REACHED"
    assert res_fail["bracket_ok"] is False


def test_metrics_dsr_episodes_and_v3_reference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flat = pd.Series(np.zeros(50), index=make_business_dates("2020-01-02", 50))
    assert compute_sharpe(flat) == 0.0

    rng = np.random.default_rng(7)
    r = pd.Series(rng.normal(0.0004, 0.008, 400), index=make_business_dates("2020-01-02", 400))
    dsr_m1 = compute_deflated_sharpe_ratio(r, n_trials=1, sr_variance_ann=0.05)
    dsr_m142 = compute_deflated_sharpe_ratio(r, n_trials=142, sr_variance_ann=0.05)
    assert 0.0 <= dsr_m142 <= dsr_m1 <= 1.0

    # Episode tripwire triggers on near-equal top-3 depths
    d = make_business_dates("2020-01-02", 12)
    eq_tie = pd.Series([1.0, 0.90, 1.0, 0.90 + 1e-11, 1.0, 0.95, 1.0, 0.98, 1.0, 1.01, 1.02, 1.03], index=pd.Index(d, name="date"))
    ep = compute_episodes_and_tripwire(eq_tie, d[0], initial_peak=1.0)
    assert ep["tripwire_status"] == "TRIPPED"
    assert len(ep["top3_episodes"]) == 3

    # v3 reference handles earlier SPY inception cleanly
    spy_dates = make_business_dates("2002-05-01", 100)
    shy_dates = spy_dates[30:]
    spy_df = make_synthetic_ohlcv(spy_dates, 100.0 * (1.001 ** np.arange(100)) * np.where(np.arange(100) % 2 == 0, 1.005, 0.995))
    shy_df = make_synthetic_ohlcv(shy_dates, 100.0 * (1.0001 ** np.arange(len(shy_dates))))
    p_spy, p_shy = tmp_path / "ref_spy.csv", tmp_path / "ref_shy.csv"
    spy_df.reset_index().to_csv(p_spy, index=False)
    shy_df.reset_index().to_csv(p_shy, index=False)
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_SHA256", sha256_file(p_spy))
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SHY_SHA256", sha256_file(p_shy))
    # first_idx == 0 must fail closed before lookahead wrap-around
    monkeypatch.setattr(v3_ref, "FROZEN_V3_START", shy_dates[0])
    with pytest.raises(ValueError, match="requires >= 1 prior bar"):
        v3_ref.run_v3_spy_reference(p_spy, p_shy)

    monkeypatch.setattr(v3_ref, "FROZEN_V3_START", shy_dates[15])
    with pytest.raises(ValueError, match="v3 reference parity failure"):
        v3_ref.run_v3_spy_reference(p_spy, p_shy)

    # Happy path with matched synthetic parity constants
    cagr_probe, dd_probe = None, None
    try:
        v3_ref.run_v3_spy_reference(p_spy, p_shy)
    except ValueError as exc:
        msg = str(exc)
        cagr_probe = float(msg.split("cagr=")[1].split(" ")[0])
        dd_probe = float(msg.split("max_dd=")[1].split(" ")[0])
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_CAGR", cagr_probe)
    monkeypatch.setattr(v3_ref, "FROZEN_V3_SPY_MAX_DD", dd_probe)
    ok_res = v3_ref.run_v3_spy_reference(p_spy, p_shy)
    assert ok_res["cagr"] == pytest.approx(cagr_probe, abs=1e-6)
    assert len(ok_res["daily_returns"]) == len(shy_dates) - 15
    assert math.isfinite(dsr_m142)
