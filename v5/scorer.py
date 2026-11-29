"""Binding Gate 2 scorer for Genesis v5 (SPEC_v5.0.md Section 4, V5-DEC-9)."""

from __future__ import annotations

from typing import Any

SCORER_EPS: float = 1e-12
C1_CENTRE_DD_LIMIT: float = 0.15
C2A_CENTRE_GAP_LIMIT_PP: float = 0.0
C2B_PLATEAU_DD_LIMIT: float = 0.18
C2B_PLATEAU_GAP_LIMIT_PP: float = 1.0
C2B_PLATEAU_MIN_PASS: int = 7
C3_CENTRE_TURNOVER_LIMIT: float = 1.50
C4_STRESS_DD_LIMIT: float = 0.16
C4_STRESS_GAP_LIMIT_PP: float = 0.50


def score_v5_gate2(
    grid_results: list[dict[str, Any]],
    late_fill_result: dict[str, Any],
    doubled_cost_result: dict[str, Any],
    pre_etf_oos_result: dict[str, Any],
    tripwires: dict[str, str],
) -> dict[str, Any]:
    """Evaluate all 5 binding criteria + tie tripwire for Genesis v5."""
    if len(grid_results) != 9:
        raise ValueError(f"Expected 9 grid results, got {len(grid_results)}")
    centres = [r for r in grid_results if r.get("is_center")]
    if len(centres) != 1:
        raise ValueError(f"Expected exactly 1 centre variant, found {len(centres)}")
    centre = centres[0]

    # C1: Centre Max DD <= 15.0%
    c1_pass = bool(float(centre["max_dd"]) <= C1_CENTRE_DD_LIMIT + SCORER_EPS)

    # C2a: Centre CAGR gap <= 0.00 pp (strategy >= DD-matched static benchmark)
    c2a_pass = bool(
        centre.get("bracket_ok", False)
        and float(centre["cagr_gap_pp"]) <= C2A_CENTRE_GAP_LIMIT_PP + SCORER_EPS
    )

    # C2b: Plateau >= 7/9 variants clear DD <= 18% and CAGR gap <= 1.00 pp
    plateau_passes = 0
    for r in grid_results:
        ok = (
            bool(r.get("bracket_ok", False))
            and float(r["max_dd"]) <= C2B_PLATEAU_DD_LIMIT + SCORER_EPS
            and float(r["cagr_gap_pp"]) <= C2B_PLATEAU_GAP_LIMIT_PP + SCORER_EPS
        )
        if ok:
            plateau_passes += 1
    c2b_pass = bool(plateau_passes >= C2B_PLATEAU_MIN_PASS)

    # C3: Centre annualized two-way turnover <= 150%/yr
    c3_pass = bool(float(centre["annualized_turnover"]) <= C3_CENTRE_TURNOVER_LIMIT + SCORER_EPS)

    # C4a & C4b: Stress runs (T+2 late fill and 6 bps doubled cost)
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

    # C5: 1962-2007 Pre-ETF OOS reduces Max DD below static 62.5/37.5 AND Excess SR > 0
    v5_pre_dd = float(pre_etf_oos_result["v5_max_dd"])
    st_pre_dd = float(pre_etf_oos_result["static_max_dd"])
    v5_pre_sr = float(pre_etf_oos_result["v5_excess_sr"])
    c5_pass = bool((v5_pre_dd < st_pre_dd - SCORER_EPS) and (v5_pre_sr > 0.0))

    # Episode Tie Tripwire
    tw_pass = bool(
        tripwires.get("strategy_own") == "CLEAR"
        and tripwires.get("static_basket") == "CLEAR"
    )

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
        "C3_turnover": {
            "passed": c3_pass,
            "value": float(centre["annualized_turnover"]),
            "limit": C3_CENTRE_TURNOVER_LIMIT,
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
            "v5_max_dd": v5_pre_dd,
            "static_max_dd": st_pre_dd,
            "v5_excess_sr": v5_pre_sr,
        },
        "tie_tripwire": {
            "passed": tw_pass,
            "strategy_own": tripwires.get("strategy_own"),
            "static_basket": tripwires.get("static_basket"),
        },
    }

    all_pass = all(g["passed"] for g in gates.values())
    verdict = "PASS — DEPLOY TO PAPER TRADING" if all_pass else "FAIL — REJECT"
    return {
        "global_verdict": verdict,
        "all_gates_passed": all_pass,
        "gates": gates,
    }
