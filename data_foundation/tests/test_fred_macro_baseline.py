"""TDD unit tests for FRED + Ken French 64-year macro regime baseline."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from data_foundation.fred_macro_baseline import (
    compute_regime_summary,
    compute_synthetic_10y_treasury_returns,
    parse_fred_csv,
    parse_ken_french_daily_csv,
)


def test_parse_fred_csv_handles_missing_dots_and_sorts() -> None:
    raw = (
        "observation_date,DGS10\n"
        "2020-01-03,1.80\n"
        "2020-01-01,.\n"
        "2020-01-02,1.88\n"
    )
    s = parse_fred_csv(raw, "DGS10")
    assert list(s.index) == ["2020-01-02", "2020-01-03"]
    assert float(s.loc["2020-01-02"]) == pytest.approx(1.88)
    assert float(s.loc["2020-01-03"]) == pytest.approx(1.80)


def test_parse_ken_french_daily_csv_converts_percent_to_decimal() -> None:
    raw = (
        "This file was created by CMPT_ME_BEME_RETS using the 202609 CRSP database.\n"
        "\n"
        ",Mkt-RF,SMB,HML,RF\n"
        "19620102, -0.78,  0.20,  0.10, 0.010\n"
        "19620103,  0.50, -0.10,  0.05, 0.010\n"
        "\n"
        "Copyright 2026 Kenneth R. French\n"
    )
    df = parse_ken_french_daily_csv(raw)
    assert list(df.index) == ["1962-01-02", "1962-01-03"]
    assert float(df.loc["1962-01-02", "mkt_rf"]) == pytest.approx(-0.0078)
    assert float(df.loc["1962-01-02", "rf"]) == pytest.approx(0.0001)
    assert float(df.loc["1962-01-02", "mkt_total"]) == pytest.approx(-0.0077)
    assert float(df.loc["1962-01-03", "mkt_total"]) == pytest.approx(0.0051)


def test_synthetic_10y_treasury_return_flat_yield_equals_daily_carry() -> None:
    yields = pd.Series(
        [5.0, 5.0, 5.0],
        index=["2020-01-02", "2020-01-03", "2020-01-06"],
        name="DGS10",
    )
    rets = compute_synthetic_10y_treasury_returns(yields)
    assert list(rets.index) == ["2020-01-03", "2020-01-06"]
    # 1 calendar day carry at 5% par bond
    assert float(rets.loc["2020-01-03"]) == pytest.approx(0.05 * (1.0 / 365.0), rel=1e-3)
    # 3 calendar days (Fri -> Mon) carry at 5% par bond
    assert float(rets.loc["2020-01-06"]) == pytest.approx(0.05 * (3.0 / 365.0), rel=1e-3)


def test_synthetic_10y_treasury_return_yield_rise_matches_exact_par_bond_formula() -> None:
    yields = pd.Series([4.0, 5.0], index=["2020-01-02", "2020-01-03"], name="DGS10")
    rets = compute_synthetic_10y_treasury_returns(yields)
    # Exact 10y semiannual par bond (c=0.04) repriced at y=0.05 after 1 day (dt=1/365)
    c = 0.04
    y = 0.05
    n_rem = 2.0 * (10.0 - 1.0 / 365.0)
    price = (c / y) * (1.0 - (1.0 + y / 2.0) ** (-n_rem)) + (1.0 + y / 2.0) ** (-n_rem)
    expected = (price + c * (1.0 / 365.0)) - 1.0
    assert float(rets.loc["2020-01-03"]) == pytest.approx(expected, abs=1e-9)
    assert -0.085 < float(rets.loc["2020-01-03"]) < -0.070


def test_synthetic_10y_treasury_return_handles_zero_yield_boundary() -> None:
    yields = pd.Series([1.0, 0.0], index=["2020-01-02", "2020-01-03"], name="DGS10")
    rets = compute_synthetic_10y_treasury_returns(yields)
    val = float(rets.loc["2020-01-03"])
    assert math.isfinite(val)
    # Yield drop from 1% -> 0% lifts 10Y bond price by ~+10%
    assert 0.095 < val < 0.105


def test_compute_regime_summary_exact_metrics_and_correlation() -> None:
    dates = pd.bdate_range("2020-01-02", periods=252).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(42)
    eq = pd.Series(rng.normal(0.0005, 0.01, size=252), index=dates)
    # Positively correlated bond series
    bd = pd.Series(0.5 * eq.to_numpy() + rng.normal(0.0001, 0.003, size=252), index=dates)
    tbill_rate = pd.Series(np.full(252, 2.0), index=dates)  # 2% annual yield

    summary = compute_regime_summary(
        name="Synthetic Positive-Corr Era",
        start_date=dates[0],
        end_date=dates[-1],
        eq_ret=eq,
        bond_ret=bd,
        tbill_annual_pct=tbill_rate,
        cpi_monthly=None,
    )
    assert summary["trading_days"] == 252
    assert summary["stock_bond_corr"] > 0.5
    assert summary["eq_max_dd"] > 0.0
    assert summary["bond_max_dd"] >= 0.0
    assert summary["avg_tbill_yield_pct"] == pytest.approx(2.0)
