"""Automated V3-DEC-15 Stage 0 synthetic injection verification tests.

SPEC_v3.0.md Section 6 mandates two synthetic injection tests before Stage 1 using
the locked Stage 0 centre parameters (target_vol=8%, N=40, buffer=5 pp, cost=3 bps):
  (a) Synthetic volatility spike verifying immediate next-open de-risking to exact
      `target_vol / rms_vol` with `<= 1e-6` parity against `v3/portfolio_engine.py`.
  (b) Synthetic drift sequence bracketing the 5 pp rebalance buffer:
      - `0.0499` holds (`traded == False`)
      - `0.0500` exact boundary holds (`traded == False`, `REBALANCE_EPS` guard)
      - `0.0501` rebalances (`traded == True`, exact target weight & 2-sided cost)
      with `<= 1e-6` parity against `v3/portfolio_engine.py`.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from v3.portfolio_engine import run_portfolio_engine
from v3.shadow.decision import (
    LOCKED_COST_RATE,
    LOCKED_REBALANCE_BUFFER,
    LOCKED_TARGET_VOL,
    LOCKED_VOL_WINDOW,
    PARITY_TOL,
    ShadowState,
    compute_live_target_weight,
    evaluate_live_day,
)
from v3.vol_signal import compute_vol_target_weights


def _make_ohlc_from_returns(
    daily_returns: list[float],
    start_date: str = "2026-01-02",
    initial_close: float = 100.0,
) -> pd.DataFrame:
    n_days = len(daily_returns) + 1
    dates = pd.bdate_range(start=start_date, periods=n_days).strftime("%Y-%m-%d").tolist()
    closes = np.empty(n_days, dtype=float)
    opens = np.empty(n_days, dtype=float)
    closes[0] = initial_close
    opens[0] = initial_close
    for idx, r in enumerate(daily_returns, start=1):
        prev_c = closes[idx - 1]
        opens[idx] = prev_c * (1.0 + 0.3 * r)
        closes[idx] = prev_c * (1.0 + r)
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": np.maximum(opens, closes) * 1.001,
            "low": np.minimum(opens, closes) * 0.999,
            "close": closes,
            "volume": np.full(n_days, 1_000_000, dtype=int),
        }
    )


def _check_ledger_parity(
    live_records: list[dict[str, Any]],
    eng_ledger: pd.DataFrame,
) -> dict[str, float | bool]:
    """Shared parity comparison against `v3/portfolio_engine.py` ledger (Finding 7)."""
    max_w_diff = max(
        max(
            abs(r["target_eq_weight"] - float(eng_ledger.loc[r["date"], "target_eq_weight"])),
            abs(r["open_post_eq_weight"] - float(eng_ledger.loc[r["date"], "open_post_eq_weight"])),
            abs(r["close_eq_weight"] - float(eng_ledger.loc[r["date"], "close_eq_weight"])),
        )
        for r in live_records
    )
    max_eq_diff = max(
        abs(r["close_equity"] - float(eng_ledger.loc[r["date"], "close_equity"]))
        for r in live_records
    )
    trade_flags_match = all(
        bool(r["traded"]) == bool(eng_ledger.loc[r["date"], "traded"]) for r in live_records
    )
    parity_ok = bool(max_w_diff <= PARITY_TOL and max_eq_diff <= PARITY_TOL and trade_flags_match)
    return {
        "parity_ok": parity_ok,
        "max_weight_parity_diff": float(max_w_diff),
        "max_equity_parity_diff": float(max_eq_diff),
        "trade_flags_match": trade_flags_match,
    }


def run_vol_spike_injection() -> dict[str, Any]:
    """Inject a sudden volatility spike after calm regime and verify next-open de-risking & parity."""
    calm_pattern = [0.002 if i % 2 == 0 else -0.002 for i in range(50)]
    spike_return = -0.08
    all_rets = calm_pattern + [spike_return, 0.001, -0.001, 0.001]

    eq_df = _make_ohlc_from_returns(all_rets, start_date="2026-01-02")
    shy_df = _make_ohlc_from_returns(
        [0.0001] * len(all_rets), start_date="2026-01-02", initial_close=80.0
    )

    dates = eq_df["date"].tolist()
    start_idx = 45
    spike_idx = 51
    derisk_idx = spike_idx + 1

    eq_closes = eq_df.set_index("date")["close"].astype(float)
    state: ShadowState | None = None
    live_records: list[dict[str, Any]] = []
    for d_idx in range(start_idx, len(dates)):
        sig_date = dates[d_idx - 1]
        sig = compute_live_target_weight(
            eq_closes, sig_date, target_vol=LOCKED_TARGET_VOL, window=LOCKED_VOL_WINDOW
        )
        rec, state = evaluate_live_day(
            state=state,
            curr_date=dates[d_idx],
            signal_date=sig_date,
            target_eq_weight=float(sig["target_eq_weight"]),
            eq_open=float(eq_df["open"].iloc[d_idx]),
            eq_close=float(eq_df["close"].iloc[d_idx]),
            shy_open=float(shy_df["open"].iloc[d_idx]),
            shy_close=float(shy_df["close"].iloc[d_idx]),
            prev_eq_close=float(eq_df["close"].iloc[d_idx - 1]),
            prev_shy_close=float(shy_df["close"].iloc[d_idx - 1]),
            rebalance_buffer=LOCKED_REBALANCE_BUFFER,
            cost_rate=LOCKED_COST_RATE,
        )
        live_records.append(rec)

    eng_weights = compute_vol_target_weights(
        eq_closes, target_vol=LOCKED_TARGET_VOL, window=LOCKED_VOL_WINDOW
    )["target_eq_weight"]
    eng_ledger = run_portfolio_engine(
        eq_df,
        shy_df,
        eng_weights,
        start_date=dates[start_idx],
        rebalance_buffer=LOCKED_REBALANCE_BUFFER,
        cost_rate=LOCKED_COST_RATE,
        fill_delay=1,
    )

    expected_rms = math.sqrt((39.0 * (0.002 ** 2) + (spike_return ** 2)) / 40.0) * math.sqrt(252.0)
    expected_w_derisk = min(1.0, LOCKED_TARGET_VOL / expected_rms)

    rec_by_date = {r["date"]: r for r in live_records}
    pre_spike_rec = rec_by_date[dates[spike_idx]]
    derisk_rec = rec_by_date[dates[derisk_idx]]
    parity = _check_ledger_parity(live_records, eng_ledger)

    pre_spike_was_capped = math.isclose(pre_spike_rec["target_eq_weight"], 1.0, abs_tol=1e-12)
    derisk_traded = bool(derisk_rec["traded"])
    derisk_weight_exact = math.isclose(
        derisk_rec["open_post_eq_weight"], expected_w_derisk, rel_tol=0.0, abs_tol=1e-12
    )
    passed = bool(
        pre_spike_was_capped and derisk_traded and derisk_weight_exact and parity["parity_ok"]
    )

    return {
        "name": "vol_spike_next_open_derisking",
        "passed": passed,
        "spike_date": dates[spike_idx],
        "derisk_open_date": dates[derisk_idx],
        "pre_spike_weight": float(pre_spike_rec["target_eq_weight"]),
        "expected_derisk_weight": float(expected_w_derisk),
        "actual_derisk_weight": float(derisk_rec["open_post_eq_weight"]),
        "derisk_traded": derisk_traded,
        "max_weight_parity_diff": parity["max_weight_parity_diff"],
        "max_equity_parity_diff": parity["max_equity_parity_diff"],
        "trade_flags_match": parity["trade_flags_match"],
    }


def run_rebalance_buffer_injection() -> dict[str, Any]:
    """Inject target sequence bracketing 0.05 (0.0499 holds, 0.0500 holds, 0.0501 rebalances)."""
    dates = ["2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04", "2026-06-05"]
    eq_df = pd.DataFrame(
        {
            "date": dates,
            "open": [100.0] * 5,
            "high": [100.0] * 5,
            "low": [100.0] * 5,
            "close": [100.0] * 5,
            "volume": [1000] * 5,
        }
    )
    shy_df = pd.DataFrame(
        {
            "date": dates,
            "open": [80.0] * 5,
            "high": [80.0] * 5,
            "low": [80.0] * 5,
            "close": [80.0] * 5,
            "volume": [1000] * 5,
        }
    )
    weights = pd.Series([0.5000, 0.5499, 0.5500, 0.5501, 0.5501], index=dates, dtype=float)

    state: ShadowState | None = None
    live_records: list[dict[str, Any]] = []
    for d_idx in range(1, len(dates)):
        sig_date = dates[d_idx - 1]
        rec, state = evaluate_live_day(
            state=state,
            curr_date=dates[d_idx],
            signal_date=sig_date,
            target_eq_weight=float(weights.loc[sig_date]),
            eq_open=100.0,
            eq_close=100.0,
            shy_open=80.0,
            shy_close=80.0,
            prev_eq_close=100.0,
            prev_shy_close=80.0,
            rebalance_buffer=LOCKED_REBALANCE_BUFFER,
            cost_rate=LOCKED_COST_RATE,
        )
        live_records.append(rec)

    eng_ledger = run_portfolio_engine(
        eq_df,
        shy_df,
        weights,
        start_date=dates[1],
        rebalance_buffer=LOCKED_REBALANCE_BUFFER,
        cost_rate=LOCKED_COST_RATE,
        fill_delay=1,
    )

    by_date = {r["date"]: r for r in live_records}
    hold_0499_ok = (by_date[dates[2]]["traded"] is False) and (by_date[dates[2]]["trade_cost"] == 0.0)
    hold_0500_ok = (by_date[dates[3]]["traded"] is False) and (by_date[dates[3]]["trade_cost"] == 0.0)
    trade_0501_ok = (
        (by_date[dates[4]]["traded"] is True)
        and math.isclose(by_date[dates[4]]["open_post_eq_weight"], 0.5501, abs_tol=1e-12)
        and math.isclose(
            by_date[dates[4]]["trade_cost"],
            2.0 * LOCKED_COST_RATE * 0.0501 * by_date[dates[4]]["open_pre_equity"],
            rel_tol=1e-12,
        )
    )
    parity = _check_ledger_parity(live_records, eng_ledger)
    passed = bool(hold_0499_ok and hold_0500_ok and trade_0501_ok and parity["parity_ok"])

    return {
        "name": "rebalance_buffer_5pp_bracket",
        "passed": passed,
        "hold_0499_ok": hold_0499_ok,
        "hold_0500_ok": hold_0500_ok,
        "trade_0501_ok": trade_0501_ok,
        "max_weight_parity_diff": parity["max_weight_parity_diff"],
        "max_equity_parity_diff": parity["max_equity_parity_diff"],
        "trade_flags_match": parity["trade_flags_match"],
    }


def run_all_stage0_injections() -> dict[str, Any]:
    """Run both mandatory V3-DEC-15 Stage 0 synthetic injection tests."""
    vol_res = run_vol_spike_injection()
    buf_res = run_rebalance_buffer_injection()
    return {
        "all_passed": bool(vol_res["passed"] and buf_res["passed"]),
        "tests": {
            "vol_spike_next_open_derisking": vol_res,
            "rebalance_buffer_5pp_bracket": buf_res,
        },
    }
