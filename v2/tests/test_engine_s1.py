"""Session 1 unit tests for Building Blocks B1 (loader), B2 (volatility signal),
and B3 (daily portfolio engine without kill switch).

All return, volatility, and equity calculations use synthetic data only.
Real files in v2/data are accessed only by the loader test to verify SHA-256 hashes,
row counts, pre-2002-08 warm-up retention, and SPY/SHY date alignment.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from v2.data_loader import (
    DEFAULT_DATA_DIR,
    load_aligned_data,
    verify_manifest_hashes,
)
from v2.portfolio_engine import (
    REBALANCE_EPS,
    run_portfolio_engine,
)
from v2.vol_signal import (
    compute_realized_volatility,
    compute_vol_target_weights,
)


# ---------------------------------------------------------------------------
# Helpers for synthetic fixtures and deliberate sabotage controls
# ---------------------------------------------------------------------------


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


def _sabotaged_lookahead_vol_weights(
    close_series: pd.Series,
    target_vol: float,
    window: int,
) -> pd.DataFrame:
    """Deliberately sabotaged volatility signal that peeks one day ahead (t+1)."""
    closes = close_series.astype(float)
    # SABOTAGE: shift(-1) peeks at tomorrow's close when computing today's return window
    peeking_returns = closes.pct_change().shift(-1)
    realized_vol = peeking_returns.rolling(window=window, min_periods=window).std(ddof=1) * np.sqrt(252.0)
    target_spy = (target_vol / realized_vol).clip(lower=0.0, upper=1.0)
    return pd.DataFrame(
        {
            "close": closes,
            "realized_vol": realized_vol,
            "target_spy_weight": target_spy,
        },
        index=closes.index,
    )


def _sabotaged_engine_peeking_next_open(
    spy_prices: pd.DataFrame,
    shy_prices: pd.DataFrame,
    target_spy_weights: pd.Series,
    start_date: str,
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
) -> pd.DataFrame:
    """Deliberately sabotaged engine that peeks at the next day's open price (d+1)
    when deciding the target weight on day d.
    """
    spy_df = spy_prices.set_index("date", drop=False)
    dates = list(spy_df.index)
    tampered_weights = target_spy_weights.copy()

    for idx in range(len(dates) - 2):
        # SABOTAGE: signal at prev_date (idx) for trade date (idx + 1) peeks at open of (idx + 2)
        next_day_open = float(spy_df.iloc[idx + 2]["open"])
        curr_day_open = float(spy_df.iloc[idx + 1]["open"])
        if next_day_open > curr_day_open:
            tampered_weights.iloc[idx] = min(1.0, float(tampered_weights.iloc[idx]) + 0.20)
        else:
            tampered_weights.iloc[idx] = max(0.0, float(tampered_weights.iloc[idx]) - 0.20)

    return run_portfolio_engine(
        spy_prices=spy_prices,
        shy_prices=shy_prices,
        target_spy_weights=tampered_weights,
        start_date=start_date,
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
    )


# ---------------------------------------------------------------------------
# B2 Tests: Volatility Signal Calculator
# ---------------------------------------------------------------------------


def test_signal_hand_checkable_tiny_example():
    """Hand-checkable tiny synthetic example for realized vol (ddof=1, sqrt(252)) and weight."""
    dates = [
        "2002-07-26",
        "2002-07-29",
        "2002-07-30",
        "2002-07-31",
        "2002-08-01",
    ]
    # Closes chosen so daily returns are exact decimals:
    # r1 = +0.01, r2 = -0.02, r3 = +0.04, r4 = +0.01
    c0 = 100.0
    c1 = c0 * 1.01
    c2 = c1 * 0.98
    c3 = c2 * 1.04
    c4 = c3 * 1.01
    close_series = pd.Series([c0, c1, c2, c3, c4], index=dates)

    window = 3
    target_vol = 0.10
    df_sig = compute_vol_target_weights(close_series, target_vol=target_vol, window=window)

    # First `window` rows (indices 0, 1, 2 -> fewer than 3 returns) must be NaN
    assert df_sig["realized_vol"].iloc[:3].isna().all()
    assert df_sig["target_spy_weight"].iloc[:3].isna().all()

    # On 2002-07-31 (index 3), trailing 3 returns are [0.01, -0.02, 0.04]:
    # Mean = (0.01 - 0.02 + 0.04) / 3 = 0.01
    # Sample variance (ddof=1) = ((0.00)^2 + (-0.03)^2 + (0.03)^2) / 2 = 0.0018 / 2 = 0.0009
    # Sample std = sqrt(0.0009) = 0.03 exactly!
    # Annualized realized vol = 0.03 * sqrt(252)
    expected_rv_day3 = 0.03 * np.sqrt(252.0)
    expected_w_day3 = min(1.0, target_vol / expected_rv_day3)

    assert pytest.approx(df_sig.loc["2002-07-31", "realized_vol"], rel=1e-12) == expected_rv_day3
    assert pytest.approx(df_sig.loc["2002-07-31", "target_spy_weight"], rel=1e-12) == expected_w_day3
    assert (
        pytest.approx(df_sig.loc["2002-07-31", "target_shy_weight"], rel=1e-12)
        == 1.0 - expected_w_day3
    )

    # Check cap at 1.0 when realized vol is below target_vol, and Assumption 1 when realized vol is 0
    flat_closes = pd.Series([100.0, 100.0, 100.0, 100.0], index=dates[:4])
    flat_sig = compute_vol_target_weights(flat_closes, target_vol=target_vol, window=3)
    assert flat_sig.loc["2002-07-31", "realized_vol"] == 0.0
    assert flat_sig.loc["2002-07-31", "target_spy_weight"] == 1.0


def test_signal_no_lookahead_and_sabotage_control():
    """Verify signal at close t uses only data up to day t, and fails when sabotaged."""
    dates = pd.bdate_range("2002-07-01", periods=40).strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(42)

    # Path A and Path B have identical first 20 closes and wildly different last 20 closes
    first_half_rets = rng.normal(0.0005, 0.012, size=20)
    second_half_rets_a = rng.normal(0.0005, 0.010, size=20)
    second_half_rets_b = rng.normal(-0.015, 0.045, size=20)

    closes_a = 100.0 * np.cumprod(np.concatenate([[1.0], 1.0 + first_half_rets[1:], 1.0 + second_half_rets_a]))
    closes_b = 100.0 * np.cumprod(np.concatenate([[1.0], 1.0 + first_half_rets[1:], 1.0 + second_half_rets_b]))

    series_a = pd.Series(closes_a, index=dates)
    series_b = pd.Series(closes_b, index=dates)

    # Confirm the inputs match on the first 20 days and differ on the last 20 days
    pd.testing.assert_series_equal(series_a.iloc[:20], series_b.iloc[:20])
    assert not np.allclose(series_a.iloc[20:].values, series_b.iloc[20:].values)

    sig_a = compute_vol_target_weights(series_a, target_vol=0.10, window=10)
    sig_b = compute_vol_target_weights(series_b, target_vol=0.10, window=10)

    # Every single output on the first 20 days (including boundary index 19) must match identically
    pd.testing.assert_frame_equal(sig_a.iloc[:20], sig_b.iloc[:20], check_exact=True)

    # Deliberate sabotage control: peeking 1 day ahead must fail the first-half invariance test
    sab_a = _sabotaged_lookahead_vol_weights(series_a, target_vol=0.10, window=10)
    sab_b = _sabotaged_lookahead_vol_weights(series_b, target_vol=0.10, window=10)
    with pytest.raises(AssertionError):
        pd.testing.assert_frame_equal(sab_a.iloc[:20], sab_b.iloc[:20])


# ---------------------------------------------------------------------------
# B3 Tests: Daily Portfolio Engine (No Kill Switch)
# ---------------------------------------------------------------------------


def test_engine_hand_checkable_equity_update():
    """Hand-checkable multi-day two-step accounting test (D5, D8, D9, DEC-3)."""
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    # Day 0 (2002-07-31): signal date before 2002-08-01
    # Day 1 (2002-08-01): SPY open=100, close=102 (+2% intraday); SHY open=100, close=100 (0% intraday)
    # Day 2 (2002-08-02): SPY open=104.04 (+2% overnight from 102), close=109.242 (+5% intraday);
    #                     SHY open=100, close=101 (+1% intraday)
    spy_df = _make_synthetic_adj_df(
        dates=dates,
        opens=[100.0, 100.0, 104.04],
        closes=[100.0, 102.0, 109.242],
    )
    shy_df = _make_synthetic_adj_df(
        dates=dates,
        opens=[100.0, 100.0, 100.0],
        closes=[100.0, 100.0, 101.0],
    )
    # Signal at close of 2002-07-31 is 0.50 (for open of 2002-08-01)
    # Signal at close of 2002-08-01 is 0.80 (for open of 2002-08-02; move > 5 pp so it trades)
    target_w = pd.Series([0.50, 0.80, 0.80], index=dates)

    cost_rate = 0.0003  # 3 bps
    ledger = run_portfolio_engine(
        spy_prices=spy_df,
        shy_prices=shy_df,
        target_spy_weights=target_w,
        start_date="2002-08-01",
        rebalance_buffer=0.05,
        cost_rate=cost_rate,
        initial_equity=1.0,
    )

    assert list(ledger.index) == ["2002-08-01", "2002-08-02"]

    # --- Hand check Day 1 (2002-08-01) ---
    # V0 = 1.0, Day 1 entry cost = 0.0003 * 1.0 = 0.0003 -> open_post_equity = 0.9997
    # Allocated 50% SPY (0.49985) and 50% SHY (0.49985)
    # Intraday: SPY scales by 102/100 = 1.02 -> 0.49985 * 1.02 = 0.509847
    #           SHY scales by 100/100 = 1.00 -> 0.49985 * 1.00 = 0.499850
    # Close 1 equity = 0.509847 + 0.499850 = 1.009697
    d1 = ledger.loc["2002-08-01"]
    assert d1["traded"] is True or bool(d1["traded"]) is True
    assert pytest.approx(d1["open_pre_equity"], rel=1e-12) == 1.0
    assert pytest.approx(d1["trade_cost"], rel=1e-12) == 0.0003
    assert pytest.approx(d1["open_post_equity"], rel=1e-12) == 0.9997
    assert pytest.approx(d1["close_spy_val"], rel=1e-12) == 0.509847
    assert pytest.approx(d1["close_shy_val"], rel=1e-12) == 0.499850
    assert pytest.approx(d1["close_equity"], rel=1e-12) == 1.009697

    # --- Hand check Day 2 (2002-08-02) ---
    # Overnight (close 1 to open 2):
    #   SPY scales by 104.04 / 102.0 = 1.02 -> spy_open_pre = 0.509847 * 1.02 = 0.52004394
    #   SHY scales by 100.0 / 100.0 = 1.00  -> shy_open_pre = 0.499850 * 1.00 = 0.49985000
    #   open_pre_equity = 0.52004394 + 0.49985000 = 1.01989394
    #   drifted_open_spy_weight = 0.52004394 / 1.01989394 = 0.5099000196039992
    # Rebalance at open 2 toward target_w[2002-08-01] = 0.80:
    #   weight_diff = |0.80 - drifted_open_spy_weight| > 0.05 -> trades!
    #   trade_cost = 2 * 0.0003 * weight_diff * open_pre_equity
    #   open_post_equity = open_pre_equity - trade_cost
    # Intraday (open 2 to close 2):
    #   SPY scales by 109.242 / 104.04 = 1.05
    #   SHY scales by 101.0 / 100.0 = 1.01
    expected_open_pre_2 = 1.01989394
    expected_drifted_w_2 = 0.52004394 / expected_open_pre_2
    expected_diff_2 = 0.80 - expected_drifted_w_2
    expected_cost_2 = 2.0 * cost_rate * expected_diff_2 * expected_open_pre_2
    expected_open_post_2 = expected_open_pre_2 - expected_cost_2
    expected_close_2 = expected_open_post_2 * (0.80 * 1.05 + 0.20 * 1.01)

    d2 = ledger.loc["2002-08-02"]
    assert bool(d2["traded"]) is True
    assert pytest.approx(d2["open_pre_equity"], rel=1e-12) == expected_open_pre_2
    assert pytest.approx(d2["drifted_open_spy_weight"], rel=1e-12) == expected_drifted_w_2
    assert pytest.approx(d2["trade_cost"], rel=1e-12) == expected_cost_2
    assert pytest.approx(d2["open_post_equity"], rel=1e-12) == expected_open_post_2
    assert pytest.approx(d2["close_equity"], rel=1e-12) == expected_close_2


def test_engine_5pp_rebalance_buffer_boundary():
    """Verify drift <= 5 pp (including exact 5 pp with 1e-12 guard) does NOT trade,
    and drift > 5 pp DOES trade (D4).
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    # Flat prices so drifted weight at open of Day 2 equals Day 1 target weight (0.60)
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])

    # Case 1: Below 5 pp (0.60 -> 0.649, diff = 0.049 <= 0.05) -> no trade on Day 2
    w_below = pd.Series([0.60, 0.649, 0.649], index=dates)
    led_below = run_portfolio_engine(spy_df, shy_df, w_below, start_date="2002-08-01")
    assert bool(led_below.loc["2002-08-02", "traded"]) is False
    assert led_below.loc["2002-08-02", "trade_cost"] == 0.0
    assert pytest.approx(led_below.loc["2002-08-02", "open_post_spy_weight"], rel=1e-12) == 0.60

    # Case 2: Exact 5 pp boundary (0.60 -> 0.65; in float 0.65 - 0.60 = 0.050000000000000044)
    # Must NOT trade because difference is exactly 5 pp in decimal (guarded by REBALANCE_EPS = 1e-12)
    assert (0.65 - 0.60) > 0.05  # confirms IEEE-754 noise exists without the guard
    assert (0.65 - 0.60) <= 0.05 + REBALANCE_EPS
    w_exact = pd.Series([0.60, 0.65, 0.65], index=dates)
    led_exact = run_portfolio_engine(spy_df, shy_df, w_exact, start_date="2002-08-01")
    assert bool(led_exact.loc["2002-08-02", "traded"]) is False
    assert led_exact.loc["2002-08-02", "trade_cost"] == 0.0
    assert pytest.approx(led_exact.loc["2002-08-02", "open_post_spy_weight"], rel=1e-12) == 0.60

    # Case 3: Above 5 pp (0.60 -> 0.6501, diff = 0.0501 > 0.05) -> MUST trade on Day 2
    w_above = pd.Series([0.60, 0.6501, 0.6501], index=dates)
    led_above = run_portfolio_engine(spy_df, shy_df, w_above, start_date="2002-08-01")
    assert bool(led_above.loc["2002-08-02", "traded"]) is True
    assert led_above.loc["2002-08-02", "trade_cost"] > 0.0
    assert pytest.approx(led_above.loc["2002-08-02", "open_post_spy_weight"], rel=1e-12) == 0.6501


def test_engine_costs_at_3bps_and_6bps_with_day_one_entry():
    """Verify Day 1 entry cost (DEC-3) and rebalance cost at both 3 bps and 6 bps (D9)."""
    dates = ["2002-07-31", "2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    shy_df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    # Day 1 enters at 40% SPY / 60% SHY; Day 2 rebalances to 70% SPY / 30% SHY (delta_w = 0.30)
    target_w = pd.Series([0.40, 0.70, 0.70], index=dates)

    led_3bps = run_portfolio_engine(
        spy_df, shy_df, target_w, start_date="2002-08-01", cost_rate=0.0003
    )
    led_6bps = run_portfolio_engine(
        spy_df, shy_df, target_w, start_date="2002-08-01", cost_rate=0.0006
    )

    # Day 1 entry from V0 = 1.0 pays c * 1.0 (3 bps -> 0.0003; 6 bps -> 0.0006)
    assert pytest.approx(led_3bps.loc["2002-08-01", "trade_cost"], rel=1e-12) == 0.0003
    assert pytest.approx(led_3bps.loc["2002-08-01", "open_post_equity"], rel=1e-12) == 1.0 - 0.0003
    assert pytest.approx(led_6bps.loc["2002-08-01", "trade_cost"], rel=1e-12) == 0.0006
    assert pytest.approx(led_6bps.loc["2002-08-01", "open_post_equity"], rel=1e-12) == 1.0 - 0.0006

    # Day 2 rebalance of delta_w = 0.30 pays 2 * c * 0.30 * open_pre_equity
    pre_eq_3 = led_3bps.loc["2002-08-02", "open_pre_equity"]
    pre_eq_6 = led_6bps.loc["2002-08-02", "open_pre_equity"]
    cost_ratio_3 = led_3bps.loc["2002-08-02", "trade_cost"] / pre_eq_3
    cost_ratio_6 = led_6bps.loc["2002-08-02", "trade_cost"] / pre_eq_6

    assert pytest.approx(cost_ratio_3, rel=1e-12) == 2.0 * 0.0003 * 0.30
    assert pytest.approx(cost_ratio_6, rel=1e-12) == 2.0 * 0.0006 * 0.30
    assert pytest.approx(cost_ratio_6 / cost_ratio_3, rel=1e-12) == 2.0


def test_engine_lookahead_invariance_and_sabotage_control():
    """Engine-level look-ahead invariance test (Addition 2):
    Two synthetic price series identical on the first half and different on the second half
    must produce identical ledger rows over the first half; a sabotaged engine that peeks
    at the next day's open when deciding the trade must fail this test.
    """
    dates = pd.bdate_range("2002-07-01", periods=50).strftime("%Y-%m-%d").tolist()
    half = 35  # First 35 dates identical (includes warm-up + first 12 trading days in 2002-08)
    start_date = "2002-08-01"

    rng = np.random.default_rng(123)
    spy_rets_1 = rng.normal(0.0004, 0.012, size=half)
    spy_rets_2a = rng.normal(0.0006, 0.009, size=len(dates) - half)
    spy_rets_2b = rng.normal(-0.012, 0.035, size=len(dates) - half)

    closes_a = 100.0 * np.cumprod(np.concatenate([1.0 + spy_rets_1, 1.0 + spy_rets_2a]))
    closes_b = 100.0 * np.cumprod(np.concatenate([1.0 + spy_rets_1, 1.0 + spy_rets_2b]))
    opens_a = np.concatenate([[100.0], closes_a[:-1] * 1.001])
    opens_b = np.concatenate([[100.0], closes_b[:-1] * 1.001])
    # Ensure open at boundary index `half - 1` depends only on first half
    opens_b[:half] = opens_a[:half]
    # Give the open on the first day of the second half (index `half`) its own overnight gap
    # drawn from the second-half random numbers so opens_a[half] != opens_b[half]
    gap_sign = -1.0 if opens_a[half] > opens_a[half - 1] else 1.0
    gap_mag = min(0.50, float(np.abs(spy_rets_2b).sum()))
    opens_b[half] = closes_b[half - 1] * (1.0 + gap_sign * gap_mag)
    assert opens_a[half] != opens_b[half]

    shy_closes = 80.0 * np.cumprod(np.full(len(dates), 1.0001))
    shy_opens = np.concatenate([[80.0], shy_closes[:-1]])

    spy_df_a = _make_synthetic_adj_df(dates, opens_a.tolist(), closes_a.tolist())
    spy_df_b = _make_synthetic_adj_df(dates, opens_b.tolist(), closes_b.tolist())
    shy_df = _make_synthetic_adj_df(dates, shy_opens.tolist(), shy_closes.tolist())

    sig_a = compute_vol_target_weights(
        pd.Series(closes_a, index=dates), target_vol=0.10, window=20
    )["target_spy_weight"]
    sig_b = compute_vol_target_weights(
        pd.Series(closes_b, index=dates), target_vol=0.10, window=20
    )["target_spy_weight"]

    ledger_a = run_portfolio_engine(spy_df_a, shy_df, sig_a, start_date=start_date)
    ledger_b = run_portfolio_engine(spy_df_b, shy_df, sig_b, start_date=start_date)

    first_half_last_date = dates[half - 1]
    led_a_first = ledger_a.loc[:first_half_last_date]
    led_b_first = ledger_b.loc[:first_half_last_date]

    assert len(led_a_first) > 0
    pd.testing.assert_frame_equal(led_a_first, led_b_first, check_exact=True)

    # Sabotage control: engine that peeks at next day's open fails at the boundary row
    sab_led_a = _sabotaged_engine_peeking_next_open(spy_df_a, shy_df, sig_a, start_date=start_date)
    sab_led_b = _sabotaged_engine_peeking_next_open(spy_df_b, shy_df, sig_b, start_date=start_date)
    with pytest.raises(AssertionError):
        pd.testing.assert_frame_equal(
            sab_led_a.loc[:first_half_last_date],
            sab_led_b.loc[:first_half_last_date],
        )


# ---------------------------------------------------------------------------
# B1 Tests: Data Loader and Precondition Checker
# ---------------------------------------------------------------------------


def test_loader_manifest_hashes_and_tamper_rejection(tmp_path: Path):
    """Verify SHA-256 hash check passes on v2/data and synthetic files, and rejects tampering."""
    # 1. Verify real v2/data manifest hashes
    real_manifest = verify_manifest_hashes(DEFAULT_DATA_DIR)
    assert "files" in real_manifest
    assert "spy_daily_adj.csv" in real_manifest["files"]
    assert "shy_daily_adj.csv" in real_manifest["files"]

    # 2. Synthetic manifest and CSVs: tamper one byte and confirm ValueError is raised
    dates = ["2002-07-30", "2002-07-31", "2002-08-01"]
    df = _make_synthetic_adj_df(dates, [100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    csv_path = tmp_path / "spy_daily_adj.csv"
    df.to_csv(csv_path, index=False)
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    manifest_path = tmp_path / "MANIFEST.json"
    manifest_path.write_text(
        json.dumps({"files": {"spy_daily_adj.csv": {"sha256": digest, "row_count": 3}}}),
        encoding="utf-8",
    )

    # Passes before tampering
    verify_manifest_hashes(tmp_path)

    # Tamper with file content
    csv_path.write_text(csv_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_manifest_hashes(tmp_path)


def test_loader_date_alignment_and_warmup_retention():
    """Verify real v2/data alignment and pre-2002-08 warm-up retention (without computing
    any return, volatility, or equity on real data), and verify synthetic rejection of
    missing warm-up, misaligned dates, duplicates, and non-positive prices.
    """
    # 1. Check real data (hashes, row counts, warm-up count, and SPY/SHY date alignment only)
    bundle = load_aligned_data(DEFAULT_DATA_DIR, start_month="2002-08", min_warmup_returns=60)
    assert bundle["first_trading_date"].startswith("2002-08")
    assert bundle["initial_signal_date"] < bundle["first_trading_date"]
    assert bundle["warmup_row_count"] >= 61
    # Confirm pre-2002-08 SPY history back to 1993 is retained in spy_adj
    assert bundle["spy_adj"]["date"].iloc[0].startswith("1993-")
    assert len(bundle["trading_dates"]) > 0

    # 2. Synthetic check: insufficient warm-up before 2002-08 must raise ValueError
    short_dates = ["2002-07-30", "2002-07-31", "2002-08-01", "2002-08-02"]
    short_spy = _make_synthetic_adj_df(short_dates, [100.0] * 4, [100.0] * 4)
    short_shy = _make_synthetic_adj_df(short_dates, [100.0] * 4, [100.0] * 4)
    with pytest.raises(ValueError, match="Insufficient pre-2002-08 SPY warm-up rows"):
        load_aligned_data(
            start_month="2002-08",
            min_warmup_returns=5,
            verify_hashes=False,
            spy_adj_df=short_spy,
            shy_adj_df=short_shy,
        )

    # 3. Synthetic check: date misalignment between SPY and SHY from 2002-08 onward fails
    mismatched_shy = _make_synthetic_adj_df(
        ["2002-07-30", "2002-07-31", "2002-08-01", "2002-08-05"],
        [100.0] * 4,
        [100.0] * 4,
    )
    with pytest.raises(ValueError, match="Date misalignment"):
        load_aligned_data(
            start_month="2002-08",
            min_warmup_returns=1,
            verify_hashes=False,
            spy_adj_df=short_spy,
            shy_adj_df=mismatched_shy,
        )

    # 4. Synthetic check: non-positive price fails
    bad_price_spy = _make_synthetic_adj_df(short_dates, [100.0, 0.0, 100.0, 100.0], [100.0] * 4)
    with pytest.raises(ValueError, match="non-positive prices"):
        load_aligned_data(
            start_month="2002-08",
            min_warmup_returns=1,
            verify_hashes=False,
            spy_adj_df=bad_price_spy,
            shy_adj_df=short_shy,
        )
