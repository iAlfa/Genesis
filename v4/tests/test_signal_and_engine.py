"""TDD Layer 1 synthetic tests for v4 validation, data_loader, trend_signal, and portfolio_engine.

Strict SPEC_v4.0.md Section 7.2 coverage:
- Hand-verified numerical oracles (zero formula echoing)
- Strict 1e-12 trend tie-breaker & fail-closed degenerate zero-vol guard
- Day-1-equals-month-start single-entry rule under BOTH fill_delay=1 and fill_delay=2
- Causal prefix-invariance proof (100x future price corruption + sabotage control)
- Multi-asset accounting conservation & zero-renormalization invariants across random paths
- K=1 reduction check, rebalance_offset check, and SHA-256 manifest tamper rejection
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v4.data_loader import compute_sha256, load_aligned_basket, verify_manifest_hashes
from v4.portfolio_engine import run_multi_asset_engine
from v4.trend_signal import compute_multi_asset_trend_weights


def _make_business_dates(start: str, periods: int) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start=start, periods=periods)]


def _make_ohlc(
    dates: list[str],
    closes: list[float] | np.ndarray,
    opens: list[float] | np.ndarray | None = None,
) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = c.copy() if opens is None else np.asarray(opens, dtype=float)
    hi = np.maximum(o, c) * 1.005
    lo = np.minimum(o, c) * 0.995
    return pd.DataFrame(
        {
            "open": o,
            "high": hi,
            "low": lo,
            "close": c,
            "volume": np.full(len(c), 1_000_000.0),
        },
        index=pd.Index(dates, name="date"),
    )


def _make_random_basket(
    seed: int,
    start: str = "2008-01-02",
    periods: int = 180,
    drift_a: float = 0.0008,
    drift_b: float = -0.0006,
    drift_c: float = 0.0001,
) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    dates = _make_business_dates(start, periods)
    specs = {
        "A": (drift_a, 0.012),
        "B": (drift_b, 0.020),
        "C": (drift_c, 0.016),
        "BIL": (0.0001, 0.0003),
    }
    frames: dict[str, pd.DataFrame] = {}
    for ticker, (mu, sig) in specs.items():
        overnight = rng.normal(mu * 0.4, sig * 0.5, size=periods)
        intraday = rng.normal(mu * 0.6, sig * 0.8, size=periods)
        opens = np.empty(periods, dtype=float)
        closes = np.empty(periods, dtype=float)
        prev_c = 100.0
        for i in range(periods):
            o = max(1.0, prev_c * (1.0 + overnight[i]))
            c = max(1.0, o * (1.0 + intraday[i]))
            opens[i] = o
            closes[i] = c
            prev_c = c
        frames[ticker] = _make_ohlc(dates, closes, opens)
    return frames


def test_trend_signal_hand_verified_unrenormalized_weights() -> None:
    """Exact hand-derived RMS vol, inverse-vol baseline, excess trend mask, and BIL routing."""
    # 5 dates (index 0..4), L=3, N=3 -> index 3 & 4 are valid.
    dates = _make_business_dates("2008-05-26", 5)
    # Asset A: +10%, +10%, +10% (R_3 = 1.331 - 1 = 0.331 > R_BIL = 0.030301 -> ON)
    #   r = [0.1, 0.1, 0.1] -> RMS_daily = 0.1 -> sigma_A = 0.1 * sqrt(252)
    # Asset B: -20%, -20%, -20% (R_3 = 0.512 - 1 = -0.488 <= R_BIL -> OFF)
    #   r = [-0.2, -0.2, -0.2] -> RMS_daily = 0.2 -> sigma_B = 0.2 * sqrt(252)
    # Asset C: +5%, -5%, +5% -> C_3 = 100*1.05*0.95*1.05 = 104.7375 (R_3 = 0.047375 > 0.030301 -> ON)
    #   r^2 = [0.0025, 0.0025, 0.0025] -> RMS_daily = 0.05 -> sigma_C = 0.05 * sqrt(252)
    # BIL: +1%, +1%, +1% -> R_3 = 0.030301
    # Inv-vol ratios (proportional to 1/0.1 : 1/0.2 : 1/0.05 = 10 : 5 : 20, sum = 35):
    #   w_tilde_A = 10/35, w_tilde_B = 5/35, w_tilde_C = 20/35
    # With B OFF (un-renormalized!):
    #   w_A = 10/35, w_B = 0.0, w_C = 20/35, w_BIL = 5/35 (NOT renormalized to 10/30 and 20/30!)
    a_closes = [100.0, 110.0, 121.0, 133.1, 146.41]
    b_closes = [100.0, 80.0, 64.0, 51.2, 40.96]
    c_closes = [100.0, 105.0, 99.75, 104.7375, 109.974375]
    bil_closes = [100.0, 101.0, 102.01, 103.0301, 104.060401]

    prices = {
        "A": _make_ohlc(dates, a_closes),
        "B": _make_ohlc(dates, b_closes),
        "C": _make_ohlc(dates, c_closes),
        "BIL": _make_ohlc(dates, bil_closes),
    }
    sig = compute_multi_asset_trend_weights(
        price_frames=prices,
        risky_tickers=("A", "B", "C"),
        cash_ticker="BIL",
        lookback=3,
        vol_window=3,
    )
    # Warm-up rows 0..2 must be NaN
    assert sig["target_weights"].iloc[:3].isna().all().all()

    row3 = sig["target_weights"].iloc[3]
    assert math.isclose(float(row3["A"]), 10.0 / 35.0, abs_tol=1e-12)
    assert math.isclose(float(row3["B"]), 0.0, abs_tol=1e-12)
    assert math.isclose(float(row3["C"]), 20.0 / 35.0, abs_tol=1e-12)
    assert math.isclose(float(row3["BIL"]), 5.0 / 35.0, abs_tol=1e-12)
    assert math.isclose(float(row3.sum()), 1.0, abs_tol=1e-12)

    # Unmasked baseline weights must still preserve exact 10/35, 5/35, 20/35
    unmasked3 = sig["unmasked_weights"].iloc[3]
    assert math.isclose(float(unmasked3["A"]), 10.0 / 35.0, abs_tol=1e-12)
    assert math.isclose(float(unmasked3["B"]), 5.0 / 35.0, abs_tol=1e-12)
    assert math.isclose(float(unmasked3["C"]), 20.0 / 35.0, abs_tol=1e-12)


def test_trend_tie_breaker_fails_closed_to_cash() -> None:
    """Exact equality R_L(asset) == R_L(BIL) must map to s_i = 0 (strict > 1e-12 margin)."""
    dates = _make_business_dates("2008-05-26", 5)
    # Asset A has identical cumulative 3-day return as BIL (and positive vol via +2%, -2%, +2% vs same end)
    bil_c = [100.0, 101.0, 102.01, 103.0301, 104.060401]
    a_c = [100.0, 102.0, 100.0, 103.0301, 104.060401]  # Exact tie at index 3
    b_c = [100.0, 99.0, 98.0, 97.0, 96.0]
    c_c = [100.0, 105.0, 110.0, 115.0, 120.0]

    prices = {
        "A": _make_ohlc(dates, a_c),
        "B": _make_ohlc(dates, b_c),
        "C": _make_ohlc(dates, c_c),
        "BIL": _make_ohlc(dates, bil_c),
    }
    sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=3, vol_window=3)
    assert float(sig["trend_mask"].iloc[3]["A"]) == 0.0
    assert float(sig["target_weights"].iloc[3]["A"]) == 0.0
    assert float(sig["trend_mask"].iloc[3]["C"]) == 1.0


def test_degenerate_zero_vol_raises_fail_closed() -> None:
    """Zero realized volatility over an active vol_window must raise ValueError (no 1/0 NaN)."""
    dates = _make_business_dates("2008-05-26", 6)
    prices = {
        "A": _make_ohlc(dates, [100.0] * 6),  # Frozen/halted flatline
        "B": _make_ohlc(dates, [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]),
        "C": _make_ohlc(dates, [100.0, 99.0, 101.0, 100.0, 102.0, 101.0]),
        "BIL": _make_ohlc(dates, [100.0, 100.1, 100.2, 100.3, 100.4, 100.5]),
    }
    with pytest.raises(ValueError, match="zero|degenerate|volatility"):
        compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=3, vol_window=3)


def test_day1_month_start_single_entry_and_fill_delay2_no_double_trade() -> None:
    """Day 1 = 2008-06-02 (first trading day of June) must charge entry once and NOT double-trade
    on 2008-06-02 (fill_delay=1) or 2008-06-03 (fill_delay=2); next rebalance occurs in July 2008.
    """
    # Build business days spanning 2008-05-22..2008-07-10
    dates = _make_business_dates("2008-05-22", 36)
    assert "2008-06-02" in dates
    assert "2008-06-03" in dates
    assert "2008-07-01" in dates
    assert "2008-07-02" in dates

    prices = _make_random_basket(seed=42, start="2008-05-22", periods=36)
    sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=4, vol_window=4)

    # fill_delay = 1
    led1 = run_multi_asset_engine(
        price_frames=prices,
        target_weights=sig["target_weights"],
        risky_tickers=("A", "B", "C"),
        cash_ticker="BIL",
        start_date="2008-06-02",
        cost_rate=0.0005,
        fill_delay=1,
    )
    traded_dates_1 = led1.index[led1["traded"]].tolist()
    assert traded_dates_1 == ["2008-06-02", "2008-07-01"]
    assert led1.loc["2008-06-02", "signal_date"] == "2008-05-30"
    assert led1.loc["2008-07-01", "signal_date"] == "2008-06-30"
    assert math.isclose(float(led1.loc["2008-06-02", "traded_notional"]), 1.0, abs_tol=1e-12)
    assert math.isclose(float(led1.loc["2008-06-02", "trade_cost"]), 0.0005, abs_tol=1e-12)

    # fill_delay = 2: Day 1 enters on 2008-06-02 using 2008-05-29; NO double-trade on 2008-06-03;
    # July rebalance executes on 2008-07-02 (2nd trading day of July) using 2008-06-30 signal!
    led2 = run_multi_asset_engine(
        price_frames=prices,
        target_weights=sig["target_weights"],
        risky_tickers=("A", "B", "C"),
        cash_ticker="BIL",
        start_date="2008-06-02",
        cost_rate=0.0005,
        fill_delay=2,
    )
    traded_dates_2 = led2.index[led2["traded"]].tolist()
    assert traded_dates_2 == ["2008-06-02", "2008-07-02"]
    assert led2.loc["2008-06-02", "signal_date"] == "2008-05-29"
    assert led2.loc["2008-07-02", "signal_date"] == "2008-06-30"


def test_hand_verified_multi_asset_two_step_accounting_and_cost() -> None:
    """Hand-derived Day 1 entry, Day 2 drift-only hold, and Month-2 open rebalance cost."""
    # Dates: 2008-05-29, 2008-05-30, 2008-06-02 (Day 1), 2008-06-30 (Day 2), 2008-07-01 (Rebalance)
    dates = ["2008-05-29", "2008-05-30", "2008-06-02", "2008-06-30", "2008-07-01"]
    prices = {
        "A": _make_ohlc(dates, [100.0, 100.0, 110.0, 110.0, 121.0], opens=[100.0, 100.0, 100.0, 110.0, 121.0]),
        "B": _make_ohlc(dates, [100.0, 100.0, 100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0, 100.0, 100.0]),
        "BIL": _make_ohlc(dates, [100.0, 100.0, 100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0, 100.0, 100.0]),
    }
    # Explicit synthetic target weights indexed by signal_date:
    # Signal 2008-05-30 -> A=0.5, B=0.0, BIL=0.5 (used on Day 1 = 2008-06-02)
    # Signal 2008-06-30 -> A=0.0, B=0.4, BIL=0.6 (used on Rebalance = 2008-07-01)
    tw = pd.DataFrame(
        {
            "A": [np.nan, 0.5, 0.5, 0.0, 0.0],
            "B": [np.nan, 0.0, 0.0, 0.4, 0.4],
            "BIL": [np.nan, 0.5, 0.5, 0.6, 0.6],
        },
        index=pd.Index(dates, name="date"),
    )
    c = 0.001  # 10 bps
    led = run_multi_asset_engine(
        price_frames=prices,
        target_weights=tw,
        risky_tickers=("A", "B"),
        cash_ticker="BIL",
        start_date="2008-06-02",
        cost_rate=c,
        fill_delay=1,
    )
    # Day 1 (2008-06-02): V0=1.0, cost=0.001, open_post=0.999
    #   A_open_post = 0.4995, intraday A: 100 -> 110 (+10%) => A_close = 0.54945
    #   BIL_open_post = 0.4995, intraday flat => BIL_close = 0.4995
    #   close_equity = 1.04895
    assert math.isclose(float(led.loc["2008-06-02", "open_post_equity"]), 0.999, abs_tol=1e-12)
    assert math.isclose(float(led.loc["2008-06-02", "close_equity"]), 1.04895, abs_tol=1e-12)

    # Day 2 (2008-06-30): same month -> traded=False, prices flat -> equity unchanged 1.04895
    assert bool(led.loc["2008-06-30", "traded"]) is False
    assert math.isclose(float(led.loc["2008-06-30", "trade_cost"]), 0.0, abs_tol=1e-12)
    assert math.isclose(float(led.loc["2008-06-30", "close_equity"]), 1.04895, abs_tol=1e-12)

    # Day 3 (2008-07-01): overnight A jumps 110 -> 121 (+10%)!
    #   A_open_pre = 0.54945 * 1.1 = 0.604395
    #   B_open_pre = 0.0
    #   BIL_open_pre = 0.4995
    #   open_pre_equity = 1.103895
    #   drifted weights: w_A = 0.604395/1.103895, w_B = 0, w_BIL = 0.4995/1.103895
    #   target weights (from 2008-06-30): A=0.0, B=0.4, BIL=0.6
    #   sum |delta w| = |0 - w_A| + |0.4 - 0| + |0.6 - w_BIL|
    exp_open_pre = 0.604395 + 0.4995
    w_a_drift = 0.604395 / exp_open_pre
    w_bil_drift = 0.4995 / exp_open_pre
    sum_abs_dw = abs(0.0 - w_a_drift) + abs(0.4 - 0.0) + abs(0.6 - w_bil_drift)
    exp_notional = exp_open_pre * sum_abs_dw
    exp_cost = c * exp_notional
    exp_post = exp_open_pre - exp_cost

    assert bool(led.loc["2008-07-01", "traded"]) is True
    assert math.isclose(float(led.loc["2008-07-01", "open_pre_equity"]), exp_open_pre, abs_tol=1e-12)
    assert math.isclose(float(led.loc["2008-07-01", "traded_notional"]), exp_notional, abs_tol=1e-12)
    assert math.isclose(float(led.loc["2008-07-01", "trade_cost"]), exp_cost, abs_tol=1e-12)
    assert math.isclose(float(led.loc["2008-07-01", "close_equity"]), exp_post, abs_tol=1e-12)


def test_causal_prefix_invariance_and_sabotage_control() -> None:
    """SPEC 7.2: Corrupting all prices by 100x after date k must leave all outputs <= k identical."""
    world1 = _make_random_basket(seed=7, start="2008-01-02", periods=160)
    dates = list(world1["A"].index)
    split_idx = 110
    split_date = dates[split_idx]
    next_date = dates[split_idx + 1]

    world2: dict[str, pd.DataFrame] = {}
    for ticker, df in world1.items():
        mod = df.copy()
        mod.iloc[split_idx + 1 :, mod.columns.get_indexer(["open", "high", "low", "close"])] *= 100.0
        world2[ticker] = mod

    sig1 = compute_multi_asset_trend_weights(world1, ("A", "B", "C"), "BIL", lookback=20, vol_window=10)
    sig2 = compute_multi_asset_trend_weights(world2, ("A", "B", "C"), "BIL", lookback=20, vol_window=10)
    pd.testing.assert_frame_equal(
        sig1["target_weights"].loc[:split_date],
        sig2["target_weights"].loc[:split_date],
        check_exact=True,
    )

    for delay in (1, 2):
        led1 = run_multi_asset_engine(
            world1, sig1["target_weights"], ("A", "B", "C"), "BIL",
            start_date="2008-03-03", cost_rate=0.0005, fill_delay=delay,
        )
        led2 = run_multi_asset_engine(
            world2, sig2["target_weights"], ("A", "B", "C"), "BIL",
            start_date="2008-03-03", cost_rate=0.0005, fill_delay=delay,
        )
        pd.testing.assert_frame_equal(
            led1.loc[:split_date],
            led2.loc[:split_date],
            check_exact=True,
        )
        # Sabotage control: worlds MUST diverge immediately at next_date
        assert not math.isclose(
            float(led1.loc[next_date, "close_equity"]),
            float(led2.loc[next_date, "close_equity"]),
            rel_tol=1e-3,
        )


def test_randomized_accounting_conservation_and_offsets() -> None:
    """Across randomized paths, all-OFF months, and offsets 0/5/10/15, enforce simplex & conservation."""
    for seed in (11, 23, 37):
        prices = _make_random_basket(
            seed=seed, start="2008-01-02", periods=220,
            drift_a=-0.003 if seed == 23 else 0.001,
            drift_b=-0.003 if seed == 23 else -0.002,
            drift_c=-0.003 if seed == 23 else 0.0005,
        )
        sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=20, vol_window=10)
        for offset in (0, 5, 10, 15):
            led = run_multi_asset_engine(
                prices, sig["target_weights"], ("A", "B", "C"), "BIL",
                start_date="2008-03-03", cost_rate=0.0005, fill_delay=1, rebalance_offset=offset,
            )
            post_cols = [f"open_post_w_{t}" for t in ("A", "B", "C", "BIL")]
            close_cols = [f"close_w_{t}" for t in ("A", "B", "C", "BIL")]

            assert np.allclose(led[post_cols].sum(axis=1), 1.0, atol=1e-12)
            assert np.allclose(led[close_cols].sum(axis=1), 1.0, atol=1e-12)
            assert (led[post_cols].to_numpy() >= -1e-12).all()
            assert (led[post_cols].to_numpy() <= 1.0 + 1e-12).all()
            assert np.allclose(
                led["open_post_equity"],
                led["open_pre_equity"] - led["trade_cost"],
                atol=1e-12,
            )
            non_trade = led.loc[~led["traded"]]
            assert (non_trade["traded_notional"] == 0.0).all()
            assert (non_trade["trade_cost"] == 0.0).all()


def test_k1_reduction_matches_two_sided_v3_notional() -> None:
    """When K=1, multi-asset traded_notional == 2 * |delta w_1| * open_pre_equity."""
    prices_full = _make_random_basket(seed=99, start="2008-01-02", periods=90)
    prices_k1 = {"A": prices_full["A"], "BIL": prices_full["BIL"]}
    sig = compute_multi_asset_trend_weights(prices_k1, ("A",), "BIL", lookback=10, vol_window=10)
    led = run_multi_asset_engine(
        prices_k1, sig["target_weights"], ("A",), "BIL",
        start_date="2008-02-01", cost_rate=0.0005, fill_delay=1,
    )
    rebal_rows = led.iloc[1:].loc[led.iloc[1:]["traded"]]
    assert len(rebal_rows) >= 2
    for _, row in rebal_rows.iterrows():
        expected = 2.0 * abs(float(row["target_w_A"]) - float(row["drifted_w_A"])) * float(row["open_pre_equity"])
        assert math.isclose(float(row["traded_notional"]), expected, abs_tol=1e-12)


def test_input_guards_and_manifest_tamper_rejection(tmp_path: Path) -> None:
    """Fail closed on cost_rate >= 0.5, NaN/bool params, misaligned dates, and 1-byte CSV tamper."""
    prices = _make_random_basket(seed=5, start="2008-01-02", periods=50)
    sig = compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=5, vol_window=5)

    with pytest.raises(ValueError, match="cost_rate"):
        run_multi_asset_engine(prices, sig["target_weights"], ("A", "B", "C"), "BIL", "2008-02-01", cost_rate=0.5)
    with pytest.raises(ValueError, match="cost_rate"):
        run_multi_asset_engine(prices, sig["target_weights"], ("A", "B", "C"), "BIL", "2008-02-01", cost_rate=float("nan"))
    with pytest.raises(ValueError, match="bool"):
        compute_multi_asset_trend_weights(prices, ("A", "B", "C"), "BIL", lookback=True, vol_window=5)  # type: ignore[arg-type]

    # Trailing extra date on one ticker must fail alignment
    bad_prices = dict(prices)
    bad_prices["BIL"] = prices["BIL"].iloc[:-1]
    with pytest.raises(ValueError, match="align|date"):
        compute_multi_asset_trend_weights(bad_prices, ("A", "B", "C"), "BIL", lookback=5, vol_window=5)

    # Manifest SHA-256 tamper detection
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    files_meta: dict[str, dict[str, object]] = {}
    tickers_meta: dict[str, dict[str, object]] = {}
    for t, df in prices.items():
        fname = f"{t.lower()}_daily_adj.csv"
        out = df.reset_index()
        out.to_csv(data_dir / fname, index=False)
        sha = compute_sha256(data_dir / fname)
        files_meta[fname] = {"ticker": t, "row_count": len(out), "sha256": sha}
        tickers_meta[t] = {"adj_file": fname, "adj_sha256": sha}

    manifest_path = data_dir / "MANIFEST.json"
    manifest_path.write_text(json.dumps({"files": files_meta, "tickers": tickers_meta}), encoding="utf-8")
    verified = verify_manifest_hashes(data_dir)
    assert set(verified["tickers"].keys()) == {"A", "B", "C", "BIL"}

    basket = load_aligned_basket(
        risky_tickers=("A", "B", "C"),
        cash_ticker="BIL",
        data_dir=data_dir,
        start_date="2008-02-01",
        min_warmup_bars=10,
        max_fill_delay=2,
    )
    assert len(basket["trading_dates"]) > 10

    # Tamper 1 byte in a_daily_adj.csv -> must raise ValueError
    p = data_dir / "a_daily_adj.csv"
    raw_bytes = p.read_bytes()
    p.write_bytes(raw_bytes + b" ")
    assert hashlib.sha256(p.read_bytes()).hexdigest() != files_meta["a_daily_adj.csv"]["sha256"]
    with pytest.raises(ValueError, match="SHA-256|mismatch"):
        verify_manifest_hashes(data_dir)
