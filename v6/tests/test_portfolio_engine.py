"""100%-synthetic TDD tests for Genesis v6 two-step daily accounting engine."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v6.portfolio_engine import REBALANCE_EPS, run_engine
from v6.portfolio_signal import compute_stage2_dual_weights
from v6.tests.conftest import (
    make_business_dates,
    make_synthetic_multi_asset_frames,
    make_synthetic_ohlcv,
)


def test_day0_entry_cost_and_center_buffer_vs_edge_rebalance() -> None:
    dates = make_business_dates("2020-01-02", 6)
    flat = make_synthetic_ohlcv(dates, [100.0] * 6)
    risky = {"SPY": flat.copy(), "IEF": flat.copy(), "GLD": flat.copy()}
    cash = flat.copy()

    # Day 0 enters at (0.50, 0.30, 0.20, 0.00); Day 1 shifts target SPY to 0.40 (+0.10 BIL) -> breaches +-5 pp
    tw = pd.DataFrame(
        [
            [0.50, 0.30, 0.20, 0.00],  # idx 0 (signal for day 1)
            [0.40, 0.30, 0.20, 0.10],  # idx 1 (signal for day 2)
            [0.40, 0.30, 0.20, 0.10],
            [0.40, 0.30, 0.20, 0.10],
            [0.40, 0.30, 0.20, 0.10],
            [0.40, 0.30, 0.20, 0.10],
        ],
        index=pd.Index(dates, name="date"),
        columns=["SPY", "IEF", "GLD", "BIL"],
    )

    res_center = run_engine(
        risky, cash, tw, start_date=dates[1], rebalance_mode="daily_center_buffer", rebalance_buffer=0.05, cost_rate=0.001
    )
    led_c = res_center["ledger"]
    # Day 0 entry cost = 0.001 * 1.0 = 0.001 -> close_equity[0] = 0.999
    assert float(led_c["open_post_equity"].iloc[0]) == pytest.approx(0.999, abs=1e-12)
    # Day 1 breaches SPY by 10 pp -> center resets all the way to SPY=0.40, BIL=0.10 (2-way notional = 0.20 * 0.999)
    assert bool(led_c["traded"].iloc[1]) is True
    assert float(led_c["open_post_w_SPY"].iloc[1]) == pytest.approx(0.40, abs=1e-12)
    assert float(led_c["open_post_w_BIL"].iloc[1]) == pytest.approx(0.10, abs=1e-12)
    assert float(led_c["traded_notional"].iloc[1]) == pytest.approx(0.999 * 0.20, abs=1e-12)

    # Edge ablation clips SPY only to nearest boundary 0.45, BIL=0.05 (half the traded notional)
    res_edge = run_engine(
        risky, cash, tw, start_date=dates[1], rebalance_mode="daily_ntz_edge", rebalance_buffer=0.05, cost_rate=0.001
    )
    led_e = res_edge["ledger"]
    assert float(led_e["open_post_w_SPY"].iloc[1]) == pytest.approx(0.45, abs=1e-12)
    assert float(led_e["open_post_w_BIL"].iloc[1]) == pytest.approx(0.05, abs=1e-12)
    assert float(led_e["traded_notional"].iloc[1]) == pytest.approx(0.999 * 0.10, abs=1e-12)


def test_exact_5pp_boundary_holds_while_above_eps_trades() -> None:
    dates = make_business_dates("2020-01-02", 5)
    flat = make_synthetic_ohlcv(dates, [100.0] * 5)
    risky = {"SPY": flat.copy(), "IEF": flat.copy(), "GLD": flat.copy()}
    cash = flat.copy()

    # Exact +0.05 + 0.5*EPS -> must NOT trade
    tw_hold = pd.DataFrame(
        [
            [0.50, 0.30, 0.20, 0.00],
            [0.45 - 0.5 * REBALANCE_EPS, 0.30, 0.20, 0.05 + 0.5 * REBALANCE_EPS],
            [0.45 - 0.5 * REBALANCE_EPS, 0.30, 0.20, 0.05 + 0.5 * REBALANCE_EPS],
            [0.45 - 0.5 * REBALANCE_EPS, 0.30, 0.20, 0.05 + 0.5 * REBALANCE_EPS],
            [0.45 - 0.5 * REBALANCE_EPS, 0.30, 0.20, 0.05 + 0.5 * REBALANCE_EPS],
        ],
        index=pd.Index(dates, name="date"),
        columns=["SPY", "IEF", "GLD", "BIL"],
    )
    res_hold = run_engine(risky, cash, tw_hold, start_date=dates[1], rebalance_mode="daily_center_buffer", rebalance_buffer=0.05)
    assert bool(res_hold["ledger"]["traded"].iloc[1]) is False

    # Breach by 0.05 + 1e-6 -> MUST trade back to center
    tw_go = tw_hold.copy()
    tw_go.iloc[1:, 0] = 0.45 - 1e-6
    tw_go.iloc[1:, 3] = 0.05 + 1e-6
    res_go = run_engine(risky, cash, tw_go, start_date=dates[1], rebalance_mode="daily_center_buffer", rebalance_buffer=0.05)
    assert bool(res_go["ledger"]["traded"].iloc[1]) is True
    assert float(res_go["ledger"]["open_post_w_SPY"].iloc[1]) == pytest.approx(0.45 - 1e-6, abs=1e-12)


def test_ntz_edge_simplex_projection_prevents_negative_cash() -> None:
    dates = make_business_dates("2020-01-02", 5)
    flat = make_synthetic_ohlcv(dates, [100.0] * 5)
    risky = {"SPY": flat.copy(), "IEF": flat.copy(), "GLD": flat.copy()}
    cash = flat.copy()

    # Day 0: SPY=0.60, IEF=0.25, GLD=0.15, BIL=0.00 -> Day 1 target SPY=0.50, IEF=0.35, GLD=0.15, BIL=0.00
    # Naive edge clip would give SPY=0.55, IEF=0.30, GLD=0.15 (sum=1.00); now push GLD to 0.20 & SPY=0.45, IEF=0.35:
    # pre=(0.60,0.25,0.15), target=(0.45,0.35,0.20), B=0.05 -> lower=(0.40,0.30,0.15), upper=(0.50,0.40,0.25)
    # tilde=(0.50, 0.30, 0.15) -> sum=0.95. Now test case where sum(tilde) > 1.0:
    # pre=(0.58, 0.27, 0.15), target=(0.50, 0.30, 0.20) -> B=0.04 -> tilde=(0.54, 0.27, 0.16) sum=0.97;
    # Make SPY=0.54 (above 0.50), IEF=0.34 (above 0.30), GLD=0.12 (below 0.20, clipped to 0.16) -> sum=1.04!
    tw = pd.DataFrame(
        [
            [0.54, 0.34, 0.12, 0.00],
            [0.50, 0.30, 0.20, 0.00],
            [0.50, 0.30, 0.20, 0.00],
            [0.50, 0.30, 0.20, 0.00],
            [0.50, 0.30, 0.20, 0.00],
        ],
        index=pd.Index(dates, name="date"),
        columns=["SPY", "IEF", "GLD", "BIL"],
    )
    res = run_engine(risky, cash, tw, start_date=dates[1], rebalance_mode="daily_ntz_edge", rebalance_buffer=0.04)
    led = res["ledger"]
    w_row = [float(led[f"open_post_w_{t}"].iloc[1]) for t in ("SPY", "IEF", "GLD", "BIL")]
    assert min(w_row) >= -1e-12
    assert sum(w_row) == pytest.approx(1.0, abs=1e-12)
    assert w_row[3] == pytest.approx(0.0, abs=1e-12)
    assert w_row[2] == pytest.approx(0.16, abs=1e-12)


def test_randomized_accounting_conservation_and_causal_prefix_invariance() -> None:
    dates, risky, cash = make_synthetic_multi_asset_frames(n_days=150, seed=99)
    base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    sig = compute_stage2_dual_weights(risky, base, target_vol=0.08, vol_window_short=15, vol_window_long=45)
    res = run_engine(risky, cash, sig["target_weights"], start_date=dates[50], rebalance_mode="daily_center_buffer", cost_rate=0.0003)
    led = res["ledger"]

    # Accounting conservation every single day
    expected_post = led["open_pre_equity"] - 0.0003 * led["traded_notional"]
    np.testing.assert_allclose(led["open_post_equity"].to_numpy(), expected_post.to_numpy(), atol=1e-14)
    w_cols = [f"close_w_{t}" for t in ("SPY", "IEF", "GLD", "BIL")]
    np.testing.assert_allclose(led[w_cols].sum(axis=1).to_numpy(), 1.0, atol=1e-12)
    assert (led[w_cols].to_numpy() >= -1e-12).all()

    # Causal prefix invariance: shock all prices after active day 40 -> ledger[0..40] bit-identical
    cut_global = 50 + 40
    shocked_r = {t: df.copy() for t, df in risky.items()}
    for df_s in shocked_r.values():
        df_s.iloc[cut_global + 1 :, :4] *= 0.5
    shocked_c = cash.copy()
    shocked_c.iloc[cut_global + 1 :, :4] *= 1.1
    sig_s = compute_stage2_dual_weights(shocked_r, base, target_vol=0.08, vol_window_short=15, vol_window_long=45)
    res_s = run_engine(shocked_r, shocked_c, sig_s["target_weights"], start_date=dates[50], rebalance_mode="daily_center_buffer", cost_rate=0.0003)
    pd.testing.assert_frame_equal(led.iloc[:41], res_s["ledger"].iloc[:41], atol=1e-15, rtol=0.0)


def test_periodic_21d_offsets_and_monthly_eom_check() -> None:
    dates, risky, cash = make_synthetic_multi_asset_frames(n_days=120, seed=7)
    base = {"SPY": 0.50, "IEF": 0.30, "GLD": 0.20}
    sig = compute_stage2_dual_weights(risky, base, target_vol=0.08, vol_window_short=10, vol_window_long=30)
    res_off3 = run_engine(
        risky, cash, sig["target_weights"], start_date=dates[35], rebalance_mode="periodic_21d", rebalance_offset=3
    )
    traded_steps = [i for i, flag in enumerate(res_off3["ledger"]["traded"]) if bool(flag)]
    expected_steps = [0] + [i for i in range(1, len(res_off3["ledger"])) if (i - 1) % 21 == 3]
    assert traded_steps == expected_steps

    res_eom = run_engine(
        risky, cash, sig["target_weights"], start_date=dates[35], rebalance_mode="monthly_eom_check"
    )
    assert res_eom["rebalance_count"] >= 3
