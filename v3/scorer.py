"""Genesis v3 binding Gate 2 multi-ETF scorer (SPEC_v3.0.md Section 4).

Evaluates the 3x3 parameter grid per ETF:
  target_vol in {0.06, 0.08, 0.10} x N in {20, 40, 60} (9 variants/ETF),
with sole shippable centre (target_vol=0.08, N=40) (Reading A / V3-DEC-6).

Global Verdict (V3-C7) returns 'PASS' iff on ALL THREE ETFs (SPY, EFA, IWM):
  - Criterion 1: Centre max_dd <= limit[etf] (SPY: 0.18, EFA: 0.20, IWM: 0.20)
  - Criterion 2a: Centre cagr_gap_pp <= 1.00 pp
  - Criterion 2b: >= 7/9 grid variants have cagr_gap_pp <= 1.00 pp
  - Criterion 5a (late_fill) & 5b (doubled_cost): Centre passes both C1 and C2a
    against the DEC-4 fixed base-run benchmark
  - Episode-depth tie tripwire is 'CLEAR'.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v3.validation import require_finite_float, require_int

GRID_TARGET_VOLS: tuple[float, ...] = (0.06, 0.08, 0.10)
GRID_NS: tuple[int, ...] = (20, 40, 60)
CENTER_TARGET_VOL: float = 0.08
CENTER_N: int = 40
N_VARIANTS: int = 9
PLATEAU_MIN_PASS: int = 7
GAP_LIMIT_PP: float = 1.0
SCORER_EPS: float = 1e-12
GRID_ATOL: float = 1e-9

REQUIRED_ETFS: tuple[str, ...] = ("SPY", "EFA", "IWM")
ETF_MAX_DD_LIMITS: dict[str, float] = {
    "SPY": 0.18,
    "EFA": 0.20,
    "IWM": 0.20,
}

BASE_REQUIRED_COLS: tuple[str, ...] = ("target_vol", "N", "max_dd", "cagr_gap_pp")
CENTER_STRESS_COLS: tuple[str, ...] = (
    "late_fill_max_dd",
    "late_fill_cagr_gap_pp",
    "doubled_cost_max_dd",
    "doubled_cost_cagr_gap_pp",
)


def _match_canonical_float(
    val: float,
    allowed: tuple[float, ...],
    col: str,
    row_label: Any,
) -> float:
    for candidate in allowed:
        if np.isclose(val, candidate, rtol=0.0, atol=GRID_ATOL):
            return candidate
    raise ValueError(f"Column '{col}' value {val} at row {row_label} not in grid {allowed}")


def score_etf_grid(
    ticker: str,
    variants_df: pd.DataFrame,
    tripwire_status: str = "CLEAR",
) -> dict[str, Any]:
    """Score a single ETF's 9-variant grid + centre stress runs under SPEC Section 4."""
    etf = str(ticker).upper()
    if etf not in ETF_MAX_DD_LIMITS:
        raise ValueError(f"Unsupported ETF '{etf}'; expected one of {REQUIRED_ETFS}")
    if tripwire_status not in ("CLEAR", "TRIGGERED"):
        raise ValueError(
            f"tripwire_status must be 'CLEAR' or 'TRIGGERED', got {tripwire_status!r}"
        )
    if not isinstance(variants_df, pd.DataFrame):
        raise ValueError("variants_df must be a pandas DataFrame")

    for col in BASE_REQUIRED_COLS + CENTER_STRESS_COLS:
        if col not in variants_df.columns:
            raise ValueError(f"{etf} variants_df is missing required column '{col}'")
    if len(variants_df) != N_VARIANTS:
        raise ValueError(
            f"{etf} variants_df must have exactly {N_VARIANTS} rows, got {len(variants_df)}"
        )

    for col in BASE_REQUIRED_COLS:
        if pd.api.types.is_bool_dtype(variants_df[col].dtype) or not pd.api.types.is_numeric_dtype(
            variants_df[col].dtype
        ):
            raise ValueError(
                f"{etf} base column '{col}' must be numeric non-bool, got {variants_df[col].dtype}"
            )

    expected_grid = {(tv, n_val) for tv in GRID_TARGET_VOLS for n_val in GRID_NS}
    observed_grid: set[tuple[float, int]] = set()
    center_positions: list[int] = []
    max_dds: list[float] = []
    cagr_gaps: list[float] = []

    for pos in range(len(variants_df)):
        row_label = variants_df.index[pos]
        tv_raw = require_finite_float(
            variants_df["target_vol"].iloc[pos], f"{etf}.target_vol[{row_label}]"
        )
        n_val = require_int(variants_df["N"].iloc[pos], f"{etf}.N[{row_label}]")
        dd_val = require_finite_float(
            variants_df["max_dd"].iloc[pos], f"{etf}.max_dd[{row_label}]", min_val=0.0
        )
        gap_val = require_finite_float(
            variants_df["cagr_gap_pp"].iloc[pos], f"{etf}.cagr_gap_pp[{row_label}]"
        )

        tv_canon = _match_canonical_float(tv_raw, GRID_TARGET_VOLS, "target_vol", row_label)
        if n_val not in GRID_NS:
            raise ValueError(
                f"{etf} column 'N' value {n_val} at row {row_label} not in grid {GRID_NS}"
            )

        pair = (tv_canon, n_val)
        if pair in observed_grid:
            raise ValueError(f"{etf} duplicate grid variant pair {pair} at row {row_label}")
        observed_grid.add(pair)

        if np.isclose(tv_canon, CENTER_TARGET_VOL, rtol=0.0, atol=GRID_ATOL) and n_val == CENTER_N:
            center_positions.append(pos)

        max_dds.append(dd_val)
        cagr_gaps.append(gap_val)

    if len(center_positions) != 1 or observed_grid != expected_grid:
        raise ValueError(f"{etf} variants_df does not match the exact 9-point v3 grid")

    c_pos = center_positions[0]
    c_label = variants_df.index[c_pos]
    c_max_dd = max_dds[c_pos]
    c_gap_pp = cagr_gaps[c_pos]

    lf_max_dd = require_finite_float(
        variants_df["late_fill_max_dd"].iloc[c_pos], f"{etf}.late_fill_max_dd[{c_label}]", min_val=0.0
    )
    lf_gap_pp = require_finite_float(
        variants_df["late_fill_cagr_gap_pp"].iloc[c_pos], f"{etf}.late_fill_cagr_gap_pp[{c_label}]"
    )
    dc_max_dd = require_finite_float(
        variants_df["doubled_cost_max_dd"].iloc[c_pos], f"{etf}.doubled_cost_max_dd[{c_label}]", min_val=0.0
    )
    dc_gap_pp = require_finite_float(
        variants_df["doubled_cost_cagr_gap_pp"].iloc[c_pos], f"{etf}.doubled_cost_cagr_gap_pp[{c_label}]"
    )

    dd_limit = ETF_MAX_DD_LIMITS[etf]
    n_c2_pass = sum(1 for g in cagr_gaps if g <= GAP_LIMIT_PP + SCORER_EPS)

    center_c1_pass = c_max_dd <= dd_limit + SCORER_EPS
    center_c2_pass = c_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    c2_plateau_pass = n_c2_pass >= PLATEAU_MIN_PASS
    lf_c1_pass = lf_max_dd <= dd_limit + SCORER_EPS
    lf_c2_pass = lf_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    dc_c1_pass = dc_max_dd <= dd_limit + SCORER_EPS
    dc_c2_pass = dc_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    center_c5_pass = lf_c1_pass and lf_c2_pass and dc_c1_pass and dc_c2_pass
    tripwire_pass = tripwire_status == "CLEAR"

    reasons: list[str] = []
    if not center_c1_pass:
        reasons.append(f"{etf} Criterion 1 failed: centre max_dd={c_max_dd:.6f} > {dd_limit:.2f}")
    if not center_c2_pass:
        reasons.append(
            f"{etf} Criterion 2a failed: centre cagr_gap_pp={c_gap_pp:.6f} > {GAP_LIMIT_PP:.2f}"
        )
    if not c2_plateau_pass:
        reasons.append(
            f"{etf} Criterion 2b plateau failed: {n_c2_pass}/{N_VARIANTS} pass (need >= {PLATEAU_MIN_PASS})"
        )
    if not lf_c1_pass:
        reasons.append(
            f"{etf} Criterion 5a late-fill C1 failed: lf_max_dd={lf_max_dd:.6f} > {dd_limit:.2f}"
        )
    if not lf_c2_pass:
        reasons.append(
            f"{etf} Criterion 5a late-fill C2 failed: lf_gap_pp={lf_gap_pp:.6f} > {GAP_LIMIT_PP:.2f}"
        )
    if not dc_c1_pass:
        reasons.append(
            f"{etf} Criterion 5b doubled-cost C1 failed: dc_max_dd={dc_max_dd:.6f} > {dd_limit:.2f}"
        )
    if not dc_c2_pass:
        reasons.append(
            f"{etf} Criterion 5b doubled-cost C2 failed: dc_gap_pp={dc_gap_pp:.6f} > {GAP_LIMIT_PP:.2f}"
        )
    if not tripwire_pass:
        reasons.append(f"{etf} Episode-depth tie tripwire TRIGGERED (adjacent depth diff <= 1e-9)")

    etf_pass = (
        center_c1_pass
        and center_c2_pass
        and c2_plateau_pass
        and center_c5_pass
        and tripwire_pass
    )

    return {
        "ticker": etf,
        "outcome": "PASS" if etf_pass else "FAIL",
        "max_dd_limit": dd_limit,
        "center_max_dd": c_max_dd,
        "center_cagr_gap_pp": c_gap_pp,
        "n_c2_pass": n_c2_pass,
        "n_variants": N_VARIANTS,
        "center_c1_pass": center_c1_pass,
        "center_c2_pass": center_c2_pass,
        "c2_plateau_pass": c2_plateau_pass,
        "late_fill_pass": lf_c1_pass and lf_c2_pass,
        "doubled_cost_pass": dc_c1_pass and dc_c2_pass,
        "center_c5_pass": center_c5_pass,
        "tripwire_status": tripwire_status,
        "reasons": reasons,
    }


def score_v3_all_etfs(
    etf_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute global Gate 2 verdict (V3-C7) requiring PASS on all three ETFs."""
    missing = [etf for etf in REQUIRED_ETFS if etf not in etf_results]
    extra = [etf for etf in etf_results if etf not in REQUIRED_ETFS]
    if missing or extra:
        raise ValueError(
            f"etf_results must contain exact keys {REQUIRED_ETFS}; missing={missing}, extra={extra}"
        )

    all_reasons: list[str] = []
    per_etf_outcomes: dict[str, str] = {}
    for etf in REQUIRED_ETFS:
        res = etf_results[etf]
        outcome = res["outcome"]
        if outcome not in ("PASS", "FAIL"):
            raise ValueError(f"Invalid outcome for {etf}: {outcome!r}")
        per_etf_outcomes[etf] = outcome
        all_reasons.extend(res["reasons"])

    global_pass = all(per_etf_outcomes[etf] == "PASS" for etf in REQUIRED_ETFS)
    return {
        "outcome": "PASS" if global_pass else "FAIL",
        "verdict": "DEPLOY TO PAPER TRADING" if global_pass else "REJECT",
        "per_etf_outcomes": per_etf_outcomes,
        "reasons": all_reasons,
    }
