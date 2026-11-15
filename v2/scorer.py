"""Grid performance scorer (DEC-1) and DEC-16 INCOMPLETE kill-switch episode detector.

Implements Sections S and I of the Session 3 specification and Amendments 1-4 and 8:
- Evaluates the 27-variant parameter grid:
  target_vol in {0.08, 0.10, 0.12} x N in {20, 40, 60} x K in {0.07, 0.08, 0.09}.
- Note on cagr_gap_pp direction: the direction (bench_cagr - strat_cagr) * 100.0 is set in
  v2/metrics.py under ASSUMPTION (M1) (unconfirmed by owner); score_grid takes the
  cagr_gap_pp column as given and compares it against GAP_LIMIT_PP = 1.0 pp.
- DEC-1 outcome rule: returns 'PASS' iff:
  (a) all 27 base variants satisfy max_dd <= 0.10 (+ 1e-12 guard, ASSUMPTION S1),
  (b) at least 21 of 27 base variants satisfy cagr_gap_pp <= 1.0 (+ 1e-12 guard), and
  (c) the centre variant (target_vol=0.10, N=40, K=0.08) passes base C1, base C2,
      base C3 (whipsaw_pp <= 1.5 + 1e-12), and C5 (both late_fill and doubled_cost runs
      pass C1 and C2 against the fixed base-run benchmark).
- DEC-16 is_incomplete_episode: replays a fresh KillSwitchPolicy instance over a ledger's
  close_equity series, verifying every row's kill-switch state matches the ledger, and
  returns True iff the data ends mid-pause or with a trigger pending entry outside the data.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v2.kill_switch import KillSwitchPolicy

MAX_DD_LIMIT: float = 0.10
GAP_LIMIT_PP: float = 1.0
WHIPSAW_LIMIT_PP: float = 1.5
PLATEAU_MIN_PASS: int = 21
N_VARIANTS: int = 27

# ASSUMPTION (S1): 1e-12 numerical guard on <= threshold comparisons so exact decimal
# boundary values are not misclassified by IEEE-754 floating-point representation.
SCORER_EPS: float = 1e-12

GRID_TARGET_VOLS: tuple[float, ...] = (0.08, 0.10, 0.12)
GRID_NS: tuple[int, ...] = (20, 40, 60)
GRID_KS: tuple[float, ...] = (0.07, 0.08, 0.09)
CENTER_TARGET_VOL: float = 0.10
CENTER_N: int = 40
CENTER_K: float = 0.08
GRID_ATOL: float = 1e-9

BASE_REQUIRED_COLS: tuple[str, ...] = (
    "target_vol",
    "N",
    "K",
    "max_dd",
    "cagr_gap_pp",
)
CENTER_STRESS_COLS: tuple[str, ...] = (
    "whipsaw_pp",
    "late_fill_max_dd",
    "late_fill_cagr_gap_pp",
    "doubled_cost_max_dd",
    "doubled_cost_cagr_gap_pp",
)


def _extract_finite_float(val: Any, col: str, row_label: Any) -> float:
    """Validate that a cell is a non-boolean finite real number and return float(val)."""
    if isinstance(val, (bool, np.bool_)):
        raise ValueError(f"Boolean value not allowed in column '{col}' at row {row_label}")
    if val is None or (isinstance(val, (float, np.floating)) and np.isnan(val)):
        raise ValueError(f"NaN or None in column '{col}' at row {row_label}")
    if not isinstance(val, (int, float, np.number)):
        raise ValueError(
            f"Non-numeric value {val!r} in column '{col}' at row {row_label}"
        )
    if pd.isna(val):
        raise ValueError(f"NaN value in column '{col}' at row {row_label}")
    fval = float(val)
    if not np.isfinite(fval):
        raise ValueError(f"Non-finite value {fval} in column '{col}' at row {row_label}")
    return fval


def _extract_grid_int(val: Any, col: str, row_label: Any) -> int:
    """Validate that a cell is a non-boolean finite integer value and return int(val)."""
    fval = _extract_finite_float(val, col, row_label)
    if not isinstance(val, (int, np.integer)) and not fval.is_integer():
        raise ValueError(f"Non-integer value {val!r} in column '{col}' at row {row_label}")
    return int(round(fval))


def _match_canonical_float(
    val: float,
    allowed: tuple[float, ...],
    col: str,
    row_label: Any,
) -> float:
    """Match a float value against allowed canonical grid values within GRID_ATOL."""
    for candidate in allowed:
        if np.isclose(val, candidate, rtol=0.0, atol=GRID_ATOL):
            return candidate
    raise ValueError(
        f"Column '{col}' value {val} at row {row_label} is not in grid {allowed}"
    )


def score_grid(variants_df: pd.DataFrame) -> dict[str, Any]:
    """Evaluate Criteria 1-5 and the DEC-1 / C7 outcome rule on a 27-variant summary table.

    Note: The direction of `cagr_gap_pp` ((bench_cagr - strat_cagr) * 100.0) is defined in
    `v2/metrics.py` under ASSUMPTION (M1) (unconfirmed by owner). `score_grid` takes
    `cagr_gap_pp` as given and evaluates `cagr_gap_pp <= GAP_LIMIT_PP`.
    """
    if not isinstance(variants_df, pd.DataFrame):
        raise ValueError("variants_df must be a pandas DataFrame")

    for col in BASE_REQUIRED_COLS + CENTER_STRESS_COLS:
        if col not in variants_df.columns:
            raise ValueError(f"variants_df is missing required column '{col}'")

    if len(variants_df) != N_VARIANTS:
        raise ValueError(
            f"variants_df must have exactly {N_VARIANTS} rows, got {len(variants_df)}"
        )

    for col in BASE_REQUIRED_COLS:
        if pd.api.types.is_bool_dtype(variants_df[col].dtype) or not pd.api.types.is_numeric_dtype(
            variants_df[col].dtype
        ):
            raise ValueError(
                f"Base column '{col}' must have numeric non-bool dtype, got {variants_df[col].dtype}"
            )

    expected_grid = {
        (tv, n_val, k_val)
        for tv in GRID_TARGET_VOLS
        for n_val in GRID_NS
        for k_val in GRID_KS
    }
    observed_grid: set[tuple[float, int, float]] = set()
    center_positions: list[int] = []
    max_dds: list[float] = []
    cagr_gaps: list[float] = []

    for pos in range(len(variants_df)):
        row_label = variants_df.index[pos]
        tv_raw = _extract_finite_float(
            variants_df["target_vol"].iloc[pos], "target_vol", row_label
        )
        n_val = _extract_grid_int(variants_df["N"].iloc[pos], "N", row_label)
        k_raw = _extract_finite_float(variants_df["K"].iloc[pos], "K", row_label)
        dd_val = _extract_finite_float(
            variants_df["max_dd"].iloc[pos], "max_dd", row_label
        )
        gap_val = _extract_finite_float(
            variants_df["cagr_gap_pp"].iloc[pos], "cagr_gap_pp", row_label
        )

        if np.isclose(tv_raw, CENTER_TARGET_VOL, rtol=0.0, atol=GRID_ATOL) and (
            n_val == CENTER_N
        ) and np.isclose(k_raw, CENTER_K, rtol=0.0, atol=GRID_ATOL):
            center_positions.append(pos)

        tv_canon = _match_canonical_float(tv_raw, GRID_TARGET_VOLS, "target_vol", row_label)
        if n_val not in GRID_NS:
            raise ValueError(
                f"Column 'N' value {n_val} at row {row_label} is not in grid {GRID_NS}"
            )
        k_canon = _match_canonical_float(k_raw, GRID_KS, "K", row_label)

        triplet = (tv_canon, n_val, k_canon)
        if triplet in observed_grid:
            raise ValueError(f"Duplicate grid variant triplet {triplet} at row {row_label}")
        observed_grid.add(triplet)

        max_dds.append(dd_val)
        cagr_gaps.append(gap_val)

    if len(center_positions) != 1:
        raise ValueError(
            f"Expected exactly 1 centre row (target_vol=0.10, N=40, K=0.08), found {len(center_positions)}"
        )
    if observed_grid != expected_grid:
        raise ValueError("variants_df triplets do not match the required 27-point grid")

    center_pos = center_positions[0]
    center_label = variants_df.index[center_pos]
    center_max_dd = max_dds[center_pos]
    center_gap_pp = cagr_gaps[center_pos]

    center_whipsaw_pp = _extract_finite_float(
        variants_df["whipsaw_pp"].iloc[center_pos], "whipsaw_pp", center_label
    )
    lf_max_dd = _extract_finite_float(
        variants_df["late_fill_max_dd"].iloc[center_pos],
        "late_fill_max_dd",
        center_label,
    )
    lf_gap_pp = _extract_finite_float(
        variants_df["late_fill_cagr_gap_pp"].iloc[center_pos],
        "late_fill_cagr_gap_pp",
        center_label,
    )
    dc_max_dd = _extract_finite_float(
        variants_df["doubled_cost_max_dd"].iloc[center_pos],
        "doubled_cost_max_dd",
        center_label,
    )
    dc_gap_pp = _extract_finite_float(
        variants_df["doubled_cost_cagr_gap_pp"].iloc[center_pos],
        "doubled_cost_cagr_gap_pp",
        center_label,
    )

    n_c1_pass = sum(1 for dd in max_dds if dd <= MAX_DD_LIMIT + SCORER_EPS)
    n_c2_pass = sum(1 for gap in cagr_gaps if gap <= GAP_LIMIT_PP + SCORER_EPS)

    c1_grid_pass = n_c1_pass == N_VARIANTS
    c2_plateau_pass = n_c2_pass >= PLATEAU_MIN_PASS
    center_c1_pass = center_max_dd <= MAX_DD_LIMIT + SCORER_EPS
    center_c2_pass = center_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    center_c3_pass = center_whipsaw_pp <= WHIPSAW_LIMIT_PP + SCORER_EPS

    lf_c1_pass = lf_max_dd <= MAX_DD_LIMIT + SCORER_EPS
    lf_c2_pass = lf_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    lf_pass = lf_c1_pass and lf_c2_pass

    dc_c1_pass = dc_max_dd <= MAX_DD_LIMIT + SCORER_EPS
    dc_c2_pass = dc_gap_pp <= GAP_LIMIT_PP + SCORER_EPS
    dc_pass = dc_c1_pass and dc_c2_pass

    center_c5_pass = lf_pass and dc_pass

    reasons: list[str] = []
    if not c1_grid_pass:
        reasons.append(
            f"C1 grid failed: {n_c1_pass}/{N_VARIANTS} variants have max_dd <= {MAX_DD_LIMIT} "
            f"(worst max_dd = {max(max_dds):.6f})"
        )
    if not c2_plateau_pass:
        reasons.append(
            f"C2 plateau failed: {n_c2_pass}/{N_VARIANTS} variants have cagr_gap_pp <= "
            f"{GAP_LIMIT_PP} (required >= {PLATEAU_MIN_PASS})"
        )
    if not center_c1_pass:
        reasons.append(
            f"Centre C1 failed: centre max_dd = {center_max_dd:.6f} > {MAX_DD_LIMIT}"
        )
    if not center_c2_pass:
        reasons.append(
            f"Centre C2 failed: centre cagr_gap_pp = {center_gap_pp:.6f} > {GAP_LIMIT_PP}"
        )
    if not center_c3_pass:
        reasons.append(
            f"Centre C3 failed: centre whipsaw_pp = {center_whipsaw_pp:.6f} > {WHIPSAW_LIMIT_PP}"
        )
    if not lf_c1_pass:
        reasons.append(
            f"Centre C5 late-fill C1 failed: late_fill_max_dd = {lf_max_dd:.6f} > {MAX_DD_LIMIT}"
        )
    if not lf_c2_pass:
        reasons.append(
            f"Centre C5 late-fill C2 failed: late_fill_cagr_gap_pp = {lf_gap_pp:.6f} > {GAP_LIMIT_PP}"
        )
    if not dc_c1_pass:
        reasons.append(
            f"Centre C5 doubled-cost C1 failed: doubled_cost_max_dd = {dc_max_dd:.6f} > {MAX_DD_LIMIT}"
        )
    if not dc_c2_pass:
        reasons.append(
            f"Centre C5 doubled-cost C2 failed: doubled_cost_cagr_gap_pp = {dc_gap_pp:.6f} > {GAP_LIMIT_PP}"
        )

    all_passed = (
        c1_grid_pass
        and c2_plateau_pass
        and center_c1_pass
        and center_c2_pass
        and center_c3_pass
        and center_c5_pass
    )
    verdict = "PASS" if all_passed else "FAIL"

    return {
        "verdict": verdict,
        "reasons": reasons,
        "n_c1_pass": n_c1_pass,
        "n_c2_pass": n_c2_pass,
        "c1_grid": {
            "passed": c1_grid_pass,
            "n_pass": n_c1_pass,
            "required": N_VARIANTS,
            "value": float(max(max_dds)),
            "limit": MAX_DD_LIMIT,
        },
        "c2_plateau": {
            "passed": c2_plateau_pass,
            "n_pass": n_c2_pass,
            "required": PLATEAU_MIN_PASS,
            "value": n_c2_pass,
            "limit_pp": GAP_LIMIT_PP,
        },
        "center_c1": {
            "passed": center_c1_pass,
            "value": center_max_dd,
            "limit": MAX_DD_LIMIT,
        },
        "center_c2": {
            "passed": center_c2_pass,
            "value": center_gap_pp,
            "limit_pp": GAP_LIMIT_PP,
        },
        "center_c3": {
            "passed": center_c3_pass,
            "value": center_whipsaw_pp,
            "limit_pp": WHIPSAW_LIMIT_PP,
        },
        "center_c5_late_fill_c1": {
            "passed": lf_c1_pass,
            "value": lf_max_dd,
            "limit": MAX_DD_LIMIT,
        },
        "center_c5_late_fill_c2": {
            "passed": lf_c2_pass,
            "value": lf_gap_pp,
            "limit_pp": GAP_LIMIT_PP,
        },
        "center_c5_late_fill": {
            "passed": lf_pass,
            "max_dd": lf_max_dd,
            "cagr_gap_pp": lf_gap_pp,
        },
        "center_c5_doubled_cost_c1": {
            "passed": dc_c1_pass,
            "value": dc_max_dd,
            "limit": MAX_DD_LIMIT,
        },
        "center_c5_doubled_cost_c2": {
            "passed": dc_c2_pass,
            "value": dc_gap_pp,
            "limit_pp": GAP_LIMIT_PP,
        },
        "center_c5_doubled_cost": {
            "passed": dc_pass,
            "max_dd": dc_max_dd,
            "cagr_gap_pp": dc_gap_pp,
        },
        "center_c5": {
            "passed": center_c5_pass,
            "late_fill_passed": lf_pass,
            "doubled_cost_passed": dc_pass,
        },
    }


def is_incomplete_episode(
    ledger: pd.DataFrame,
    K: float,
    fill_delay: int = 1,
    pause_days: int = 21,
    initial_peak: float = 1.0,
) -> bool:
    """Derive the DEC-16 INCOMPLETE flag from a ledger by replaying a fresh KillSwitchPolicy.

    ASSUMPTION (I1): 'Episode' here means a kill-switch event. Replays a fresh
    KillSwitchPolicy(K, pause_days=pause_days, initial_peak=initial_peak) over the ledger
    (R-1), verifying that every row's kill_active (and optional kill-switch columns)
    matches the replay, and returns True iff after the final close the policy is still in
    an unfinished pause (_in_pause is True) or has a pending trigger awaiting entry
    (_opens_until_entry > 0).
    """
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    if fill_delay not in (1, 2):
        raise ValueError(f"fill_delay must be 1 or 2, got {fill_delay}")
    for req_col in ("close_equity", "kill_active"):
        if req_col not in ledger.columns:
            raise ValueError(f"ledger is missing required column '{req_col}'")
    ledger_dates = ledger.index.astype(str)
    if ledger_dates.duplicated().any() or not ledger_dates.is_monotonic_increasing:
        raise ValueError("ledger dates must be strictly increasing")

    # R-1 (Amendment 1): Always instantiate a fresh KillSwitchPolicy per call.
    policy = KillSwitchPolicy(K, pause_days=pause_days, initial_peak=initial_peak)

    has_days_in_pause = "days_in_pause" in ledger.columns
    has_forced_trade = "forced_trade" in ledger.columns
    has_op_peak = "operational_peak" in ledger.columns
    has_op_dd = "operational_drawdown" in ledger.columns

    for idx_val, row in ledger.iterrows():
        date_str = str(idx_val)
        open_dec = policy.on_open(date_str, 1.0)

        raw_kill_active = row["kill_active"]
        if not isinstance(raw_kill_active, (bool, np.bool_)):
            raise ValueError(
                f"kill_active must be bool on '{date_str}', got {raw_kill_active!r}"
            )
        led_kill_active = bool(raw_kill_active)
        if led_kill_active != bool(open_dec["kill_active"]):
            raise ValueError(
                f"Replay kill_active mismatch on '{date_str}': ledger={led_kill_active}, "
                f"replayed={open_dec['kill_active']}"
            )

        if has_days_in_pause:
            if pd.isna(row["days_in_pause"]):
                raise ValueError(f"NaN in optional column 'days_in_pause' on '{date_str}'")
            if int(row["days_in_pause"]) != int(open_dec["days_in_pause"]):
                raise ValueError(
                    f"Replay days_in_pause mismatch on '{date_str}': "
                    f"ledger={int(row['days_in_pause'])}, replayed={open_dec['days_in_pause']}"
                )

        if has_forced_trade:
            if pd.isna(row["forced_trade"]):
                raise ValueError(f"NaN in optional column 'forced_trade' on '{date_str}'")
            if bool(row["forced_trade"]) != bool(open_dec["forced_trade"]):
                raise ValueError(
                    f"Replay forced_trade mismatch on '{date_str}': "
                    f"ledger={bool(row['forced_trade'])}, replayed={open_dec['forced_trade']}"
                )

        close_eq = _extract_finite_float(row["close_equity"], "close_equity", date_str)
        if close_eq <= 0.0:
            raise ValueError(f"close_equity must be > 0 on '{date_str}', got {close_eq}")

        close_dec = policy.on_close(date_str, close_eq, fill_delay=fill_delay)

        if has_op_peak:
            if pd.isna(row["operational_peak"]):
                raise ValueError(f"NaN in optional column 'operational_peak' on '{date_str}'")
            if not np.isclose(
                float(row["operational_peak"]),
                float(close_dec["operational_peak"]),
                rtol=1e-12,
                atol=1e-12,
            ):
                raise ValueError(
                    f"Replay operational_peak mismatch on '{date_str}': "
                    f"ledger={row['operational_peak']}, replayed={close_dec['operational_peak']}"
                )

        if has_op_dd:
            if pd.isna(row["operational_drawdown"]):
                raise ValueError(f"NaN in optional column 'operational_drawdown' on '{date_str}'")
            if not np.isclose(
                float(row["operational_drawdown"]),
                float(close_dec["operational_drawdown"]),
                rtol=1e-12,
                atol=1e-12,
            ):
                raise ValueError(
                    f"Replay operational_drawdown mismatch on '{date_str}': "
                    f"ledger={row['operational_drawdown']}, replayed={close_dec['operational_drawdown']}"
                )

    return bool(policy._in_pause or (policy._opens_until_entry > 0))
