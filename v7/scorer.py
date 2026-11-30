"""Binding Gate 2 scorer for Genesis v7 Sleeve 2 (SPEC_v7.0.md Section 3, V7-DEC-8)."""

from __future__ import annotations

from typing import Any

SCORER_EPS: float = 1e-12
C1_CENTRE_DD_LIMIT: float = 0.15
C2A_CENTRE_GAP_LIMIT_PP: float = 0.0
C2B_PLATEAU_DD_LIMIT: float = 0.18
C2B_PLATEAU_GAP_LIMIT_PP: float = 1.0
C2B_PLATEAU_MIN_PASS: int = 7
C3_TURNOVER_LIMIT: float = 1.50
C3_OFFSET_MEDIAN_DD_LIMIT: float = 0.16
C3_OFFSET_CAGR_IQR_LIMIT_PP: float = 1.00
C4_STRESS_DD_LIMIT: float = 0.16
C4_STRESS_GAP_LIMIT_PP: float = 0.50
C5_MAX_CORR_TO_V3: float = 0.60
C6_OOS_DD_LIMIT: float = 0.18
C6_OOS_GAP_LIMIT_PP: float = 0.0


def score_v7_gate2(
    grid_results: list[dict[str, Any]],
    offset_summary: dict[str, Any],
    late_fill_result: dict[str, Any],
    doubled_cost_result: dict[str, Any],
    v3_combo_result: dict[str, Any],
    oos_broad_result: dict[str, Any],
    tripwires: dict[str, str],
) -> dict[str, Any]:
    """Evaluate all 6 binding criteria (C1-C6) + 4-series tie tripwire for Genesis v7."""
    if len(grid_results) != 9:
        raise ValueError(f"Expected 9 grid results, got {len(grid_results)}")
    centres = [r for r in grid_results if r.get("is_center")]
    if len(centres) != 1:
        raise ValueError(f"Expected exactly 1 centre variant, found {len(centres)}")
    centre = centres[0]

    c1_pass = bool(float(centre["max_dd"]) <= C1_CENTRE_DD_LIMIT + SCORER_EPS)
    c2a_pass = bool(
        centre.get("bracket_ok") is True
        and float(centre["cagr_gap_pp"]) <= C2A_CENTRE_GAP_LIMIT_PP + SCORER_EPS
    )

    plateau_passes = sum(
        1
        for r in grid_results
        if (r.get("bracket_ok") is True)
        and float(r["max_dd"]) <= C2B_PLATEAU_DD_LIMIT + SCORER_EPS
        and float(r["cagr_gap_pp"]) <= C2B_PLATEAU_GAP_LIMIT_PP + SCORER_EPS
    )
    c2b_pass = bool(plateau_passes >= C2B_PLATEAU_MIN_PASS)

    c3_to = float(centre["annualized_turnover"])
    c3_med_dd = float(offset_summary["max_dd_median"])
    c3_iqr = float(offset_summary["cagr_iqr_pp"])
    c3_pass = bool(
        c3_to <= C3_TURNOVER_LIMIT + SCORER_EPS
        and c3_med_dd <= C3_OFFSET_MEDIAN_DD_LIMIT + SCORER_EPS
        and c3_iqr <= C3_OFFSET_CAGR_IQR_LIMIT_PP + SCORER_EPS
    )

    c4a_br = late_fill_result.get("bracket_ok") is True
    c4a_pass = bool(
        c4a_br
        and float(late_fill_result["max_dd"]) <= C4_STRESS_DD_LIMIT + SCORER_EPS
        and float(late_fill_result["cagr_gap_pp"]) <= C4_STRESS_GAP_LIMIT_PP + SCORER_EPS
    )
    c4b_br = doubled_cost_result.get("bracket_ok") is True
    c4b_pass = bool(
        c4b_br
        and float(doubled_cost_result["max_dd"]) <= C4_STRESS_DD_LIMIT + SCORER_EPS
        and float(doubled_cost_result["cagr_gap_pp"]) <= C4_STRESS_GAP_LIMIT_PP + SCORER_EPS
    )

    corr_v3 = float(v3_combo_result["daily_return_corr_to_v3"])
    v3_sr = float(v3_combo_result["v3_overlap_excess_sr"])
    combo_sr = float(v3_combo_result["combo_excess_sr"])
    v3_dd = float(v3_combo_result["v3_overlap_max_dd"])
    combo_dd = float(v3_combo_result["combo_max_dd"])
    c5_pass = bool(
        (corr_v3 < C5_MAX_CORR_TO_V3 - SCORER_EPS)
        and (combo_sr > v3_sr + SCORER_EPS)
        and (combo_dd < v3_dd - SCORER_EPS)
    )

    oos_dd = float(oos_broad_result["max_dd"])
    oos_gap = float(oos_broad_result["cagr_gap_pp"])
    oos_sr = float(oos_broad_result["excess_sr"])
    oos_br = oos_broad_result.get("bracket_ok") is True
    c6_pass = bool(
        oos_br
        and (oos_dd <= C6_OOS_DD_LIMIT + SCORER_EPS)
        and (oos_gap <= C6_OOS_GAP_LIMIT_PP + SCORER_EPS)
        and (oos_sr > 0.0)
    )

    tw_keys = ("primary_own", "primary_static", "oos_own", "oos_static")
    tw_pass = all(tripwires.get(k) == "CLEAR" for k in tw_keys)

    gates = {
        "C1_max_dd": {"passed": c1_pass, "value": float(centre["max_dd"]), "limit": C1_CENTRE_DD_LIMIT},
        "C2a_centre_gap": {
            "passed": c2a_pass,
            "value_pp": float(centre["cagr_gap_pp"]),
            "limit_pp": C2A_CENTRE_GAP_LIMIT_PP,
            "bracket_ok": centre.get("bracket_ok") is True,
        },
        "C2b_plateau": {"passed": c2b_pass, "n_passed": plateau_passes, "min_required": C2B_PLATEAU_MIN_PASS},
        "C3_turnover_and_timing": {
            "passed": c3_pass,
            "annualized_turnover": c3_to,
            "turnover_limit": C3_TURNOVER_LIMIT,
            "offset_median_max_dd": c3_med_dd,
            "offset_median_dd_limit": C3_OFFSET_MEDIAN_DD_LIMIT,
            "offset_cagr_iqr_pp": c3_iqr,
            "offset_iqr_limit_pp": C3_OFFSET_CAGR_IQR_LIMIT_PP,
        },
        "C4a_late_fill": {
            "passed": c4a_pass,
            "bracket_ok": c4a_br,
            "max_dd": float(late_fill_result["max_dd"]),
            "cagr_gap_pp": float(late_fill_result["cagr_gap_pp"]),
            "dd_limit": C4_STRESS_DD_LIMIT,
            "gap_limit_pp": C4_STRESS_GAP_LIMIT_PP,
        },
        "C4b_doubled_cost": {
            "passed": c4b_pass,
            "bracket_ok": c4b_br,
            "max_dd": float(doubled_cost_result["max_dd"]),
            "cagr_gap_pp": float(doubled_cost_result["cagr_gap_pp"]),
            "dd_limit": C4_STRESS_DD_LIMIT,
            "gap_limit_pp": C4_STRESS_GAP_LIMIT_PP,
        },
        "C5_sleeve_complementarity": {
            "passed": c5_pass,
            "daily_return_corr_to_v3": corr_v3,
            "max_corr_limit": C5_MAX_CORR_TO_V3,
            "v3_overlap_excess_sr": v3_sr,
            "combo_excess_sr": combo_sr,
            "v3_overlap_max_dd": v3_dd,
            "combo_max_dd": combo_dd,
        },
        "C6_oos_broad": {
            "passed": c6_pass,
            "max_dd": oos_dd,
            "dd_limit": C6_OOS_DD_LIMIT,
            "cagr_gap_pp": oos_gap,
            "gap_limit_pp": C6_OOS_GAP_LIMIT_PP,
            "excess_sr": oos_sr,
            "bracket_ok": oos_br,
        },
        "tie_tripwire": {"passed": tw_pass, **{k: tripwires.get(k) for k in tw_keys}},
    }

    all_pass = all(g["passed"] for g in gates.values())
    verdict = "PASS — DEPLOY TO PAPER TRADING" if all_pass else "FAIL — REJECT"
    return {"global_verdict": verdict, "all_gates_passed": all_pass, "gates": gates}
