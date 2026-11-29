"""Binding Gate 2 scorer for Genesis v6 (SPEC_v6.0.md Section 3, V6-DEC-8)."""

from __future__ import annotations

from typing import Any

SCORER_EPS: float = 1e-12
C1_CENTRE_DD_LIMIT: float = 0.15
C2A_CENTRE_GAP_LIMIT_PP: float = 0.0
C2B_PLATEAU_DD_LIMIT: float = 0.18
C2B_PLATEAU_GAP_LIMIT_PP: float = 1.0
C2B_PLATEAU_MIN_PASS: int = 7
C3_CENTRE_EVENTS_LIMIT: float = 15.0
C3_CENTRE_TURNOVER_LIMIT: float = 2.00
C4_STRESS_DD_LIMIT: float = 0.16
C4_STRESS_GAP_LIMIT_PP: float = 0.50
C6_OOS_INTL_DD_LIMIT: float = 0.18
C6_OOS_INTL_GAP_LIMIT_PP: float = 0.0


def score_v6_gate2(
    grid_results: list[dict[str, Any]],
    late_fill_result: dict[str, Any],
    doubled_cost_result: dict[str, Any],
    pre_etf_oos_result: dict[str, Any],
    oos_intl_result: dict[str, Any],
    tripwires: dict[str, str],
) -> dict[str, Any]:
    """Evaluate all 6 binding criteria (C1-C6) + tie tripwires for Genesis v6."""
    if len(grid_results) != 9:
        raise ValueError(f"Expected 9 grid results, got {len(grid_results)}")
    centres = [r for r in grid_results if r.get("is_center")]
    if len(centres) != 1:
        raise ValueError(f"Expected exactly 1 centre variant, found {len(centres)}")
    centre = centres[0]

    c1_pass = bool(float(centre["max_dd"]) <= C1_CENTRE_DD_LIMIT + SCORER_EPS)
    c2a_pass = bool(
        centre.get("bracket_ok", False)
        and float(centre["cagr_gap_pp"]) <= C2A_CENTRE_GAP_LIMIT_PP + SCORER_EPS
    )

    plateau_passes = sum(
        1
        for r in grid_results
        if bool(r.get("bracket_ok", False))
        and float(r["max_dd"]) <= C2B_PLATEAU_DD_LIMIT + SCORER_EPS
        and float(r["cagr_gap_pp"]) <= C2B_PLATEAU_GAP_LIMIT_PP + SCORER_EPS
    )
    c2b_pass = bool(plateau_passes >= C2B_PLATEAU_MIN_PASS)

    c3_events = float(centre["rebalances_per_yr"])
    c3_to = float(centre["annualized_turnover"])
    c3_pass = bool(
        c3_events <= C3_CENTRE_EVENTS_LIMIT + SCORER_EPS
        and c3_to <= C3_CENTRE_TURNOVER_LIMIT + SCORER_EPS
    )

    c4a_pass = bool(
        late_fill_result.get("bracket_ok", False)
        and float(late_fill_result["max_dd"]) <= C4_STRESS_DD_LIMIT + SCORER_EPS
        and float(late_fill_result["cagr_gap_pp"]) <= C4_STRESS_GAP_LIMIT_PP + SCORER_EPS
    )
    c4b_pass = bool(
        doubled_cost_result.get("bracket_ok", False)
        and float(doubled_cost_result["max_dd"]) <= C4_STRESS_DD_LIMIT + SCORER_EPS
        and float(doubled_cost_result["cagr_gap_pp"]) <= C4_STRESS_GAP_LIMIT_PP + SCORER_EPS
    )

    v6_pre_dd = float(pre_etf_oos_result["v6_max_dd"])
    st_pre_dd = float(pre_etf_oos_result["static_max_dd"])
    v6_pre_sr = float(pre_etf_oos_result["v6_excess_sr"])
    c5_pass = bool((v6_pre_dd < st_pre_dd - SCORER_EPS) and (v6_pre_sr > 0.0))

    oos_dd = float(oos_intl_result["max_dd"])
    oos_gap = float(oos_intl_result["cagr_gap_pp"])
    oos_sr = float(oos_intl_result["excess_sr"])
    oos_br = bool(oos_intl_result.get("bracket_ok", False))
    c6_pass = bool(
        oos_br
        and (oos_dd <= C6_OOS_INTL_DD_LIMIT + SCORER_EPS)
        and (oos_gap <= C6_OOS_INTL_GAP_LIMIT_PP + SCORER_EPS)
        and (oos_sr > 0.0)
    )

    tw_keys = ("main_own", "main_static", "oos_own", "oos_static")
    tw_pass = all(tripwires.get(k) == "CLEAR" for k in tw_keys)

    gates = {
        "C1_max_dd": {
            "passed": c1_pass,
            "value": float(centre["max_dd"]),
            "limit": C1_CENTRE_DD_LIMIT,
        },
        "C2a_centre_gap": {
            "passed": c2a_pass,
            "value_pp": float(centre["cagr_gap_pp"]),
            "limit_pp": C2A_CENTRE_GAP_LIMIT_PP,
            "bracket_ok": bool(centre.get("bracket_ok", False)),
        },
        "C2b_plateau": {
            "passed": c2b_pass,
            "n_passed": plateau_passes,
            "min_required": C2B_PLATEAU_MIN_PASS,
        },
        "C3_dual_broker_efficiency": {
            "passed": c3_pass,
            "rebalances_per_yr": c3_events,
            "events_limit": C3_CENTRE_EVENTS_LIMIT,
            "annualized_turnover": c3_to,
            "turnover_limit": C3_CENTRE_TURNOVER_LIMIT,
        },
        "C4a_late_fill": {
            "passed": c4a_pass,
            "max_dd": float(late_fill_result["max_dd"]),
            "cagr_gap_pp": float(late_fill_result["cagr_gap_pp"]),
            "dd_limit": C4_STRESS_DD_LIMIT,
            "gap_limit_pp": C4_STRESS_GAP_LIMIT_PP,
        },
        "C4b_doubled_cost": {
            "passed": c4b_pass,
            "max_dd": float(doubled_cost_result["max_dd"]),
            "cagr_gap_pp": float(doubled_cost_result["cagr_gap_pp"]),
            "dd_limit": C4_STRESS_DD_LIMIT,
            "gap_limit_pp": C4_STRESS_GAP_LIMIT_PP,
        },
        "C5_pre_etf_oos": {
            "passed": c5_pass,
            "v6_max_dd": v6_pre_dd,
            "static_max_dd": st_pre_dd,
            "v6_excess_sr": v6_pre_sr,
        },
        "C6_oos_intl": {
            "passed": c6_pass,
            "max_dd": oos_dd,
            "dd_limit": C6_OOS_INTL_DD_LIMIT,
            "cagr_gap_pp": oos_gap,
            "gap_limit_pp": C6_OOS_INTL_GAP_LIMIT_PP,
            "excess_sr": oos_sr,
            "bracket_ok": oos_br,
        },
        "tie_tripwire": {
            "passed": tw_pass,
            **{k: tripwires.get(k) for k in tw_keys},
        },
    }

    all_pass = all(g["passed"] for g in gates.values())
    verdict = "PASS — DEPLOY TO PAPER TRADING" if all_pass else "FAIL — REJECT"
    return {
        "global_verdict": verdict,
        "all_gates_passed": all_pass,
        "gates": gates,
    }
