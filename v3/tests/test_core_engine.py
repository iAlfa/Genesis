"""Synthetic unit tests for v3/validation.py, v3/vol_signal.py, and v3/portfolio_engine.py."""

from __future__ import annotations

import math
import numpy as np
import pandas as pd
import pytest

from v3.portfolio_engine import LEDGER_COLUMNS, run_portfolio_engine
from v3.tests.conftest import make_synthetic_ohlc
from v3.vol_signal import compute_realized_volatility, compute_vol_target_weights


def test_zero_mean_rms_captures_steady_crash_more_strongly_than_demeaned_std() -> None:
    """V3-DEC-12: Constant -1% daily crash has 0 demeaned std but non-zero RMS vol."""
    df = make_synthetic_ohlc([-0.01] * 25, start_date="2002-01-02")
    closes = df.set_index("date")["close"]

    rms_vol = compute_realized_volatility(closes, window=20, demean=False)
    std_vol = compute_realized_volatility(closes, window=20, demean=True)

    # First 20 entries (index 0..19) are NaN; index 20 is the first valid 20-return window.
    assert rms_vol.iloc[:20].isna().all()
    expected_rms = 0.01 * math.sqrt(252.0)
    assert math.isclose(float(rms_vol.iloc[20]), expected_rms, rel_tol=1e-12)
    assert math.isclose(float(std_vol.iloc[20]), 0.0, abs_tol=1e-12)

    # Under zero-mean RMS, target_vol=0.08 de-risks cleanly instead of staying capped at 1.0.
    w_rms = compute_vol_target_weights(closes, target_vol=0.08, window=20, demean=False)
    w_std = compute_vol_target_weights(closes, target_vol=0.08, window=20, demean=True)
    assert math.isclose(float(w_rms["target_eq_weight"].iloc[20]), 0.08 / expected_rms, rel_tol=1e-12)
    assert float(w_std["target_eq_weight"].iloc[20]) == 1.0


def test_vol_signal_rejects_non_finite_and_invalid_inputs() -> None:
    s = pd.Series([100.0, np.inf, 102.0], index=["2002-01-02", "2002-01-03", "2002-01-04"])
    with pytest.raises(ValueError, match="non-finite"):
        compute_realized_volatility(s, window=2)

    s_good = pd.Series([100.0, 101.0, 102.0], index=["2002-01-02", "2002-01-03", "2002-01-04"])
    with pytest.raises(ValueError, match="finite"):
        compute_vol_target_weights(s_good, target_vol=float("inf"), window=2)
    with pytest.raises(ValueError, match="boolean"):
        compute_vol_target_weights(s_good, target_vol=True, window=2)  # type: ignore[arg-type]


def test_portfolio_engine_exact_two_step_accounting_and_buffer_boundary() -> None:
    """Verify Day 1 cost, overnight drift, 5 pp buffer (<= holds, > trades), and intraday mark."""
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05"]
    eq_df = pd.DataFrame(
        {
            "date": dates,
            "open": [100.0, 100.0, 100.0, 100.0],
            "close": [100.0, 100.0, 100.0, 110.0],
        }
    )
    shy_df = pd.DataFrame(
        {
            "date": dates,
            "open": [50.0, 50.0, 50.0, 50.0],
            "close": [50.0, 50.0, 50.0, 50.0],
        }
    )
    # Signal on 2002-07-31 = 0.60 -> Day 1 open trades to 0.60.
    # Signal on 2002-08-01 = 0.65 -> diff is exact 0.05 (must NOT trade due to REBALANCE_EPS).
    # Signal on 2002-08-02 = 0.66 -> diff is 0.06 > 0.05 (MUST trade).
    weights = pd.Series([0.60, 0.65, 0.66, 0.66], index=dates)

    ledger = run_portfolio_engine(
        eq_df,
        shy_df,
        weights,
        start_date="2002-08-01",
        rebalance_buffer=0.05,
        cost_rate=0.001,  # 10 bps for easy hand arithmetic
        initial_equity=1.0,
        fill_delay=1,
    )
    assert tuple(ledger.columns) == LEDGER_COLUMNS
    assert len(ledger) == 3

    # Day 1: cost = 0.001 * 1.0 = 0.001; open_post = 0.999; flat intraday -> close = 0.999
    assert bool(ledger.loc["2002-08-01", "traded"]) is True
    assert ledger.loc["2002-08-01", "signal_date"] == "2002-07-31"
    assert math.isclose(float(ledger.loc["2002-08-01", "close_equity"]), 0.999, rel_tol=1e-12)

    # Day 2: exact 0.05 delta must NOT trade
    assert bool(ledger.loc["2002-08-02", "traded"]) is False
    assert float(ledger.loc["2002-08-02", "trade_cost"]) == 0.0
    assert math.isclose(float(ledger.loc["2002-08-02", "open_post_eq_weight"]), 0.60, rel_tol=1e-12)

    # Day 3: 0.06 delta trades; notional = 2 * 0.06 * 0.999; cost = 0.001 * notional
    expected_notional = 2.0 * 0.06 * 0.999
    expected_cost = 0.001 * expected_notional
    expected_open_post = 0.999 - expected_cost
    # Intraday equity +10% on 0.66 sleeve, SHY 0% on 0.34 sleeve
    expected_close = expected_open_post * (0.66 * 1.10 + 0.34 * 1.0)
    assert bool(ledger.loc["2002-08-05", "traded"]) is True
    assert math.isclose(float(ledger.loc["2002-08-05", "traded_notional"]), expected_notional, rel_tol=1e-12)
    assert math.isclose(float(ledger.loc["2002-08-05", "close_equity"]), expected_close, rel_tol=1e-12)


def test_portfolio_engine_fill_delay_2_and_monthly_mode() -> None:
    dates = ["2002-07-30", "2002-07-31", "2002-08-01", "2002-08-30", "2002-09-02"]
    eq_df = pd.DataFrame({"date": dates, "open": [100.0] * 5, "close": [100.0] * 5})
    shy_df = pd.DataFrame({"date": dates, "open": [50.0] * 5, "close": [50.0] * 5})
    weights = pd.Series([0.20, 0.50, 0.80, 0.90, 0.40], index=dates)

    # fill_delay=2 uses 2002-07-30 signal (0.20) on 2002-08-01
    led_fd2 = run_portfolio_engine(eq_df, shy_df, weights, start_date="2002-08", fill_delay=2)
    assert led_fd2.loc["2002-08-01", "signal_date"] == "2002-07-30"
    assert math.isclose(float(led_fd2.loc["2002-08-01", "target_eq_weight"]), 0.20)

    # Monthly mode trades ONLY on Day 1 (2002-08-01) and month boundary (2002-09-02), ignoring 2002-08-30
    led_mon = run_portfolio_engine(
        eq_df, shy_df, weights, start_date="2002-08", rebalance_buffer=0.0, rebalance_mode="monthly"
    )
    assert bool(led_mon.loc["2002-08-01", "traded"]) is True
    assert bool(led_mon.loc["2002-08-30", "traded"]) is False
    assert bool(led_mon.loc["2002-09-02", "traded"]) is True


def test_portfolio_engine_v3_dec11_strict_guards() -> None:
    """V3-DEC-11: Reject cost_rate >= 1.0, inf inputs, and extra trailing SHY dates."""
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    eq_df = pd.DataFrame({"date": dates, "open": [100.0] * 3, "close": [100.0] * 3})
    shy_df = pd.DataFrame({"date": dates, "open": [50.0] * 3, "close": [50.0] * 3})
    weights = pd.Series([0.5, 0.5, 0.5], index=dates)

    with pytest.raises(ValueError, match="cost_rate"):
        run_portfolio_engine(eq_df, shy_df, weights, start_date="2002-08", cost_rate=1.0)
    with pytest.raises(ValueError, match="finite"):
        run_portfolio_engine(eq_df, shy_df, weights, start_date="2002-08", cost_rate=float("inf"))

    # Extra trailing SHY date must fail (fixes v2 silent ignore)
    shy_extra = pd.DataFrame(
        {
            "date": dates + ["2002-08-05"],
            "open": [50.0] * 4,
            "close": [50.0] * 4,
        }
    )
    with pytest.raises(ValueError, match="Exact date misalignment"):
        run_portfolio_engine(eq_df, shy_extra, weights, start_date="2002-08")
