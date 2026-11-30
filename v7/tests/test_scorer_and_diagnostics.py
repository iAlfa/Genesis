"""100%-synthetic TDD tests for Genesis v7 Gate 2 scorer (C1-C6) and Track F per-leg diagnostics."""

from __future__ import annotations

import pandas as pd
import pytest

from v7.diagnostics import compute_track_f_multi_asset_table, compute_v3_v7_combo
from v7.scorer import score_v7_gate2
from v7.tests.conftest import make_business_dates


def _passing_inputs() -> tuple[list[dict], dict, dict, dict, dict, dict, dict]:
    grid = [
        {
            "variant_id": f"v{i}",
            "is_center": i == 4,
            "max_dd": 0.125,
            "cagr_gap_pp": -0.60,
            "bracket_ok": True,
            "annualized_turnover": 1.05,
        }
        for i in range(9)
    ]
    offsets = {"max_dd_median": 0.130, "cagr_iqr_pp": 0.45}
    stress = {"bracket_ok": True, "max_dd": 0.135, "cagr_gap_pp": -0.20}
    c5_combo = {
        "daily_return_corr_to_v3": 0.38,
        "v3_overlap_excess_sr": 0.58,
        "combo_excess_sr": 0.78,
        "v3_overlap_max_dd": 0.144,
        "combo_max_dd": 0.112,
    }
    oos = {"bracket_ok": True, "max_dd": 0.145, "cagr_gap_pp": -0.35, "excess_sr": 0.55}
    tw = {"primary_own": "CLEAR", "primary_static": "CLEAR", "oos_own": "CLEAR", "oos_static": "CLEAR"}
    return grid, offsets, stress, stress, c5_combo, oos, tw


def test_scorer_v7_passes_all_and_fails_on_every_single_breach() -> None:
    grid, offsets, s_t2, s_6, c5, oos, tw = _passing_inputs()
    ev = score_v7_gate2(grid, offsets, s_t2, s_6, c5, oos, tw)
    assert ev["all_gates_passed"] is True
    assert ev["global_verdict"] == "PASS — DEPLOY TO PAPER TRADING"

    # C1 breach (> 15%)
    g1 = [dict(r) for r in grid]
    g1[4]["max_dd"] = 0.151
    assert score_v7_gate2(g1, offsets, s_t2, s_6, c5, oos, tw)["gates"]["C1_max_dd"]["passed"] is False

    # C2a breach (gap > 0 or bracket_ok=False or non-bool string)
    g2a = [dict(r) for r in grid]
    g2a[4]["cagr_gap_pp"] = 0.05
    assert score_v7_gate2(g2a, offsets, s_t2, s_6, c5, oos, tw)["gates"]["C2a_centre_gap"]["passed"] is False
    g2a_br = [dict(r) for r in grid]
    g2a_br[4]["bracket_ok"] = "False"  # truthy string must fail closed!
    assert score_v7_gate2(g2a_br, offsets, s_t2, s_6, c5, oos, tw)["gates"]["C2a_centre_gap"]["passed"] is False

    # C2b plateau breach (only 6/9 pass)
    g2b = [dict(r) for r in grid]
    for k in (0, 1, 2):
        g2b[k]["max_dd"] = 0.19
    assert score_v7_gate2(g2b, offsets, s_t2, s_6, c5, oos, tw)["gates"]["C2b_plateau"]["passed"] is False

    # C3 21-offset IQR breach (> 1.00 pp) & median DD breach (> 16%)
    o_bad = {"max_dd_median": 0.130, "cagr_iqr_pp": 1.15}
    assert score_v7_gate2(grid, o_bad, s_t2, s_6, c5, oos, tw)["gates"]["C3_turnover_and_timing"]["passed"] is False
    o_dd = {"max_dd_median": 0.165, "cagr_iqr_pp": 0.45}
    assert score_v7_gate2(grid, o_dd, s_t2, s_6, c5, oos, tw)["gates"]["C3_turnover_and_timing"]["passed"] is False

    # C3 turnover breach (> 150%)
    g_to = [dict(r) for r in grid]
    g_to[4]["annualized_turnover"] = 1.55
    assert score_v7_gate2(g_to, offsets, s_t2, s_6, c5, oos, tw)["gates"]["C3_turnover_and_timing"]["passed"] is False

    # C4a & C4b stress breaches (DD > 16% and bracket_ok=False)
    assert score_v7_gate2(grid, offsets, {**s_t2, "max_dd": 0.165}, s_6, c5, oos, tw)["gates"]["C4a_late_fill"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, {**s_6, "bracket_ok": False}, c5, oos, tw)["gates"]["C4b_doubled_cost"]["passed"] is False

    # C5 breaches: corr >= 0.60, combo SR <= v3 SR, combo DD >= v3 DD
    assert score_v7_gate2(grid, offsets, s_t2, s_6, {**c5, "daily_return_corr_to_v3": 0.62}, oos, tw)["gates"]["C5_sleeve_complementarity"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, s_6, {**c5, "combo_excess_sr": 0.58}, oos, tw)["gates"]["C5_sleeve_complementarity"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, s_6, {**c5, "combo_max_dd": 0.145}, oos, tw)["gates"]["C5_sleeve_complementarity"]["passed"] is False

    # C6 OOS_BROAD breaches (gap > 0, DD > 18%, excess_sr <= 0, bracket_ok=False)
    assert score_v7_gate2(grid, offsets, s_t2, s_6, c5, {**oos, "cagr_gap_pp": 0.05}, tw)["gates"]["C6_oos_broad"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, s_6, c5, {**oos, "max_dd": 0.185}, tw)["gates"]["C6_oos_broad"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, s_6, c5, {**oos, "excess_sr": 0.0}, tw)["gates"]["C6_oos_broad"]["passed"] is False
    assert score_v7_gate2(grid, offsets, s_t2, s_6, c5, {**oos, "bracket_ok": False}, tw)["gates"]["C6_oos_broad"]["passed"] is False

    # Tripwire breach
    tw_bad = {**tw, "oos_own": "TRIPPED"}
    assert score_v7_gate2(grid, offsets, s_t2, s_6, c5, oos, tw_bad)["gates"]["tie_tripwire"]["passed"] is False


def test_combo_and_track_f_multi_asset_costs() -> None:
    dates = make_business_dates("2020-01-02", 60)
    idx = pd.Index(dates, name="date")
    # Negatively correlated synthetic sleeves -> 50/50 combo strictly improves Sharpe & DD
    r_v3 = pd.Series([0.012 if i % 2 == 0 else -0.008 for i in range(60)], index=idx)
    r_v7 = pd.Series([-0.006 if i % 2 == 0 else 0.011 for i in range(60)], index=idx)
    r_cash = pd.Series([0.0001] * 60, index=idx)
    combo = compute_v3_v7_combo(r_v3, r_v7, r_cash)
    assert combo["daily_return_corr_to_v3"] < 0.0
    assert combo["combo_excess_sr"] > combo["v3_overlap_excess_sr"]
    assert combo["combo_max_dd"] < combo["v3_overlap_max_dd"]

    # Synthetic ledger with known leg counts and traded notional
    led = pd.DataFrame(
        {
            "open_pre_equity": [1.0] * 252,
            "traded_notional": [0.10 if i % 21 == 0 else 0.0 for i in range(252)],
            "traded_legs": [4 if i % 21 == 0 else 0 for i in range(252)],
            "close_w_SHV": [0.30] * 252,
        },
        index=pd.Index(make_business_dates("2020-01-02", 252), name="date"),
    )
    tbl = compute_track_f_multi_asset_table(led, cash_ticker="SHV")
    assert len(tbl) == 5
    row_200 = next(r for r in tbl if r["nav_usd"] == 200)
    row_60k = next(r for r in tbl if r["nav_usd"] == 60000)
    assert row_200["traded_legs_per_yr"] == pytest.approx(44.0, abs=0.1)
    assert row_200["alpaca_us_total_drag_qii0_pct"] < row_200["ibkr_lse_ucits_total_drag_pct"]
    assert row_60k["ibkr_lse_ucits_total_drag_pct"] < row_200["ibkr_lse_ucits_total_drag_pct"]
