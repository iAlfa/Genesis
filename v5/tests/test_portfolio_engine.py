"""TDD tests for two-step multi-asset engine, Carver NTZ edge-rebal, simplex conservation & causality."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v5.portfolio_engine import REBALANCE_EPS, run_engine
from v5.portfolio_signal import compute_stage2_weights
from v5.tests.conftest import make_business_dates, make_synthetic_multi_asset_frames, make_synthetic_ohlcv


def _constant_target_weights(
    dates: list[str],
    w_spy: float,
    w_ief: float,
    w_gld: float,
) -> pd.DataFrame:
    w_cash = 1.0 - (w_spy + w_ief + w_gld)
    return pd.DataFrame(
        {
            "SPY": np.full(len(dates), w_spy),
            "IEF": np.full(len(dates), w_ief),
            "GLD": np.full(len(dates), w_gld),
            "BIL": np.full(len(dates), w_cash),
        },
        index=pd.Index(dates, name="date"),
    )


def test_day0_entry_cost_and_ntz_edge_vs_center_rebalance() -> None:
    """Hand-verify Day 0 entry fee, exact ±5pp edge hold, and nearest-edge trade on breach."""
    dates = make_business_dates("2020-01-02", 4)
    # Target weights constant: (0.40, 0.30, 0.15, cash=0.15)
    # Day 0 = dates[1] (signal from dates[0]): flat intraday 100->100
    # Day 1 = dates[2] overnight: SPY doubles? Construct exact drift:
    # Make Day 1 open: SPY=120 (+20%), IEF=100, GLD=100, BIL=100
    # Pre-trade vals at Day 1 open (per $0.9997 post-Day0):
    # w_pre before normalizing: SPY=0.40*1.20=0.48, IEF=0.30, GLD=0.15, BIL=0.15 -> sum=1.08
    # w_pre = (0.48/1.08, 0.30/1.08, 0.15/1.08, 0.15/1.08) = (0.444444, 0.277778, 0.138889, 0.138889)
    # Max diff from target (0.40, 0.30, 0.15) is SPY: +0.044444 <= 0.05 -> NO TRADE!
    # Day 2 = dates[3] open: make SPY jump further to 125 (close prev=120 -> open=125)
    # Vals: SPY=0.40*1.25=0.50, others unchanged -> sum=1.10 -> w_pre_SPY=0.50/1.10=0.454545 (+0.054545 > 0.05 -> BREACH!)
    # Under daily_ntz_edge: SPY clips to 0.40+0.05=0.45; IEF stays at 0.30/1.10=0.272727 (inside [0.25, 0.35]!);
    # GLD stays at 0.15/1.10=0.136364 (inside [0.10, 0.20]!); BIL becomes 1 - (0.45 + 0.272727 + 0.136364) = 0.140909!
    spy = make_synthetic_ohlcv(dates, [100.0, 100.0, 120.0, 125.0], opens=[100.0, 100.0, 120.0, 125.0])
    ief = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0, 100.0])
    gld = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0, 100.0])
    bil = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0, 100.0])

    tw = _constant_target_weights(dates, 0.40, 0.30, 0.15)
    cost = 0.0003  # 3 bps

    res_edge = run_engine(
        risky_frames={"SPY": spy, "IEF": ief, "GLD": gld},
        cash_df=bil,
        target_weights=tw,
        start_date=dates[1],
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=0.05,
        cost_rate=cost,
        fill_delay=1,
    )
    ledger = res_edge["ledger"]
    # Day 0: traded_notional = 1.0, cost = 0.0003, close_equity = 0.9997
    assert bool(ledger["traded"].iloc[0]) is True
    assert float(ledger["traded_notional"].iloc[0]) == pytest.approx(1.0, abs=1e-12)
    assert float(ledger["close_equity"].iloc[0]) == pytest.approx(1.0 - cost, abs=1e-12)

    # Day 1 (dates[2]): breach 0.04444 < 0.05 -> NO TRADE
    assert bool(ledger["traded"].iloc[1]) is False
    assert float(ledger["traded_notional"].iloc[1]) == 0.0

    # Day 2 (dates[3]): SPY breached -> clips ONLY SPY to 0.45 edge, IEF/GLD untouched!
    assert bool(ledger["traded"].iloc[2]) is True
    assert float(ledger["open_post_w_SPY"].iloc[2]) == pytest.approx(0.45, abs=1e-12)
    assert float(ledger["open_post_w_IEF"].iloc[2]) == pytest.approx(0.30 / 1.10, abs=1e-12)
    assert float(ledger["open_post_w_GLD"].iloc[2]) == pytest.approx(0.15 / 1.10, abs=1e-12)
    assert float(ledger["open_post_w_BIL"].iloc[2]) == pytest.approx(1.0 - 0.45 - 0.30 / 1.10 - 0.15 / 1.10, abs=1e-12)

    # Compare turnover vs daily_center_buffer -> edge must trade strictly less on Day 2!
    res_center = run_engine(
        risky_frames={"SPY": spy, "IEF": ief, "GLD": gld},
        cash_df=bil,
        target_weights=tw,
        start_date=dates[1],
        rebalance_mode="daily_center_buffer",
        rebalance_buffer=0.05,
        cost_rate=cost,
        fill_delay=1,
    )
    assert float(res_center["ledger"]["open_post_w_SPY"].iloc[2]) == pytest.approx(0.40, abs=1e-12)
    assert float(res_edge["ledger"]["traded_notional"].iloc[2]) < float(res_center["ledger"]["traded_notional"].iloc[2])


def test_ntz_edge_simplex_surplus_projection_prevents_negative_cash() -> None:
    """Prove mathematical projection keeps cash >= 0 and weights in box when cash=0% & 1 asset plunges."""
    dates = make_business_dates("2020-01-02", 3)
    # Target = (0.50, 0.30, 0.20, cash=0.0)
    # At Day 1 open: make SPY=106 (+6%), IEF=113.333 (+13.33%), GLD=65 (-35%)
    # Numerator weights before sum: SPY=0.53, IEF=0.34, GLD=0.13 -> sum = 1.00!
    # So w_pre = (0.53, 0.34, 0.13, BIL=0.00)!
    # GLD breached 0.20 - 0.05 = 0.15!
    # Clipped tilde_w = (0.53, 0.34, 0.15) -> sum = 1.02 (would require -2% cash borrowing without projection!)
    # Surplus over target = (0.03, 0.04, 0.00), sum_surplus = 0.07; excess E = 0.02
    # Exact projection: SPY = 0.53 - 0.02*(3/7), IEF = 0.34 - 0.02*(4/7), GLD = 0.15, BIL = 0.00
    spy = make_synthetic_ohlcv(dates, [100.0, 100.0, 106.0], opens=[100.0, 100.0, 106.0])
    ief = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0 * (0.34 / 0.30)], opens=[100.0, 100.0, 100.0 * (0.34 / 0.30)])
    gld = make_synthetic_ohlcv(dates, [100.0, 100.0, 65.0], opens=[100.0, 100.0, 65.0])
    bil = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0])

    tw = _constant_target_weights(dates, 0.50, 0.30, 0.20)
    res = run_engine(
        risky_frames={"SPY": spy, "IEF": ief, "GLD": gld},
        cash_df=bil,
        target_weights=tw,
        start_date=dates[1],
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=0.05,
        cost_rate=0.0,
        fill_delay=1,
    )
    row = res["ledger"].iloc[1]
    assert bool(row["traded"]) is True
    assert float(row["open_post_w_SPY"]) == pytest.approx(0.53 - 0.02 * (3.0 / 7.0), abs=1e-12)
    assert float(row["open_post_w_IEF"]) == pytest.approx(0.34 - 0.02 * (4.0 / 7.0), abs=1e-12)
    assert float(row["open_post_w_GLD"]) == pytest.approx(0.15, abs=1e-12)
    assert float(row["open_post_w_BIL"]) == pytest.approx(0.0, abs=1e-12)
    # All assets stay within [w* - 0.05, w* + 0.05] and [0, 1]
    assert 0.45 <= float(row["open_post_w_SPY"]) <= 0.55
    assert 0.25 <= float(row["open_post_w_IEF"]) <= 0.35
    assert 0.15 <= float(row["open_post_w_GLD"]) <= 0.25


def test_exact_5pp_boundary_holds_while_above_eps_trades() -> None:
    """Boundary check: drift == 0.05 holds; 0.05 + 1e-8 trades."""
    dates = make_business_dates("2020-01-02", 3)
    # Target (0.50, 0.00, 0.00, BIL=0.50) at Day 0 open
    # Day 1 open: solve SPY return factor r so w_pre_SPY = (0.50 * r) / (0.50 * r + 0.50) = target_w_day1
    # r = w / (1 - w)
    def _run_with_w(target_w_day1: float) -> bool:
        r = target_w_day1 / (1.0 - target_w_day1)
        spy = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0 * r], opens=[100.0, 100.0, 100.0 * r])
        ief = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0])
        gld = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0])
        bil = make_synthetic_ohlcv(dates, [100.0, 100.0, 100.0], opens=[100.0, 100.0, 100.0])
        tw = _constant_target_weights(dates, 0.50, 0.0, 0.0)
        res = run_engine(
            risky_frames={"SPY": spy, "IEF": ief, "GLD": gld},
            cash_df=bil,
            target_weights=tw,
            start_date=dates[1],
            rebalance_mode="daily_ntz_edge",
            rebalance_buffer=0.05,
            cost_rate=0.0003,
            fill_delay=1,
        )
        return bool(res["ledger"]["traded"].iloc[1])

    assert _run_with_w(0.55) is False
    assert _run_with_w(0.55 + 0.5 * REBALANCE_EPS) is False
    assert _run_with_w(0.55 + 1e-8) is True


def test_periodic_21d_offsets_trade_on_exact_schedule() -> None:
    _, risky, cash_df = make_synthetic_multi_asset_frames(n_days=90, seed=11)
    dates = list(cash_df.index)
    sig = compute_stage2_weights(risky, {"SPY": 0.5, "IEF": 0.3, "GLD": 0.2}, target_vol=0.08, vol_window=20)
    res = run_engine(
        risky_frames=risky,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=dates[25],
        rebalance_mode="periodic_21d",
        rebalance_offset=3,
        cost_rate=0.0003,
    )
    ledger = res["ledger"]
    traded_steps = [i for i, t in enumerate(ledger["traded"]) if bool(t)]
    assert traded_steps[0] == 0  # Day 0 initial entry
    for s in traded_steps[1:]:
        assert (s - 1) % 21 == 3


def test_randomized_accounting_conservation_and_causal_prefix_invariance() -> None:
    dates, risky, cash_df = make_synthetic_multi_asset_frames(n_days=140, seed=99)
    base_w = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    sig = compute_stage2_weights(risky, base_w, target_vol=0.08, vol_window=20)

    res = run_engine(
        risky_frames=risky,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=dates[25],
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        fill_delay=1,
    )
    ledger = res["ledger"]
    post_cols = [f"open_post_w_{t}" for t in ("SPY", "IEF", "GLD", "BIL")]
    close_cols = [f"close_w_{t}" for t in ("SPY", "IEF", "GLD", "BIL")]
    w_post_mat = ledger[post_cols].to_numpy(dtype=float)
    w_close_mat = ledger[close_cols].to_numpy(dtype=float)

    assert np.all((w_post_mat >= -1e-12) & (w_post_mat <= 1.0 + 1e-12))
    assert np.allclose(w_post_mat.sum(axis=1), 1.0, atol=1e-12)
    assert np.allclose(w_close_mat.sum(axis=1), 1.0, atol=1e-12)
    assert np.allclose(
        ledger["open_post_equity"],
        ledger["open_pre_equity"] - 0.0003 * ledger["traded_notional"],
        atol=1e-12,
    )

    # Causal prefix-invariance: mutate prices strictly after date k = dates[80]
    risky_b = {t: df.copy() for t, df in risky.items()}
    cash_b = cash_df.copy()
    for df in list(risky_b.values()) + [cash_b]:
        df.iloc[81:] = df.iloc[81:] * 99.0
    sig_b = compute_stage2_weights(risky_b, base_w, target_vol=0.08, vol_window=20)
    res_b = run_engine(
        risky_frames=risky_b,
        cash_df=cash_b,
        target_weights=sig_b["target_weights"],
        start_date=dates[25],
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        fill_delay=1,
    )
    # Up to and including dates[80] (slice :56 since start=dates[25] -> 80-25+1=56 rows), MUST BE BIT-IDENTICAL!
    pd.testing.assert_frame_equal(ledger.iloc[:56], res_b["ledger"].iloc[:56], check_exact=True)

    # And with fill_delay=2, strictly causal up to dates[80] too!
    res_d2_a = run_engine(
        risky_frames=risky,
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=dates[25],
        cost_rate=0.0003,
        fill_delay=2,
    )
    res_d2_b = run_engine(
        risky_frames=risky_b,
        cash_df=cash_b,
        target_weights=sig_b["target_weights"],
        start_date=dates[25],
        cost_rate=0.0003,
        fill_delay=2,
    )
    pd.testing.assert_frame_equal(res_d2_a["ledger"].iloc[:56], res_d2_b["ledger"].iloc[:56], check_exact=True)
