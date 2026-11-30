"""Synthetic tests for v8/scorer.py and v8/diagnostics.py (TDD RED phase)."""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from v8.diagnostics import (
    compute_combo_v3_v8,
    compute_track_f_cost_table,
)
from v8.scorer import evaluate_v8_scorecard
from v8.tests.conftest import make_business_dates


def _passing_inputs() -> dict:
    grid = []
    for sig in (0.06, 0.08, 0.10):
        for sp in ("medium", "slow", "very_slow"):
            grid.append(
                {
                    "variant_id": f"v{int(sig*100)}_{sp}",
                    "sigma_target": sig,
                    "speed_name": sp,
                    "cagr": 0.045,
                    "max_dd": 0.095,
                    "excess_sr": 0.70,
                    "annualized_turnover": 1.15,
                    "traded_legs_per_yr": 28.0,
                    "alpha_star": 0.48,
                    "bracket_ok": True,
                    "bench_cagr": 0.032,
                    "bench_max_dd": 0.095,
                    "cagr_gap_pp": -1.30,
                }
            )
    return {
        "primary_grid": grid,
        "offset_sweep": {"median_max_dd": 0.098, "cagr_iqr_pp": 0.42},
        "c4a_late_fill": {"max_dd": 0.099, "cagr_gap_pp": -1.20, "bracket_ok": True},
        "c4b_doubled_cost": {"max_dd": 0.096, "cagr_gap_pp": -1.15, "bracket_ok": True},
        "c5_v3_combo": {
            "daily_corr": 0.52,
            "v3_excess_sr": 0.66,
            "combo_excess_sr": 0.74,
            "v3_max_dd": 0.138,
            "combo_max_dd": 0.101,
        },
        "c6_oos_v8": {
            "bracket_ok": True,
            "max_dd": 0.085,
            "cagr_gap_pp": -0.60,
            "excess_sr": 0.40,
        },
        "tripwire_statuses": {
            "primary_own": "CLEAR",
            "primary_static": "CLEAR",
            "oos_own": "CLEAR",
            "oos_static": "CLEAR",
        },
    }


def test_scorer_v8_passes_all_and_fails_closed_on_every_single_breach() -> None:
    base = _passing_inputs()
    res = evaluate_v8_scorecard(**base)
    assert res["global_verdict"] == "PASS — PROMOTE TO STAGE 0"
    assert all(g["passed"] is True for g in res["gates"].values())

    # Test EVERY single binding gate and sub-condition (including new C3 legs/yr <= 45.0 cap!)
    def assert_fails(mut_fn, expected_gate: str) -> None:
        inp = copy.deepcopy(base)
        mut_fn(inp)
        out = evaluate_v8_scorecard(**inp)
        assert out["global_verdict"] == "FAIL — REJECT"
        assert out["gates"][expected_gate]["passed"] is False

    centre_idx = 4  # (0.08, slow)
    assert_fails(lambda d: d["primary_grid"][centre_idx].update({"max_dd": 0.1501}), "C1_max_dd")
    assert_fails(lambda d: d["primary_grid"][centre_idx].update({"cagr_gap_pp": 0.01}), "C2a_centre_gap")
    assert_fails(lambda d: d["primary_grid"][centre_idx].update({"bracket_ok": "False"}), "C2a_centre_gap")
    # Plateau < 7/9
    def break_3_cells(d):
        for idx in (0, 1, 2):
            d["primary_grid"][idx]["max_dd"] = 0.19
    assert_fails(break_3_cells, "C2b_plateau")
    # C3: turnover > 150%, legs/yr > 45.0, median DD > 16%, IQR > 1.00 pp
    assert_fails(lambda d: d["primary_grid"][centre_idx].update({"annualized_turnover": 1.501}), "C3_turnover_and_timing")
    assert_fails(lambda d: d["primary_grid"][centre_idx].update({"traded_legs_per_yr": 45.1}), "C3_turnover_and_timing")
    assert_fails(lambda d: d["offset_sweep"].update({"median_max_dd": 0.161}), "C3_turnover_and_timing")
    assert_fails(lambda d: d["offset_sweep"].update({"cagr_iqr_pp": 1.01}), "C3_turnover_and_timing")
    # C4a / C4b
    assert_fails(lambda d: d["c4a_late_fill"].update({"max_dd": 0.161}), "C4a_late_fill")
    assert_fails(lambda d: d["c4a_late_fill"].update({"cagr_gap_pp": 0.51}), "C4a_late_fill")
    assert_fails(lambda d: d["c4a_late_fill"].update({"bracket_ok": False}), "C4a_late_fill")
    assert_fails(lambda d: d["c4b_doubled_cost"].update({"max_dd": 0.161}), "C4b_doubled_cost")
    assert_fails(lambda d: d["c4b_doubled_cost"].update({"cagr_gap_pp": 0.51}), "C4b_doubled_cost")
    # C5
    assert_fails(lambda d: d["c5_v3_combo"].update({"daily_corr": 0.601}), "C5_sleeve_complementarity")
    assert_fails(lambda d: d["c5_v3_combo"].update({"combo_excess_sr": 0.65}), "C5_sleeve_complementarity")
    assert_fails(lambda d: d["c5_v3_combo"].update({"combo_max_dd": 0.139}), "C5_sleeve_complementarity")
    # C6
    assert_fails(lambda d: d["c6_oos_v8"].update({"bracket_ok": False}), "C6_oos_v8_global")
    assert_fails(lambda d: d["c6_oos_v8"].update({"max_dd": 0.181}), "C6_oos_v8_global")
    assert_fails(lambda d: d["c6_oos_v8"].update({"cagr_gap_pp": 0.01}), "C6_oos_v8_global")
    assert_fails(lambda d: d["c6_oos_v8"].update({"excess_sr": 0.0}), "C6_oos_v8_global")
    # Tripwire
    assert_fails(lambda d: d["tripwire_statuses"].update({"oos_own": "TRIPPED"}), "tie_tripwire")


def test_combo_and_track_f_cost_table() -> None:
    dates = make_business_dates("2020-01-02", 260)
    idx = pd.Index(dates, name="date")
    rng = np.random.default_rng(11)
    r3 = 0.0003 + rng.normal(0.0, 0.006, 260)
    r8 = 0.00025 + rng.normal(0.0, 0.004, 260)
    r3[0] = r8[0] = 0.0
    v3_eq = pd.Series(np.cumprod(1.0 + r3), index=idx)
    v8_eq = pd.Series(np.cumprod(1.0 + r8), index=idx)
    shv = pd.Series(100.0 * np.cumprod(1.0 + np.full(260, 0.00005)), index=idx)
    combo = compute_combo_v3_v8(v3_eq, v8_eq, shv)
    assert -1.0 <= combo["daily_corr"] <= 1.0
    assert combo["overlap_days"] == 260

    tf = compute_track_f_cost_table(ann_turnover=1.10, traded_legs_per_yr=28.0)
    assert len(tf) == 5
    row_10k = next(r for r in tf if r["nav_usd"] == 10000)
    # 28 legs * $1.90 / $10,000 = 0.532% comm -> much cheaper than v7's 1.37%!
    assert row_10k["ibkr_lse_ucits_comm_pct"] == pytest.approx(0.532, abs=0.01)
