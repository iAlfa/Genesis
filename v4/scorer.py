"""Genesis v4 binding Gate 2 multi-basket + diversification scorer (SPEC Section 4).

Implements V4-DEC-8, V4-DEC-11, V4-DEC-12:
- 3x3 grid: L in (126, 189, 252) x N in (20, 40, 60); Reading A centre = (189, 40).
- Criterion 1 (Max DD): PRIMARY <= 18.0%, OOS <= 25.0% at centre + stress runs.
- Criterion 2a (Centre Gap): bracket_status == 'OK' and cagr_gap_pp <= 1.00 pp.
- Criterion 2b (Grid Plateau): >= 7 / 9 variants with bracket_status == 'OK' and cagr_gap_pp <= 1.00 pp.
- Criterion 3 (Diversification, Primary): corr(v4_primary_centre, v3_SPY_centre) <= 0.30.
- Criterion 5a/5b (Centre Stresses): late_fill (fill_delay=2, 5 bps) & doubled_cost (10 bps) pass C1 & C2a.
- Tie Tripwire: CLEAR (min_adjacent_depth_diff > 1e-9) on BOTH baskets.
"""

from __future__ import annotations

from typing import Any

from v4.validation import require_finite_float

LOOKBACK_GRID: tuple[int, ...] = (126, 189, 252)
VOL_WINDOW_GRID: tuple[int, ...] = (20, 40, 60)
CENTRE_LOOKBACK: int = 189
CENTRE_VOL_WINDOW: int = 40

SCORER_EPS: float = 1e-12
C2_MAX_GAP_PP: float = 1.0
C2B_MIN_PLATEAU_PASS: int = 7
C3_MAX_CORR_V3: float = 0.30
MAX_DD_LIMITS: dict[str, float] = {
    "PRIMARY": 0.18,
    "OOS": 0.25,
}


def score_basket_gate2(
    basket_name: str,
    variants: list[dict[str, Any]],
    centre_stresses: dict[str, dict[str, Any]],
    tripwire: dict[str, Any],
    max_dd_limit: float | None = None,
) -> dict[str, Any]:
    """Score one basket's 3x3 grid, centre stresses, and episode tie tripwire against Section 4."""
    if len(variants) != 9:
        raise ValueError(f"{basket_name} expected exactly 9 grid variants, got {len(variants)}")

    dd_limit = (
        MAX_DD_LIMITS[basket_name]
        if max_dd_limit is None
        else require_finite_float(max_dd_limit, "max_dd_limit", min_val=0.0, max_val=1.0)
    )

    expected_pairs = {(l, n) for l in LOOKBACK_GRID for n in VOL_WINDOW_GRID}
    actual_pairs = {(int(v["lookback"]), int(v["vol_window"])) for v in variants}
    if actual_pairs != expected_pairs:
        raise ValueError(f"{basket_name} grid pairs {actual_pairs} != expected {expected_pairs}")

    centre_list = [
        v for v in variants
        if int(v["lookback"]) == CENTRE_LOOKBACK and int(v["vol_window"]) == CENTRE_VOL_WINDOW
    ]
    assert len(centre_list) == 1
    centre = centre_list[0]

    c_dd = require_finite_float(centre["max_dd"], f"{basket_name}.centre.max_dd", min_val=0.0)
    c_gap = require_finite_float(centre["cagr_gap_pp"], f"{basket_name}.centre.cagr_gap_pp")
    c_bracket_status = str(centre.get("bracket_status", "MISSING"))
    c_bracket_ok = c_bracket_status == "OK"

    c1_pass = bool(c_dd <= dd_limit + SCORER_EPS)
    c2a_pass = bool(c_bracket_ok and (c_gap <= C2_MAX_GAP_PP + SCORER_EPS))

    n_c2_pass = 0
    for v in variants:
        v_gap = require_finite_float(v["cagr_gap_pp"], "variant.cagr_gap_pp")
        v_br_ok = str(v.get("bracket_status", "MISSING")) == "OK"
        if v_br_ok and (v_gap <= C2_MAX_GAP_PP + SCORER_EPS):
            n_c2_pass += 1
    c2b_pass = bool(n_c2_pass >= C2B_MIN_PLATEAU_PASS)

    lf = centre_stresses["late_fill"]
    dc = centre_stresses["doubled_cost"]
    lf_dd = require_finite_float(lf["max_dd"], f"{basket_name}.late_fill.max_dd", min_val=0.0)
    lf_gap = require_finite_float(lf["cagr_gap_pp"], f"{basket_name}.late_fill.cagr_gap_pp")
    dc_dd = require_finite_float(dc["max_dd"], f"{basket_name}.doubled_cost.max_dd", min_val=0.0)
    dc_gap = require_finite_float(dc["cagr_gap_pp"], f"{basket_name}.doubled_cost.cagr_gap_pp")

    c5a_pass = bool(
        c_bracket_ok and (lf_dd <= dd_limit + SCORER_EPS) and (lf_gap <= C2_MAX_GAP_PP + SCORER_EPS)
    )
    c5b_pass = bool(
        c_bracket_ok and (dc_dd <= dd_limit + SCORER_EPS) and (dc_gap <= C2_MAX_GAP_PP + SCORER_EPS)
    )
    tripwire_pass = str(tripwire.get("status")) == "CLEAR"

    failures: list[str] = []
    if not c1_pass:
        failures.append(f"C1 Max DD {c_dd:.4f} > {dd_limit:.4f}")
    if not c2a_pass:
        failures.append(f"C2a Centre Gap {c_gap:.2f} pp (bracket={c_bracket_status})")
    if not c2b_pass:
        failures.append(f"C2b Plateau {n_c2_pass}/9 < {C2B_MIN_PLATEAU_PASS}/9")
    if not c5a_pass:
        failures.append(f"C5a Late-Fill DD={lf_dd:.4f}, gap={lf_gap:.2f} pp")
    if not c5b_pass:
        failures.append(f"C5b 2x-Cost DD={dc_dd:.4f}, gap={dc_gap:.2f} pp")
    if not tripwire_pass:
        failures.append(f"Tripwire {tripwire.get('status')}")

    return {
        "basket": basket_name,
        "max_dd_limit": dd_limit,
        "centre_max_dd": c_dd,
        "centre_cleared_20pct_dd": bool(c_dd <= 0.20 + SCORER_EPS),
        "centre_cagr_gap_pp": c_gap,
        "centre_bracket_status": c_bracket_status,
        "c1_max_dd_passed": c1_pass,
        "c2a_centre_gap_passed": c2a_pass,
        "c2b_plateau_count": n_c2_pass,
        "c2b_plateau_passed": c2b_pass,
        "c5a_late_fill_passed": c5a_pass,
        "c5b_doubled_cost_passed": c5b_pass,
        "tripwire_passed": tripwire_pass,
        "basket_passed": len(failures) == 0,
        "failures": failures,
    }


def score_global_gate2(
    primary_score: dict[str, Any],
    oos_score: dict[str, Any],
    corr_primary_v3: float,
    max_corr_limit: float = C3_MAX_CORR_V3,
) -> dict[str, Any]:
    """Combine PRIMARY, OOS, and Criterion 3 diversification into global Gate 2 verdict (V4-C7)."""
    corr = require_finite_float(corr_primary_v3, "corr_primary_v3", min_val=-1.0, max_val=1.0)
    limit = require_finite_float(max_corr_limit, "max_corr_limit", min_val=-1.0, max_val=1.0)
    c3_pass = bool(corr <= limit + SCORER_EPS)

    all_failures: list[str] = []
    for f in primary_score["failures"]:
        all_failures.append(f"PRIMARY: {f}")
    for f in oos_score["failures"]:
        all_failures.append(f"OOS: {f}")
    if not c3_pass:
        all_failures.append(f"C3 Diversification corr={corr:.4f} > {limit:.4f}")

    passed = bool(primary_score["basket_passed"] and oos_score["basket_passed"] and c3_pass)
    return {
        "global_verdict": "PASS" if passed else "FAIL",
        "recommendation": "DEPLOY TO PAPER TRADING" if passed else "REJECT",
        "primary_passed": bool(primary_score["basket_passed"]),
        "oos_passed": bool(oos_score["basket_passed"]),
        "corr_primary_v3": corr,
        "corr_limit": limit,
        "c3_diversification_passed": c3_pass,
        "failures": all_failures,
    }
