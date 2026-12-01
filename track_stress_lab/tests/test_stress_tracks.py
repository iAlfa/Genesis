"""TDD tests for Track A, B, and C empirical stress-test engines."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from track_stress_lab.common import apply_annual_drag, compute_perf_metrics, parse_ken_french_first_table
from track_stress_lab.track_b_tsmom import simulate_tsmom
from track_stress_lab.track_c_statarb import simulate_xs_strategy


def test_compute_perf_metrics_exact_flat_and_drawdown() -> None:
    dates = pd.bdate_range("2020-01-01", periods=252).strftime("%Y-%m-%d").tolist()
    rets = pd.Series(np.full(252, 0.0005), index=dates)
    rf = pd.Series(np.full(252, 0.0001), index=dates)
    m = compute_perf_metrics(rets, rf)
    assert m["cagr"] == pytest.approx((1.0005**252) - 1.0, rel=1e-9)
    assert m["max_dd"] == pytest.approx(0.0)


def test_apply_annual_drag_and_ken_french_parser() -> None:
    dates = pd.bdate_range("2020-01-01", periods=252).strftime("%Y-%m-%d").tolist()
    zero_rets = pd.Series(np.zeros(252), index=dates)
    net = apply_annual_drag(zero_rets, 0.02)
    assert float((1.0 + net).prod()) == pytest.approx(0.98, rel=1e-9)

    raw = (
        "Desc\n"
        ",IndA,IndB\n"
        "20200102, 1.50, -99.99\n"
        "\n"
        ",IndA,IndB\n"
        "20200102, 99.0, 99.0\n"
    )
    df = parse_ken_french_first_table(raw)
    assert list(df.index) == ["2020-01-02"]
    assert float(df.loc["2020-01-02", "IndA"]) == pytest.approx(0.015)
    assert np.isnan(float(df.loc["2020-01-02", "IndB"]))


def test_track_b_tsmom_causal_and_cost_accounting() -> None:
    dates = pd.bdate_range("2018-01-01", periods=320).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(11)
    assets = pd.DataFrame(
        rng.normal(0.0003, 0.01, size=(320, 4)),
        index=dates,
        columns=["SPY", "TLT", "GLD", "DBC"],
    )
    rf = pd.Series(np.full(320, 0.0001), index=dates)

    res_lf = simulate_tsmom(assets, rf, allow_short=False, cost_bps=0.0)
    res_ls = simulate_tsmom(assets, rf, allow_short=True, cost_bps=0.0)
    res_ls_cost = simulate_tsmom(assets, rf, allow_short=True, cost_bps=10.0)

    # Long/Flat constraints
    assert (res_lf["weights"].to_numpy() >= -1e-12).all()
    assert (res_lf["weights"].sum(axis=1).to_numpy() <= 1.0 + 1e-9).all()

    # Long/Short gross exposure bounded <= 1.0
    assert (res_ls["weights"].abs().sum(axis=1).to_numpy() <= 1.0 + 1e-9).all()

    # Costs strictly reduce ending wealth when turnover > 0
    assert res_ls["turnover_ann"] > 0.0
    assert float((1.0 + res_ls_cost["returns"]).prod()) < float((1.0 + res_ls["returns"]).prod())

    # Strict no-lookahead: perturbing day t return cannot change day t weights
    assets_pert = assets.copy()
    assets_pert.iloc[-1, :] = -0.30
    res_pert = simulate_tsmom(assets_pert, rf, allow_short=True, cost_bps=0.0)
    assert np.allclose(res_ls["weights"].to_numpy(), res_pert["weights"].to_numpy())


def test_track_c_statarb_dollar_neutral_lag_and_cost() -> None:
    dates = pd.bdate_range("2018-01-01", periods=320).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(22)
    assets = pd.DataFrame(
        rng.normal(0.0002, 0.015, size=(320, 8)),
        index=dates,
        columns=[f"S{i}" for i in range(8)],
    )
    rf = pd.Series(np.full(320, 0.0001), index=dates)

    res_str_lag1 = simulate_xs_strategy(assets, rf, mode="reversal_5d", exec_lag=1, cost_bps=0.0)
    res_str_lag2 = simulate_xs_strategy(assets, rf, mode="reversal_5d", exec_lag=2, cost_bps=0.0)
    res_str_cost = simulate_xs_strategy(assets, rf, mode="reversal_5d", exec_lag=1, cost_bps=10.0)

    w = res_str_lag1["weights"].iloc[20:]
    assert np.allclose(w.sum(axis=1).to_numpy(), 0.0, atol=1e-12)
    assert np.allclose(w.abs().sum(axis=1).to_numpy(), 1.0, atol=1e-12)

    # Lag=2 differs from Lag=1 and has no lookahead
    assert not np.allclose(res_str_lag1["weights"].to_numpy(), res_str_lag2["weights"].to_numpy())
    assert float((1.0 + res_str_cost["returns"]).prod()) < float((1.0 + res_str_lag1["returns"]).prod())

    assets_pert = assets.copy()
    assets_pert.iloc[-1, :] = 0.25
    res_pert = simulate_xs_strategy(assets_pert, rf, mode="reversal_5d", exec_lag=1, cost_bps=0.0)
    assert np.allclose(res_str_lag1["weights"].to_numpy(), res_pert["weights"].to_numpy())
