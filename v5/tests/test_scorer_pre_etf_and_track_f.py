"""TDD tests for Gate 2 scorer (C1-C5 + Tie), pre-ETF 1962-2007 runner, Track F fees, and Trial Ledger."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v5.diagnostics import compute_track_f_cost_table
from v5.portfolio_engine import run_engine
from v5.portfolio_signal import compute_stage2_weights
from v5.pre_etf_oos import (
    compute_synthetic_10y_treasury_returns,
    run_pre_etf_backtest,
)
from v5.run_grid import append_trial_ledger
from v5.scorer import score_v5_gate2
from v5.tests.conftest import make_business_dates, make_synthetic_ohlcv


def _make_grid_variant(
    target_vol: float,
    vol_window: int,
    max_dd: float,
    cagr_gap_pp: float,
    turnover: float,
    bracket_ok: bool = True,
) -> dict:
    return {
        "target_vol": target_vol,
        "vol_window": vol_window,
        "is_center": (target_vol == 0.08 and vol_window == 40),
        "max_dd": max_dd,
        "cagr": 0.08,
        "bench_cagr": 0.08 + cagr_gap_pp / 100.0,
        "cagr_gap_pp": cagr_gap_pp,
        "annualized_turnover": turnover,
        "bracket_ok": bracket_ok,
    }


def _passing_inputs() -> tuple[list[dict], dict, dict, dict, dict]:
    grid = [
        _make_grid_variant(tv, w, 0.14, -0.5, 0.80)
        for tv in (0.07, 0.08, 0.09)
        for w in (20, 40, 60)
    ]
    lf = {"max_dd": 0.145, "cagr_gap_pp": -0.30, "bracket_ok": True}
    dc = {"max_dd": 0.142, "cagr_gap_pp": -0.40, "bracket_ok": True}
    pre_etf = {"v5_max_dd": 0.19, "static_max_dd": 0.31, "v5_excess_sr": 0.35}
    tripwires = {"strategy_own": "CLEAR", "static_basket": "CLEAR"}
    return grid, lf, dc, pre_etf, tripwires


def test_scorer_passes_when_all_five_gates_clear() -> None:
    grid, lf, dc, pre_etf, tripwires = _passing_inputs()
    verdict = score_v5_gate2(grid, lf, dc, pre_etf, tripwires)
    assert verdict["global_verdict"] == "PASS — DEPLOY TO PAPER TRADING"
    assert all(
        verdict["gates"][k]["passed"]
        for k in ("C1_max_dd", "C2a_centre_gap", "C2b_plateau", "C3_turnover", "C4a_late_fill", "C4b_doubled_cost", "C5_pre_etf_oos", "tie_tripwire")
    )


def test_scorer_fails_if_any_single_gate_fails() -> None:
    # C1 > 15% fails
    g, lf, dc, pre, tw = _passing_inputs()
    g[4]["max_dd"] = 0.1501
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"

    # C2a > 0.00 pp fails
    g, lf, dc, pre, tw = _passing_inputs()
    g[4]["cagr_gap_pp"] = 0.01
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"

    # C2b plateau 6/9 < 7 fails
    g, lf, dc, pre, tw = _passing_inputs()
    for i in (0, 1, 2):
        g[i]["max_dd"] = 0.19
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"

    # C3 turnover > 1.50 fails
    g, lf, dc, pre, tw = _passing_inputs()
    g[4]["annualized_turnover"] = 1.51
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"

    # C4a late fill > 16% fails
    g, lf, dc, pre, tw = _passing_inputs()
    lf["max_dd"] = 0.161
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"

    # C5 pre-ETF OOS negative Excess SR or higher DD fails
    g, lf, dc, pre, tw = _passing_inputs()
    pre["v5_excess_sr"] = -0.05
    assert score_v5_gate2(g, lf, dc, pre, tw)["global_verdict"] == "FAIL — REJECT"


def test_pre_etf_oos_matches_close_to_close_engine_exactly() -> None:
    """Prove pre_etf_oos close-to-close engine equals run_engine when open == prev_close."""
    n = 120
    dates = make_business_dates("1970-01-02", n)
    rng = np.random.default_rng(77)
    eq_r = pd.Series(rng.normal(0.0003, 0.01, size=n), index=dates)
    dgs10 = pd.Series(7.0 + np.cumsum(rng.normal(0.0, 0.04, size=n)), index=dates).clip(2.0, 15.0)
    bd_r = compute_synthetic_10y_treasury_returns(dgs10)
    common = dates[1:]
    eq_r = eq_r.loc[common]
    dtb3 = pd.Series(np.full(len(dates), 5.0), index=dates)

    pre_res = run_pre_etf_backtest(
        eq_ret=eq_r,
        bond_ret=bd_r,
        dtb3_pct=dtb3,
        active_start_date=common[50],
        active_end_date=common[-1],
        target_vol=0.08,
        vol_window=40,
        cost_rate=0.0003,
        rebalance_buffer=0.05,
    )
    assert pre_res["trading_days"] == len(common) - 50

    # Independently construct pseudo-OHLCV frames where open_t == close_{t-1} (exact close-to-close)
    def _rets_to_close_to_close_df(ret_series: pd.Series) -> pd.DataFrame:
        # Include 1 extra prior date common[0]? Actually start building prices from idx=0 of common
        # Wait: close[i] = close[i-1]*(1+r[i]), open[i] = close[i-1] -> open_curr/close_prev == 1.0!
        closes = [100.0]
        opens = [100.0]
        for r in ret_series.iloc[1:]:
            opens.append(closes[-1])
            closes.append(closes[-1] * (1.0 + float(r)))
        return make_synthetic_ohlcv(list(ret_series.index), closes, opens=opens)

    eq_df = _rets_to_close_to_close_df(eq_r)
    bd_df = _rets_to_close_to_close_df(bd_r)
    # Build cash returns identically to pre_etf_oos: dt_days/365 * dtb3[t-1]/100
    c_rets = []
    idx_dates = list(eq_r.index)
    ts_dates = pd.to_datetime(idx_dates)
    for i in range(len(idx_dates)):
        if i == 0:
            c_rets.append(0.0)
        else:
            dt_days = (ts_dates[i] - ts_dates[i - 1]).days
            c_rets.append((5.0 / 100.0) * (dt_days / 365.0))
    cash_df = _rets_to_close_to_close_df(pd.Series(c_rets, index=idx_dates))

    sig = compute_stage2_weights(
        risky_frames={"EQ": eq_df, "BD10Y": bd_df},
        base_weights={"EQ": 0.625, "BD10Y": 0.375},
        target_vol=0.08,
        vol_window=40,
        cash_ticker="TBILL3M",
    )
    eng = run_engine(
        risky_frames={"EQ": eq_df, "BD10Y": bd_df},
        cash_df=cash_df,
        target_weights=sig["target_weights"],
        start_date=common[50],
        rebalance_mode="daily_ntz_edge",
        rebalance_buffer=0.05,
        cost_rate=0.0003,
        fill_delay=1,
        cash_ticker="TBILL3M",
    )
    assert pre_res["v5_cagr"] == pytest.approx(
        (float(eng["ledger"]["close_equity"].iloc[-1]) ** (252.0 / len(eng["ledger"]))) - 1.0,
        abs=1e-12,
    )
    assert pre_res["v5_max_dd"] == pytest.approx(float(eng["max_dd"]), abs=1e-12)


def test_pre_etf_holiday_gap_compounding_and_no_bfill_dtb3() -> None:
    """Equity returns on bond-holiday sessions must compound, and missing initial DTB3 must fail closed."""
    dates = make_business_dates("1970-01-02", 120)
    rng = np.random.default_rng(19)
    eq_r = pd.Series(rng.normal(0.0002, 0.008, size=len(dates)), index=dates)
    dgs10 = pd.Series(6.5 + np.cumsum(rng.normal(0.0, 0.03, size=len(dates))), index=dates).clip(2.0, 15.0)
    # Remove one bond yield observation mid-sample to simulate Columbus Day (stock open, bond closed)
    holiday_d = dates[80]
    eq_r_zero = eq_r.copy()
    eq_r_zero.loc[holiday_d] = 0.0
    eq_r_jump = eq_r.copy()
    eq_r_jump.loc[holiday_d] = 0.10
    dgs10_holiday = dgs10.drop(index=[holiday_d])
    bd_holiday = compute_synthetic_10y_treasury_returns(dgs10_holiday)
    dtb3 = pd.Series(np.full(len(dates), 4.0), index=dates)

    res_zero = run_pre_etf_backtest(eq_r_zero.loc[dates[1:]], bd_holiday, dtb3, active_start_date=dates[55], active_end_date=dates[-1])
    res_jump = run_pre_etf_backtest(eq_r_jump.loc[dates[1:]], bd_holiday, dtb3, active_start_date=dates[55], active_end_date=dates[-1])
    assert res_jump["v5_cagr"] > res_zero["v5_cagr"] + 0.01

    # Missing initial DTB3 must NOT silently bfill from future yields
    dtb3_late = dtb3.iloc[5:]
    with pytest.raises(ValueError, match="DTB3"):
        run_pre_etf_backtest(eq_r_zero.loc[dates[1:]], bd_holiday, dtb3_late, active_start_date=dates[55], active_end_date=dates[-1])


def test_track_f_cost_table_scales_inverse_to_account_size() -> None:
    dates = make_business_dates("2020-01-02", 253)
    # Synthetic ledger where open_pre_equity=3.0 and traded_notional=0.60 (still exact 0.20 weight turnover)
    rows = []
    for i, d in enumerate(dates):
        traded = i in (0, 25, 50, 75, 100, 125, 150, 175, 200, 225)
        rows.append(
            {
                "open_pre_equity": 3.0,
                "close_equity": 3.0,
                "traded": traded,
                "traded_notional": 0.60 if traded else 0.0,
                "open_post_w_SPY": 0.40,
                "open_post_w_IEF": 0.24,
                "open_post_w_GLD": 0.16,
                "open_post_w_BIL": 0.20,
            }
        )
    ledger = pd.DataFrame(rows, index=pd.Index(dates, name="date"))
    table_unit = compute_track_f_cost_table(
        ledger=ledger.assign(open_pre_equity=1.0, close_equity=1.0, traded_notional=ledger["traded_notional"] / 3.0),
        risky_tickers=("SPY", "IEF", "GLD"),
        cash_ticker="BIL",
        account_sizes=(200, 10000, 25000),
    )
    table = compute_track_f_cost_table(
        ledger=ledger,
        risky_tickers=("SPY", "IEF", "GLD"),
        cash_ticker="BIL",
        account_sizes=(200, 10000, 25000),
    )
    assert table == table_unit  # exact equity normalization invariant!

    row_200 = next(r for r in table if r["nav_usd"] == 200)
    row_25k = next(r for r in table if r["nav_usd"] == 25000)
    assert row_200["ibkr_lse_ucits_comm_pct"] > row_25k["ibkr_lse_ucits_comm_pct"]
    assert row_200["alpaca_us_total_drag_qii0_pct"] < row_200["ibkr_lse_ucits_total_drag_pct"]

    table_zero_cash = compute_track_f_cost_table(
        ledger=ledger,
        risky_tickers=("SPY", "IEF", "GLD"),
        cash_ticker="BIL",
        account_sizes=(200,),
        y_cash=0.0,
    )
    assert table_zero_cash[0]["alpaca_us_total_drag_no_qii_pct"] < row_200["alpaca_us_total_drag_no_qii_pct"]


def test_append_trial_ledger_preserves_prior_entries_and_adds_9(tmp_path: Path) -> None:
    ledger_path = tmp_path / "TRIAL_LEDGER.json"
    seed = {
        "schema_version": "1.0",
        "policy": "Append-only",
        "entries": [
            {"generation": "v3", "trial_count_added_to_M": 27},
            {"generation": "v4", "trial_count_added_to_M": 18},
        ],
    }
    ledger_path.write_text(json.dumps(seed), encoding="utf-8")
    m_total = append_trial_ledger(
        ledger_path=ledger_path,
        manifest_sha256="abc123",
        metrics_sha256="def456",
        report_sha256="ghi789",
        verdict="PASS — DEPLOY TO PAPER TRADING",
        sample_window="2007-09-04..2026-11-27",
    )
    assert m_total == 54  # 27 + 18 + 9
    updated = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert len(updated["entries"]) == 3
    assert updated["entries"][-1]["generation"] == "v5"
    assert updated["entries"][-1]["trial_count_added_to_M"] == 9
