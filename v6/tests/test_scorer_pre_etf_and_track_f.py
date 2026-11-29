"""100%-synthetic TDD tests for Gate 2 scorer (C1-C6 + Tie), Pre-ETF OOS, Track F, and Trial Ledger."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v6.diagnostics import compute_track_f_cost_table
from v6.portfolio_engine import run_engine
from v6.portfolio_signal import compute_stage2_dual_weights
from v6.pre_etf_oos import compute_synthetic_10y_treasury_returns, run_pre_etf_backtest
from v6.run_grid import append_trial_ledger
from v6.scorer import score_v6_gate2
from v6.tests.conftest import make_business_dates, make_synthetic_ohlcv


def _make_grid_variant(
    target_vol: float,
    vol_short: int,
    vol_long: int,
    max_dd: float,
    cagr_gap_pp: float,
    turnover: float,
    events_per_yr: float,
    bracket_ok: bool = True,
) -> dict:
    return {
        "target_vol": target_vol,
        "vol_window_short": vol_short,
        "vol_window_long": vol_long,
        "is_center": (target_vol == 0.08 and vol_short == 15 and vol_long == 45),
        "max_dd": max_dd,
        "cagr": 0.075,
        "bench_cagr": 0.075 + cagr_gap_pp / 100.0,
        "cagr_gap_pp": cagr_gap_pp,
        "annualized_turnover": turnover,
        "rebalances_per_yr": events_per_yr,
        "bracket_ok": bracket_ok,
    }


def _passing_inputs() -> tuple[list[dict], dict, dict, dict, dict, dict]:
    grid = [
        _make_grid_variant(tv, ws, wl, 0.14, -0.5, 1.40, 7.5)
        for tv in (0.07, 0.08, 0.09)
        for (ws, wl) in ((10, 30), (15, 45), (20, 60))
    ]
    lf = {"max_dd": 0.145, "cagr_gap_pp": -0.30, "bracket_ok": True}
    dc = {"max_dd": 0.142, "cagr_gap_pp": -0.40, "bracket_ok": True}
    pre_etf = {"v6_max_dd": 0.22, "static_max_dd": 0.32, "v6_excess_sr": 0.38}
    oos_intl = {"max_dd": 0.16, "cagr_gap_pp": -0.25, "excess_sr": 0.45, "bracket_ok": True}
    tripwires = {
        "main_own": "CLEAR",
        "main_static": "CLEAR",
        "oos_own": "CLEAR",
        "oos_static": "CLEAR",
    }
    return grid, lf, dc, pre_etf, oos_intl, tripwires


def test_scorer_v6_passes_when_all_six_gates_clear() -> None:
    g, lf, dc, pre, oos, tw = _passing_inputs()
    res = score_v6_gate2(g, lf, dc, pre, oos, tw)
    assert res["global_verdict"] == "PASS — DEPLOY TO PAPER TRADING"
    assert res["all_gates_passed"] is True


def test_scorer_v6_fails_on_any_single_gate_breach() -> None:
    # C1 > 15%
    g, lf, dc, pre, oos, tw = _passing_inputs()
    g[4]["max_dd"] = 0.1501
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C2a > 0 pp
    g, lf, dc, pre, oos, tw = _passing_inputs()
    g[4]["cagr_gap_pp"] = 0.01
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C2b plateau 6/9
    g, lf, dc, pre, oos, tw = _passing_inputs()
    for i in (0, 1, 2):
        g[i]["max_dd"] = 0.19
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C3 events > 15/yr fails even if turnover <= 200%
    g, lf, dc, pre, oos, tw = _passing_inputs()
    g[4]["rebalances_per_yr"] = 15.1
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C3 turnover > 200%/yr fails even if events <= 15/yr
    g, lf, dc, pre, oos, tw = _passing_inputs()
    g[4]["annualized_turnover"] = 2.01
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C4a / C4b
    g, lf, dc, pre, oos, tw = _passing_inputs()
    lf["max_dd"] = 0.161
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    g, lf, dc, pre, oos, tw = _passing_inputs()
    dc["cagr_gap_pp"] = 0.51
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C5
    g, lf, dc, pre, oos, tw = _passing_inputs()
    pre["v6_excess_sr"] = 0.0
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # C6 OOS_INTL: DD > 18%, gap > 0, excess_sr <= 0, or bracket_ok False
    for mut in ({"max_dd": 0.181}, {"cagr_gap_pp": 0.02}, {"excess_sr": 0.0}, {"bracket_ok": False}):
        g, lf, dc, pre, oos, tw = _passing_inputs()
        oos.update(mut)
        assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"

    # Tie Tripwire on OOS_INTL
    g, lf, dc, pre, oos, tw = _passing_inputs()
    tw["oos_own"] = "FAIL_TIE_TRIPWIRE"
    assert score_v6_gate2(g, lf, dc, pre, oos, tw)["global_verdict"] == "FAIL — REJECT"


def test_pre_etf_oos_matches_close_to_close_engine_and_compounds_holidays() -> None:
    n = 120
    dates = make_business_dates("1970-01-02", n)
    rng = np.random.default_rng(77)
    eq_r = pd.Series(rng.normal(0.0003, 0.01, size=n), index=dates)
    dgs10 = pd.Series(7.0 + np.cumsum(rng.normal(0.0, 0.04, size=n)), index=dates).clip(2.0, 15.0)
    bd_r = compute_synthetic_10y_treasury_returns(dgs10)
    common = dates[1:]
    eq_c = eq_r.loc[common]
    dtb3 = pd.Series(np.full(len(dates), 5.0), index=dates)

    pre_res = run_pre_etf_backtest(
        eq_ret=eq_c,
        bond_ret=bd_r,
        dtb3_pct=dtb3,
        active_start_date=common[55],
        active_end_date=common[-1],
        target_vol=0.08,
        vol_window_short=15,
        vol_window_long=45,
        cost_rate=0.0003,
        rebalance_buffer=0.05,
    )

    def _to_c2c(ret_s: pd.Series) -> pd.DataFrame:
        closes = [100.0]
        opens = [100.0]
        for r in ret_s.iloc[1:]:
            opens.append(closes[-1])
            closes.append(closes[-1] * (1.0 + float(r)))
        return make_synthetic_ohlcv(list(ret_s.index), closes, opens=opens)

    ts = pd.to_datetime(common)
    c_rets = [0.0] + [(5.0 / 100.0) * ((ts[i] - ts[i - 1]).days / 365.0) for i in range(1, len(common))]
    eq_df, bd_df, ca_df = _to_c2c(eq_c), _to_c2c(bd_r), _to_c2c(pd.Series(c_rets, index=common))

    sig = compute_stage2_dual_weights({"EQ": eq_df, "BD10Y": bd_df}, {"EQ": 0.625, "BD10Y": 0.375}, 0.08, 15, 45, cash_ticker="TBILL3M")
    eng = run_engine({"EQ": eq_df, "BD10Y": bd_df}, ca_df, sig["target_weights"], common[55], "daily_center_buffer", 0.05, 0, 0.0003, 1.0, 1, "TBILL3M")
    assert pre_res["v6_cagr"] == pytest.approx(eng["cagr"], abs=1e-12)
    assert pre_res["v6_max_dd"] == pytest.approx(eng["max_dd"], abs=1e-12)

    # Bond-holiday compounding + no bfill
    hol = dates[80]
    eq_z, eq_j = eq_r.copy(), eq_r.copy()
    eq_z.loc[hol], eq_j.loc[hol] = 0.0, 0.10
    bd_hol = compute_synthetic_10y_treasury_returns(dgs10.drop(index=[hol]))
    r0 = run_pre_etf_backtest(eq_z.loc[common], bd_hol, dtb3, active_start_date=common[55], active_end_date=common[-1])
    r1 = run_pre_etf_backtest(eq_j.loc[common], bd_hol, dtb3, active_start_date=common[55], active_end_date=common[-1])
    assert r1["v6_cagr"] > r0["v6_cagr"] + 0.01
    with pytest.raises(ValueError, match="DTB3"):
        run_pre_etf_backtest(eq_z.loc[common], bd_hol, dtb3.iloc[5:], active_start_date=common[55], active_end_date=common[-1])


def test_track_f_equity_normalization_and_ledger_append(tmp_path: Path) -> None:
    dates = make_business_dates("2020-01-02", 253)
    rows = [
        {
            "open_pre_equity": 3.0,
            "close_equity": 3.0,
            "traded": i in (0, 40, 80, 120, 160, 200),
            "traded_notional": 0.90 if i in (0, 40, 80, 120, 160, 200) else 0.0,
            "open_post_w_SPY": 0.40,
            "open_post_w_IEF": 0.24,
            "open_post_w_GLD": 0.16,
            "open_post_w_BIL": 0.20,
        }
        for i in range(len(dates))
    ]
    led = pd.DataFrame(rows, index=pd.Index(dates, name="date"))
    t3 = compute_track_f_cost_table(led, ("SPY", "IEF", "GLD"), "BIL", (200, 10000, 25000))
    t1 = compute_track_f_cost_table(
        led.assign(open_pre_equity=1.0, close_equity=1.0, traded_notional=led["traded_notional"] / 3.0),
        ("SPY", "IEF", "GLD"),
        "BIL",
        (200, 10000, 25000),
    )
    assert t3 == t1

    ledger_path = tmp_path / "TRIAL_LEDGER.json"
    ledger_path.write_text(json.dumps({"schema_version": "1.0", "entries": [{"generation": "v5", "trial_count_added_to_M": 122}]}))
    m_tot = append_trial_ledger(ledger_path, "msha", "jsha", "rsha", "PASS — DEPLOY TO PAPER TRADING", "2007-09-04..2026-11-27")
    assert m_tot == 132
