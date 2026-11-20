"""Unit tests for v2/metrics.py (Section M and Amendment 6).

Every expected constant is hand-derived in comments without calling code under test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v2.kill_switch import KillSwitchPolicy
from v2.metrics import (
    cagr_gap_pp,
    compute_cagr,
    compute_ledger_metrics,
    compute_max_drawdown,
     compute_trigger_count,
    whipsaw_pp,
)
from v2.portfolio_engine import run_portfolio_engine


def _make_synthetic_adj_df(
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    """Create a valid adjusted OHLCV DataFrame from synthetic open and close lists."""
    highs = [max(o, c) * 1.005 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.995 for o, c in zip(opens, closes)]
    volumes = [1000000 for _ in dates]
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


def test_three_row_ledger_cagr_and_max_dd():
    """Verify CAGR and never-reset max DD on a 3-row ledger with hand-derived constants.

    Hand derivation:
    - T = 3, V0 = 1.0, initial_peak = 1.0.
    - Row 0 (2002-08-01): close_equity = 1.25 -> P_0 = max(1.0, 1.25) = 1.25,
      dd_0 = (1.25 - 1.25) / 1.25 = 0.0.
    - Row 1 (2002-08-02): close_equity = 1.00 -> P_1 = max(1.25, 1.00) = 1.25,
      dd_1 = (1.25 - 1.00) / 1.25 = 0.25 / 1.25 = 0.20.
    - Row 2 (2002-08-05): close_equity = 1.001 -> P_2 = max(1.25, 1.001) = 1.25,
      dd_2 = (1.25 - 1.001) / 1.25 = 0.249 / 1.25 = 0.1992.
    - Never-reset max DD = max(0.0, 0.20, 0.1992) = 0.20.
    - CAGR = (1.001 / 1.0) ** (252 / 3) - 1 = 1.001 ** 84 - 1.
      Binomial expansion of (1 + 10^-3)^84 - 1:
        C(84,1)*1e-3  = 84 * 1e-3            = 0.084000000000000000
      + C(84,2)*1e-6  = 3486 * 1e-6          = 0.003486000000000000
      + C(84,3)*1e-9  = 95284 * 1e-9         = 0.000095284000000000
      + C(84,4)*1e-12 = 1929501 * 1e-12      = 0.000001929501000000
      + C(84,5)*1e-15 = 30872016 * 1e-15     = 0.000000030872016000
      + C(84,6)*1e-18 = 406481544 * 1e-18    = 0.000000000406481544
      + C(84,7)*1e-21 = 4529365776 * 1e-21   = 0.000000000004529365776
      + C(84,8)*1e-24 = 43595145594 * 1e-24  = 0.000000000000043595146
      + C(84,9)*1e-27 ~ 3.68e-16             = 0.000000000000000368
      (k>=10 terms are below 3e-18 and ignored.)
      New total = 0.08758324478407087.
    """
    ledger = pd.DataFrame(
        {"close_equity": [1.25, 1.00, 1.001]},
        index=pd.Index(["2002-08-01", "2002-08-02", "2002-08-05"], name="date"),
    )

    expected_max_dd = 0.20
    expected_cagr = 0.08758324478407087
    # Calmar = CAGR / max_dd = 0.08758324478407087 / 0.20 = 0.08758324478407087 * 5
    # = 0.43791622392035435 (since 8758324478407087 * 5 = 43791622392035435).
    expected_calmar = 0.43791622392035435

    assert pytest.approx(compute_max_drawdown(ledger), rel=1e-12) == expected_max_dd
    assert pytest.approx(compute_cagr(ledger), rel=1e-12) == expected_cagr
    from v2.metrics import compute_calmar_ratio
    assert pytest.approx(compute_calmar_ratio(ledger), rel=1e-12) == expected_calmar


def test_headline_peak_agrees_with_never_reset_max_dd():
    """Verify never-reset max DD agrees with headline_peak across a kill-switch reset.

    Hand derivation:
    - Cost rate = 0.0, V0 = 1.0, K = 0.08, pause_days = 2, fill_delay = 1.
    - Day 1 (2002-08-01): SPY drops 100 -> 90 -> close_equity = 0.90,
      headline_peak = 1.0, operational_peak = 1.0, dd = (1.0 - 0.90)/1.0 = 0.10 >= 0.08.
    - Day 2 (2002-08-02, Pause Day 1): 100% SHY -> close_equity = 0.90,
      headline_peak = 1.0, operational_peak = 1.0.
    - Day 3 (2002-08-05, Pause Day 2): 100% SHY -> close_equity = 0.90,
      headline_peak = 1.0, operational_peak = 1.0 (resets to 0.90 after close).
    - Day 4 (2002-08-06, Resume Day): SPY drops 90 -> 81 (-10%) ->
      close_equity = 0.90 * (81 / 90) = 0.81, operational_peak = 0.90,
      headline_peak = 1.0, never-reset drawdown = (1.0 - 0.81) / 1.0 = 0.19.
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06"]
    spy_df = _make_synthetic_adj_df(
        dates,
        [100.0, 100.0, 90.0, 90.0, 90.0],
        [100.0, 90.0, 90.0, 90.0, 81.0],
    )
    shy_df = _make_synthetic_adj_df(dates, [100.0] * 5, [100.0] * 5)
    target_w = pd.Series(1.0, index=dates)

    ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=2),
    )

    expected_max_dd = 0.19
    dd_from_headline_peak = float(
        ((ledger["headline_peak"] - ledger["close_equity"]) / ledger["headline_peak"]).max()
    )
    # Hand-derived from initial_peak = 1.0 and close_equity = [0.90, 0.90, 0.90, 0.81]:
    # max(1.0, 0.90) = 1.0 on all 4 dates.
    running_p = pd.Series(
        [1.0, 1.0, 1.0, 1.0],
        index=pd.Index(["2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06"], name="date"),
    )

    pd.testing.assert_series_equal(
        ledger["headline_peak"],
        running_p,
        check_names=False,
        check_exact=True,
    )
    assert pytest.approx(dd_from_headline_peak, rel=1e-12) == expected_max_dd
    assert pytest.approx(compute_max_drawdown(ledger), rel=1e-12) == expected_max_dd


def test_cagr_gap_whipsaw_and_report_metrics_with_fill_delay_2_trigger_count():
    """Verify cagr_gap_pp, whipsaw_pp, report-only metrics, and fill_delay=2 trigger_count.

    Hand derivations:
    1. cagr_gap_pp(0.08, 0.0725) = (0.08 - 0.0725) * 100 = 0.75 pp.
    2. whipsaw_pp(0.095, 0.0825) = (0.095 - 0.0825) * 100 = 1.25 pp.
    3. 2-row synthetic ledger (V0 = 1.0, initial_peak = 1.0):
       - Row 0: open_pre_equity = 1.0, traded_notional = 1.0, close_equity = 1.25,
         close_spy_weight = 0.60, kill_active = False, days_in_pause = 0.
         Daily return r_0 = 1.25 / 1.0 - 1.0 = 0.25.
         Running peak P_0 = max(1.0, 1.25) = 1.25 (close_equity < P_0 is False, dur = 0).
       - Row 1: open_pre_equity = 1.25, traded_notional = 0.25, close_equity = 1.00,
         close_spy_weight = 0.40, kill_active = True, days_in_pause = 1.
         Daily return r_1 = 1.00 / 1.25 - 1.0 = -0.20.
         Running peak P_1 = max(1.25, 1.00) = 1.25, dd_1 = (1.25 - 1.00)/1.25 = 0.20 (dur = 1).
       - V_T = 1.00 -> cagr = (1.00 / 1.00) ** (252 / 2) - 1 = 0.0.
       - max_dd = 0.20, calmar_ratio = 0.0 / 0.20 = 0.0.
       - mean(r) = (0.25 + (-0.20)) / 2 = 0.025.
       - sample var(r, ddof=1) = (0.25 - 0.025)^2 + (-0.20 - 0.025)^2 = 2 * 0.225^2 = 0.10125.
       - annualized_vol = sqrt(0.10125 * 252) = sqrt(25.515) = 5.051237472144821.
       - sharpe_ratio = (0.025 / sqrt(0.10125)) * sqrt(252) = sqrt(0.000625 / 0.10125 * 252)
         = sqrt(14.0 / 9.0) = 1.247219128924647.
       - downside_dev = sqrt((0.0^2 + (-0.20)^2) / 2) = sqrt(0.02).
       - sortino_ratio = (0.025 / sqrt(0.02)) * sqrt(252) = sqrt(0.000625 / 0.02 * 252)
         = sqrt(7.875) = 2.8062430400804525.
       - max_dd_duration = 1.
       - daily turnover fractions = [1.0 / 1.0, 0.25 / 1.25] = [1.0, 0.20], mean = 0.60,
         annualized_turnover = 0.60 * 252 = 151.2.
       - avg_spy_exposure = (0.60 + 0.40) / 2 = 0.50.
       - trigger_count = 1.
    4. fill_delay=2 trigger_count scenario (9 dates: 2 prior signal dates + 7 active dates,
       K = 0.08, pause_days = 2, cost_rate = 0.0):
       - Active Day 1 (d_2): SPY drops 100 -> 90 (10% >= 8% -> trigger #1 fires at close,
         _opens_until_entry = 2; row has kill_active=False, days_in_pause=0).
       - Active Day 2 (d_3, in-flight): SPY at 90 (trigger #1 still pending, _opens_until_entry=1;
         no duplicate trigger; row has kill_active=False, days_in_pause=0).
       - Active Day 3 (d_4, Pause 1 Day 1): enters 100% SHY (kill_active=True, days_in_pause=1).
       - Active Day 4 (d_5, Pause 1 Day 2): stays 100% SHY (kill_active=True, days_in_pause=2;
         pause ends at close, operational_peak resets to 0.90).
       - Active Day 5 (d_6, Resume Day): SPY drops 90 -> 81 (10% from 0.90 -> trigger #2 fires
         at close, _opens_until_entry = 2; row has kill_active=False, days_in_pause=0).
       - Active Day 6 (d_7, in-flight): stays risk-on (kill_active=False, days_in_pause=0).
       - Active Day 7 (d_8, Pause 2 Day 1): enters 100% SHY (kill_active=True, days_in_pause=1).
       - Expected trigger_count = 2.
    """
    assert pytest.approx(cagr_gap_pp(0.08, 0.0725), rel=1e-12) == 0.75
    assert pytest.approx(whipsaw_pp(0.095, 0.0825), rel=1e-12) == 1.25

    ledger = pd.DataFrame(
        {
            "open_pre_equity": [1.0, 1.25],
            "traded_notional": [1.0, 0.25],
            "close_equity": [1.25, 1.00],
            "close_spy_weight": [0.60, 0.40],
            "kill_active": [False, True],
            "days_in_pause": [0, 1],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )

    metrics = compute_ledger_metrics(ledger)
    assert pytest.approx(metrics["cagr"], abs=1e-12) == 0.0
    assert pytest.approx(metrics["max_dd"], rel=1e-12) == 0.20
    assert pytest.approx(metrics["annualized_vol"], rel=1e-12) == 5.051237472144821
    assert pytest.approx(metrics["sharpe_ratio"], rel=1e-12) == 1.247219128924647
    assert pytest.approx(metrics["sortino_ratio"], rel=1e-12) == 2.8062430400804525
    assert pytest.approx(metrics["calmar_ratio"], abs=1e-12) == 0.0
    assert metrics["max_dd_duration"] == 1
    assert pytest.approx(metrics["annualized_turnover"], rel=1e-12) == 151.2
    assert pytest.approx(metrics["avg_spy_exposure"], rel=1e-12) == 0.50
    assert metrics["trigger_count"] == 1

    # Amendment 6: fill_delay=2 trigger_count test
    dates_fd2 = pd.bdate_range("2002-07-30", periods=9).strftime("%Y-%m-%d").tolist()
    opens_fd2 = [100.0, 100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 81.0, 81.0]
    closes_fd2 = [100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 81.0, 81.0, 81.0]
    spy_fd2 = _make_synthetic_adj_df(dates_fd2, opens_fd2, closes_fd2)
    shy_fd2 = _make_synthetic_adj_df(dates_fd2, [100.0] * 9, [100.0] * 9)
    target_w_fd2 = pd.Series(1.0, index=dates_fd2)

    ledger_fd2 = run_portfolio_engine(
        spy_fd2,
        shy_fd2,
        target_w_fd2,
        start_date=dates_fd2[2],
        cost_rate=0.0,
        fill_delay=2,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=2),
    )
    assert compute_trigger_count(ledger_fd2) == 2


def test_empty_ledger_raises():
    """Verify an empty ledger raises ValueError across metric functions."""
    empty_df = pd.DataFrame(columns=["close_equity"])
    with pytest.raises(ValueError, match="non-empty"):
        compute_cagr(empty_df)
    with pytest.raises(ValueError, match="non-empty"):
        compute_max_drawdown(empty_df)
    with pytest.raises(ValueError, match="non-empty"):
        compute_ledger_metrics(empty_df)


def test_compute_max_drawdown_rejects_unsorted_ledger():
    """Verify compute_max_drawdown raises ValueError when ledger dates are not strictly increasing."""
    ledger_unsorted = pd.DataFrame(
        {"close_equity": [0.80, 0.90, 1.00]},
        index=pd.Index(["2002-08-05", "2002-08-02", "2002-08-01"], name="date"),
    )
    with pytest.raises(ValueError, match="strictly increasing"):
        compute_max_drawdown(ledger_unsorted)


def test_turnover_rejects_nan_traded_notional():
    """Verify compute_annualized_turnover raises ValueError when traded_notional or open_pre_equity has NaN/inf."""
    from v2.metrics import compute_annualized_turnover

    led_nan_tn = pd.DataFrame(
        {
            "close_equity": [1.0, 1.0],
            "traded_notional": [float("nan"), 0.1],
            "open_pre_equity": [1.0, 1.0],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="traded_notional contains NaN or non-finite values"):
        compute_annualized_turnover(led_nan_tn)

    led_nan_ope = pd.DataFrame(
        {
            "close_equity": [1.0, 1.0],
            "traded_notional": [0.1, 0.1],
            "open_pre_equity": [1.0, float("nan")],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="open_pre_equity contains NaN or non-finite values"):
        compute_annualized_turnover(led_nan_ope)


def test_turnover_rejects_nonpositive_open_pre_equity():
    """Verify compute_annualized_turnover raises ValueError when open_pre_equity <= 0."""
    from v2.metrics import compute_annualized_turnover

    led_zero_ope = pd.DataFrame(
        {
            "close_equity": [1.0, 1.0],
            "traded_notional": [0.1, 0.1],
            "open_pre_equity": [0.0, 1.0],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="open_pre_equity must be > 0"):
        compute_annualized_turnover(led_zero_ope)


def test_exposure_rejects_nan_close_spy_weight():
    """Verify compute_avg_spy_exposure raises ValueError when close_spy_weight has NaN/inf."""
    from v2.metrics import compute_avg_spy_exposure

    led_nan_w = pd.DataFrame(
        {
            "close_equity": [1.0, 1.0],
            "close_spy_weight": [float("nan"), 0.5],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="close_spy_weight contains NaN or non-finite values"):
        compute_avg_spy_exposure(led_nan_w)


def test_trigger_count_rejects_non_bool_kill_active():
    """Verify compute_trigger_count raises ValueError unless every kill_active value is bool."""
    led_non_bool = pd.DataFrame(
        {
            "close_equity": [1.0, 0.90],
            "kill_active": [False, float("nan")],
            "days_in_pause": [0, 1],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="kill_active must be bool"):
        compute_trigger_count(led_non_bool)


def test_guards_accept_real_engine_ledger():
    """Verify guarded functions accept a real run_portfolio_engine ledger with KillSwitchPolicy."""
    from v2.metrics import compute_annualized_turnover, compute_avg_spy_exposure
    from v2.scorer import is_incomplete_episode

    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06"]
    spy_df = _make_synthetic_adj_df(
        dates,
        [100.0, 100.0, 90.0, 90.0, 90.0],
        [100.0, 90.0, 90.0, 90.0, 81.0],
    )
    shy_df = _make_synthetic_adj_df(dates, [100.0] * 5, [100.0] * 5)
    target_w = pd.Series(1.0, index=dates)

    ledger = run_portfolio_engine(
        spy_df,
        shy_df,
        target_w,
        start_date="2002-08-01",
        cost_rate=0.0,
        fill_delay=1,
        kill_switch_policy=KillSwitchPolicy(0.08, pause_days=2),
    )

    inc = is_incomplete_episode(ledger, K=0.08, fill_delay=1, pause_days=2)
    turnover = compute_annualized_turnover(ledger)
    exposure = compute_avg_spy_exposure(ledger)
    triggers = compute_trigger_count(ledger)

    assert isinstance(inc, bool)
    assert np.isfinite(turnover)
    assert np.isfinite(exposure)
    assert np.isfinite(triggers)

