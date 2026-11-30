"""Strict fail-closed Gate 2 binding scorecard for Genesis v8 (SPEC_v8.0.md V8-DEC-6)."""

from __future__ import annotations

import math
from typing import Any

from v8.ewmac_signal import CENTRE_SIGMA, CENTRE_SPEED
from v8.validation import SCORER_EPS


def _is_finite_num(v: Any) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))


def evaluate_v8_scorecard(
    primary_grid: list[dict[str, Any]],
    offset_sweep: dict[str, Any],
    c4a_late_fill: dict[str, Any],
    c4b_doubled_cost: dict[str, Any],
    c5_v3_combo: dict[str, Any],
    c6_oos_v8: dict[str, Any],
    tripwire_statuses: dict[str, str],
) -> dict[str, Any]:
    centre_rows = [
        r for r in primary_grid
        if abs(float(r.get("sigma_target", -1.0)) - CENTRE_SIGMA) < 1e-9
        and r.get("speed_name") == CENTRE_SPEED
    ]
    if len(centre_rows) != 1:
        raise ValueError(f"Expected exactly 1 Centre row ({CENTRE_SIGMA}, {CENTRE_SPEED}), found {len(centre_rows)}")
    centre = centre_rows[0]

    # C1: PRIMARY Centre Max DD <= 15.0%
    c1_dd = centre.get("max_dd")
    c1_pass = _is_finite_num(c1_dd) and (float(c1_dd) <= 0.15 + SCORER_EPS)

    # C2a: Centre bracket_ok is True & cagr_gap_pp <= 0.00 pp
    c2a_brk = centre.get("bracket_ok") is True
    c2a_gap = centre.get("cagr_gap_pp")
    c2a_pass = c2a_brk and _is_finite_num(c2a_gap) and (float(c2a_gap) <= 0.0 + SCORER_EPS)

    # C2b: >= 7/9 plateau cells with bracket_ok is True, max_dd <= 18.0%, cagr_gap_pp <= 1.00 pp
    plateau_pass_count = 0
    for r in primary_grid:
        ok = (
            (r.get("bracket_ok") is True)
            and _is_finite_num(r.get("max_dd"))
            and (float(r["max_dd"]) <= 0.18 + SCORER_EPS)
            and _is_finite_num(r.get("cagr_gap_pp"))
            and (float(r["cagr_gap_pp"]) <= 1.00 + SCORER_EPS)
        )
        if ok:
            plateau_pass_count += 1
    c2b_pass = (len(primary_grid) == 9) and (plateau_pass_count >= 7)

    # C3: Two-way turnover <= 150.0%/yr, ongoing legs <= 45.0/yr, 21-offset median DD <= 16.0%, CAGR IQR <= 1.00 pp
    c3_to = centre.get("annualized_turnover")
    c3_legs = centre.get("traded_legs_per_yr")
    c3_med_dd = offset_sweep.get("median_max_dd")
    c3_iqr = offset_sweep.get("cagr_iqr_pp")
    c3_pass = (
        _is_finite_num(c3_to) and (float(c3_to) <= 1.50 + SCORER_EPS)
        and _is_finite_num(c3_legs) and (float(c3_legs) <= 45.0 + SCORER_EPS)
        and _is_finite_num(c3_med_dd) and (float(c3_med_dd) <= 0.16 + SCORER_EPS)
        and _is_finite_num(c3_iqr) and (float(c3_iqr) <= 1.00 + SCORER_EPS)
    )

    # C4a & C4b: Stress tests at fixed alpha_star (bracket_ok is True, max_dd <= 16.0%, gap <= +0.50 pp)
    c4a_pass = (
        (c4a_late_fill.get("bracket_ok") is True)
        and _is_finite_num(c4a_late_fill.get("max_dd")) and (float(c4a_late_fill["max_dd"]) <= 0.16 + SCORER_EPS)
        and _is_finite_num(c4a_late_fill.get("cagr_gap_pp")) and (float(c4a_late_fill["cagr_gap_pp"]) <= 0.50 + SCORER_EPS)
    )
    c4b_pass = (
        (c4b_doubled_cost.get("bracket_ok") is True)
        and _is_finite_num(c4b_doubled_cost.get("max_dd")) and (float(c4b_doubled_cost["max_dd"]) <= 0.16 + SCORER_EPS)
        and _is_finite_num(c4b_doubled_cost.get("cagr_gap_pp")) and (float(c4b_doubled_cost["cagr_gap_pp"]) <= 0.50 + SCORER_EPS)
    )

    # C5: Sleeve complementarity vs frozen v3 (corr < 0.60, combo_sr > v3_sr, combo_dd < v3_dd)
    c5_corr = c5_v3_combo.get("daily_corr")
    c5_v3_sr, c5_cb_sr = c5_v3_combo.get("v3_excess_sr"), c5_v3_combo.get("combo_excess_sr")
    c5_v3_dd, c5_cb_dd = c5_v3_combo.get("v3_max_dd"), c5_v3_combo.get("combo_max_dd")
    c5_pass = (
        _is_finite_num(c5_corr) and (float(c5_corr) < 0.60 - SCORER_EPS)
        and _is_finite_num(c5_v3_sr) and _is_finite_num(c5_cb_sr) and (float(c5_cb_sr) > float(c5_v3_sr) + SCORER_EPS)
        and _is_finite_num(c5_v3_dd) and _is_finite_num(c5_cb_dd) and (float(c5_cb_dd) < float(c5_v3_dd) - SCORER_EPS)
    )

    # C6: Sealed 12/12 untouched OOS_V8_GLOBAL (Centre only)
    c6_pass = (
        (c6_oos_v8.get("bracket_ok") is True)
        and _is_finite_num(c6_oos_v8.get("max_dd")) and (float(c6_oos_v8["max_dd"]) <= 0.18 + SCORER_EPS)
        and _is_finite_num(c6_oos_v8.get("cagr_gap_pp")) and (float(c6_oos_v8["cagr_gap_pp"]) <= 0.0 + SCORER_EPS)
        and _is_finite_num(c6_oos_v8.get("excess_sr")) and (float(c6_oos_v8["excess_sr"]) > 0.0 + SCORER_EPS)
    )

    # Tie Tripwire: all 4 required series must be CLEAR
    req_tw = ("primary_own", "primary_static", "oos_own", "oos_static")
    tw_pass = all(tripwire_statuses.get(k) == "CLEAR" for k in req_tw)

    gates = {
        "C1_max_dd": {"passed": c1_pass, "max_dd": c1_dd},
        "C2a_centre_gap": {"passed": c2a_pass, "bracket_ok": c2a_brk, "cagr_gap_pp": c2a_gap},
        "C2b_plateau": {"passed": c2b_pass, "passing_cells": plateau_pass_count, "total_cells": len(primary_grid)},
        "C3_turnover_and_timing": {
            "passed": c3_pass,
            "annualized_turnover": c3_to,
            "traded_legs_per_yr": c3_legs,
            "median_max_dd": c3_med_dd,
            "cagr_iqr_pp": c3_iqr,
        },
        "C4a_late_fill": {
            "passed": c4a_pass,
            "bracket_ok": c4a_late_fill.get("bracket_ok") is True,
            "max_dd": c4a_late_fill.get("max_dd"),
            "cagr_gap_pp": c4a_late_fill.get("cagr_gap_pp"),
        },
        "C4b_doubled_cost": {
            "passed": c4b_pass,
            "bracket_ok": c4b_doubled_cost.get("bracket_ok") is True,
            "max_dd": c4b_doubled_cost.get("max_dd"),
            "cagr_gap_pp": c4b_doubled_cost.get("cagr_gap_pp"),
        },
        "C5_sleeve_complementarity": {
            "passed": c5_pass,
            "daily_corr": c5_corr,
            "v3_excess_sr": c5_v3_sr,
            "combo_excess_sr": c5_cb_sr,
            "v3_max_dd": c5_v3_dd,
            "combo_max_dd": c5_cb_dd,
        },
        "C6_oos_v8_global": {
            "passed": c6_pass,
            "bracket_ok": c6_oos_v8.get("bracket_ok") is True,
            "max_dd": c6_oos_v8.get("max_dd"),
            "cagr_gap_pp": c6_oos_v8.get("cagr_gap_pp"),
            "excess_sr": c6_oos_v8.get("excess_sr"),
        },
        "tie_tripwire": {"passed": tw_pass, "statuses": {k: tripwire_statuses.get(k) for k in req_tw}},
    }
    all_pass = all(g["passed"] is True for g in gates.values())
    return {
        "global_verdict": "PASS — PROMOTE TO STAGE 0" if all_pass else "FAIL — REJECT",
        "all_gates_passed": all_pass,
        "gates": gates,
    }
