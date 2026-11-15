"""Unit tests for v2/scorer.py (Sections S and I, and Amendments 1-4 and 8).

Every expected constant and ledger row is hand-derived in comments without calling
code under test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from v2.scorer import (
    is_incomplete_episode,
    score_grid,
)

# Hand-written from phase2_design_plan_argon.txt line 230. Deliberately NOT imported
# from v2.scorer, so a wrong grid in the code cannot also change this fixture.
EXPECTED_TARGET_VOLS = (0.08, 0.10, 0.12)
EXPECTED_NS = (20, 40, 60)
EXPECTED_KS = (0.07, 0.08, 0.09)


def _make_all_pass_grid_df() -> pd.DataFrame:
    """Build a synthetic 27-row summary DataFrame matching the exact 27-point grid
    where all criteria pass comfortably and non-centre C3/C5 cells are NaN.
    """
    rows: list[dict[str, float | int]] = []
    for tv in EXPECTED_TARGET_VOLS:
        for n_val in EXPECTED_NS:
            for k_val in EXPECTED_KS:
                is_center = (tv == 0.10) and (n_val == 40) and (k_val == 0.08)
                rows.append(
                    {
                        "target_vol": tv,
                        "N": n_val,
                        "K": k_val,
                        "max_dd": 0.08,
                        "cagr_gap_pp": 0.50,
                        "whipsaw_pp": 0.80 if is_center else float("nan"),
                        "late_fill_max_dd": 0.09 if is_center else float("nan"),
                        "late_fill_cagr_gap_pp": 0.60 if is_center else float("nan"),
                        "doubled_cost_max_dd": 0.085 if is_center else float("nan"),
                        "doubled_cost_cagr_gap_pp": 0.70 if is_center else float("nan"),
                    }
                )
    return pd.DataFrame(rows)


def test_scorer_all_pass_and_exact_boundaries():
    """Verify all-pass gives PASS and exact boundary values (10.0%, 1.0 pp, 1.5 pp,
    21 of 27 variants) also give PASS.

    Hand derivation:
    1. Comfortable all-pass: all 27 have max_dd = 0.08 <= 0.10 (n_c1_pass = 27) and
       cagr_gap_pp = 0.50 <= 1.0 (n_c2_pass = 27); centre has whipsaw_pp = 0.80 <= 1.5,
       late_fill = (0.09, 0.60), doubled_cost = (0.085, 0.70) -> verdict = 'PASS'.
    2. Exact boundaries:
       - All 27 variants have max_dd = 0.10 (exact C1 limit) -> n_c1_pass = 27.
       - 21 variants (including centre) have cagr_gap_pp = 1.0 (exact C2 limit) and
         6 non-centre variants have cagr_gap_pp = 2.50 -> n_c2_pass = 21 (exact plateau limit).
       - Centre has whipsaw_pp = 1.5, late_fill_max_dd = 0.10, late_fill_cagr_gap_pp = 1.0,
         doubled_cost_max_dd = 0.10, doubled_cost_cagr_gap_pp = 1.0.
       - Verdict = 'PASS', reasons = [].
    """
    df_pass = _make_all_pass_grid_df()
    res_pass = score_grid(df_pass)
    assert res_pass["verdict"] == "PASS"
    assert res_pass["reasons"] == []
    assert res_pass["n_c1_pass"] == 27
    assert res_pass["n_c2_pass"] == 27
    assert res_pass["c1_grid"]["passed"] is True
    assert res_pass["c2_plateau"]["passed"] is True
    assert res_pass["center_c1"]["passed"] is True
    assert res_pass["center_c2"]["passed"] is True
    assert res_pass["center_c3"]["passed"] is True
    assert res_pass["center_c5"]["passed"] is True

    # Exact boundaries
    df_bound = _make_all_pass_grid_df()
    df_bound["max_dd"] = 0.10
    df_bound["cagr_gap_pp"] = 1.0

    # Set exactly 6 non-centre rows to cagr_gap_pp = 2.50 so 27 - 6 = 21 pass C2
    non_center_indices = [
        idx
        for idx, r in df_bound.iterrows()
        if not (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ]
    for idx in non_center_indices[:6]:
        df_bound.loc[idx, "cagr_gap_pp"] = 2.50

    center_idx = [
        idx
        for idx, r in df_bound.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]
    df_bound.loc[center_idx, "whipsaw_pp"] = 1.5
    df_bound.loc[center_idx, "late_fill_max_dd"] = 0.10
    df_bound.loc[center_idx, "late_fill_cagr_gap_pp"] = 1.0
    df_bound.loc[center_idx, "doubled_cost_max_dd"] = 0.10
    df_bound.loc[center_idx, "doubled_cost_cagr_gap_pp"] = 1.0

    res_bound = score_grid(df_bound)
    assert res_bound["verdict"] == "PASS"
    assert res_bound["reasons"] == []
    assert res_bound["n_c1_pass"] == 27
    assert res_bound["n_c2_pass"] == 21
    assert pytest.approx(res_bound["center_c1"]["value"], rel=1e-12) == 0.10
    assert pytest.approx(res_bound["center_c2"]["value"], rel=1e-12) == 1.0
    assert pytest.approx(res_bound["center_c3"]["value"], rel=1e-12) == 1.5


def test_scorer_flips_c1_c2_c3_c5_and_ignores_extra_columns():
    """Verify flipping each criterion individually flips the verdict to FAIL, while
    non-centre stress values and extra diagnostic columns cannot change the verdict.

    Hand-derived test flips:
    - C1 grid flip: 1 non-centre variant at max_dd = 0.1001 (10.01%) -> n_c1_pass = 26 -> FAIL.
    - C2 plateau flip: 7 non-centre variants at cagr_gap_pp = 1.01 -> n_c2_pass = 20 -> FAIL;
      6 non-centre variants at 1.01 -> n_c2_pass = 21 -> PASS.
    - Centre C2 flip: centre cagr_gap_pp = 1.01 (while 26 non-centre pass, n_c2_pass = 26 >= 21) -> FAIL.
    - Centre C3 flip: centre whipsaw_pp = 1.51 -> FAIL; non-centre whipsaw_pp = 5.0 with
      centre whipsaw_pp = 0.80 -> PASS.
    - Centre C5 flips: late_fill_max_dd = 0.1001 -> FAIL; doubled_cost_cagr_gap_pp = 1.01 -> FAIL.
    - Extra diagnostic columns (c1a_dd, dsr, custom_note) do not alter PASS or FAIL.
    """
    base_df = _make_all_pass_grid_df()
    non_center_indices = [
        idx
        for idx, r in base_df.iterrows()
        if not (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ]
    center_idx = [
        idx
        for idx, r in base_df.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]

    # 1. Flip C1 on a single non-centre variant (10.01% = 0.1001)
    df_c1 = base_df.copy()
    df_c1.loc[non_center_indices[0], "max_dd"] = 0.1001
    res_c1 = score_grid(df_c1)
    assert res_c1["verdict"] == "FAIL"
    assert res_c1["n_c1_pass"] == 26
    assert res_c1["c1_grid"]["passed"] is False
    assert pytest.approx(res_c1["c1_grid"]["value"], rel=1e-12) == 0.1001
    assert res_c1["center_c1"]["passed"] is True

    # 2. Flip C2 plateau: 20 of 27 pass (7 non-centre fail at 1.01) -> FAIL
    df_c2_20 = base_df.copy()
    for idx in non_center_indices[:7]:
        df_c2_20.loc[idx, "cagr_gap_pp"] = 1.01
    res_c2_20 = score_grid(df_c2_20)
    assert res_c2_20["verdict"] == "FAIL"
    assert res_c2_20["n_c2_pass"] == 20
    assert res_c2_20["c2_plateau"]["passed"] is False

    # 21 of 27 pass (6 non-centre fail at 1.01) -> PASS
    df_c2_21 = base_df.copy()
    for idx in non_center_indices[:6]:
        df_c2_21.loc[idx, "cagr_gap_pp"] = 1.01
    res_c2_21 = score_grid(df_c2_21)
    assert res_c2_21["verdict"] == "PASS"
    assert res_c2_21["n_c2_pass"] == 21

    # 3. Flip Centre C2 (n_c2_pass = 26 >= 21, but centre fails at 1.01) -> FAIL
    df_center_c2 = base_df.copy()
    df_center_c2.loc[center_idx, "cagr_gap_pp"] = 1.01
    res_center_c2 = score_grid(df_center_c2)
    assert res_center_c2["verdict"] == "FAIL"
    assert res_center_c2["n_c2_pass"] == 26
    assert res_center_c2["c2_plateau"]["passed"] is True
    assert res_center_c2["center_c2"]["passed"] is False
    assert pytest.approx(res_center_c2["center_c2"]["value"], rel=1e-12) == 1.01

    # 4. Flip Centre C3: 1.51 fails; non-centre 5.0 still passes
    df_c3_fail = base_df.copy()
    df_c3_fail.loc[center_idx, "whipsaw_pp"] = 1.51
    res_c3_fail = score_grid(df_c3_fail)
    assert res_c3_fail["verdict"] == "FAIL"
    assert res_c3_fail["center_c3"]["passed"] is False
    assert pytest.approx(res_c3_fail["center_c3"]["value"], rel=1e-12) == 1.51

    df_c3_noncenter = base_df.copy()
    df_c3_noncenter.loc[non_center_indices[0], "whipsaw_pp"] = 5.0
    df_c3_noncenter.loc[non_center_indices[0], "late_fill_max_dd"] = 0.50
    res_c3_noncenter = score_grid(df_c3_noncenter)
    assert res_c3_noncenter["verdict"] == "PASS"

    # 5. Flip Centre C5: late-fill DD 10.01% (0.1001) and 6 bps gap 1.01 pp
    df_c5_lf = base_df.copy()
    df_c5_lf.loc[center_idx, "late_fill_max_dd"] = 0.1001
    res_c5_lf = score_grid(df_c5_lf)
    assert res_c5_lf["verdict"] == "FAIL"
    assert res_c5_lf["center_c5_late_fill_c1"]["passed"] is False
    assert pytest.approx(res_c5_lf["center_c5_late_fill_c1"]["value"], rel=1e-12) == 0.1001
    assert res_c5_lf["center_c5"]["passed"] is False

    df_c5_dc = base_df.copy()
    df_c5_dc.loc[center_idx, "doubled_cost_cagr_gap_pp"] = 1.01
    res_c5_dc = score_grid(df_c5_dc)
    assert res_c5_dc["verdict"] == "FAIL"
    assert res_c5_dc["center_c5_doubled_cost_c2"]["passed"] is False
    assert pytest.approx(res_c5_dc["center_c5_doubled_cost_c2"]["value"], rel=1e-12) == 1.01
    assert res_c5_dc["center_c5"]["passed"] is False

    # 6. Extra diagnostic columns cannot change PASS or FAIL
    df_extra_pass = base_df.copy()
    df_extra_pass["diagnostic_c1a_dd"] = 0.55
    df_extra_pass["deflated_sharpe"] = 0.01
    df_extra_pass["incomplete_flag"] = True
    assert score_grid(df_extra_pass)["verdict"] == "PASS"

    df_extra_fail = df_c1.copy()
    df_extra_fail["diagnostic_rescue"] = "RESCUE"
    df_extra_fail["deflated_sharpe"] = 0.999
    assert score_grid(df_extra_fail)["verdict"] == "FAIL"


def test_scorer_invalid_row_count_missing_centre_or_nan_raises():
    """Verify 26 rows, missing required columns, missing/duplicate centre, NaN/inf,
    and bool/non-numeric cells raise ValueError.
    """
    base_df = _make_all_pass_grid_df()
    center_idx = [
        idx
        for idx, r in base_df.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]

    # 1. 26 rows raises ValueError
    with pytest.raises(ValueError, match="27 rows"):
        score_grid(base_df.iloc[:26])

    # 2. Missing required column raises ValueError
    with pytest.raises(ValueError, match="missing required column"):
        score_grid(base_df.drop(columns=["cagr_gap_pp"]))

    # 3. Missing centre (centre row overwritten with duplicate non-centre triplet) raises ValueError
    df_no_center = base_df.copy()
    df_no_center.loc[center_idx, "target_vol"] = 0.08
    with pytest.raises(ValueError):
        score_grid(df_no_center)

    # 4. Out-of-grid parameter value raises ValueError
    df_bad_grid = base_df.copy()
    df_bad_grid.loc[center_idx, "N"] = 50
    with pytest.raises(ValueError):
        score_grid(df_bad_grid)

    # 5. NaN in base column raises ValueError
    df_nan_base = base_df.copy()
    df_nan_base.loc[0, "max_dd"] = float("nan")
    with pytest.raises(ValueError, match="NaN"):
        score_grid(df_nan_base)

    # 6. NaN or inf in centre C3/C5 cell raises ValueError
    df_nan_center = base_df.copy()
    df_nan_center.loc[center_idx, "whipsaw_pp"] = float("nan")
    with pytest.raises(ValueError, match="NaN"):
        score_grid(df_nan_center)

    df_inf_center = base_df.copy()
    df_inf_center.loc[center_idx, "late_fill_max_dd"] = float("inf")
    with pytest.raises(ValueError, match="Non-finite"):
        score_grid(df_inf_center)

    # 7. Boolean or non-numeric cell in required column raises ValueError
    df_bool = base_df.copy()
    df_bool["max_dd"] = df_bool["max_dd"].astype(object)
    df_bool.loc[0, "max_dd"] = True
    with pytest.raises(ValueError):
        score_grid(df_bool)


def test_incomplete_t6_full_mid_pause_pending_and_fill_delay_2_recovery():
    """Verify DEC-16 is_incomplete_episode on hand-written ledger rows (Amendment 1):
    1. T6 synthetic series (K = 0.08, fill_delay = 1, pause_days = 3, initial_peak = 1.0):
       - Row 0 (2002-08-01): close_equity = 0.90, op_peak = 1.0, op_dd = 0.10 >= 0.08 ->
         trigger fires at close (_opens_until_entry = 1); row has kill_active = False,
         forced_trade = False, days_in_pause = 0.
       - Row 1 (2002-08-02, Pause Day 1): close_equity = 0.90, op_peak = 1.0, op_dd = 0.10;
         row has kill_active = True, forced_trade = True, days_in_pause = 1 (_in_pause = True).
       - Row 2 (2002-08-05, Pause Day 2): close_equity = 0.90, op_peak = 1.0, op_dd = 0.10;
         row has kill_active = True, forced_trade = False, days_in_pause = 2 (_in_pause = True).
       - Row 3 (2002-08-06, Pause Day 3): close_equity = 0.90, op_peak = 1.0, op_dd = 0.10;
         row has kill_active = True, forced_trade = False, days_in_pause = 3 (pause completes
         at close: _in_pause becomes False, operational_peak resets to 0.90).
       - Row 4 (2002-08-07, Resume Day): close_equity = 0.90, op_peak = 0.90, op_dd = 0.0;
         row has kill_active = False, forced_trade = False, days_in_pause = 0.
       Expected flags:
       - Full run (Rows 0..4): False (pause completed and resumed).
       - 4-date run / mid-pause (Rows 0..2, ending on Pause Day 2 < 3): True.
       - 2-date run / pending trigger (Row 0 only, _opens_until_entry = 1 > 0): True.
    2. fill_delay = 2 recovery case (hand-written 2-row ledger, K = 0.08, fill_delay = 2,
       pause_days = 3, initial_peak = 1.0):
       - Row 0 (2002-08-01): close_equity = 0.90, op_peak = 1.0, op_dd = 0.10 >= 0.08 ->
         trigger fires at close (_opens_until_entry = 2); row has kill_active = False,
         forced_trade = False, days_in_pause = 0.
       - Row 1 (2002-08-02, in-flight day): at open _opens_until_entry decrements 2 -> 1
         (still > 0, so kill_active = False, forced_trade = False, days_in_pause = 0);
         at close equity recovers to 0.95 -> op_peak = 1.0, op_dd = (1.0 - 0.95)/1.0 = 0.05 < 0.08.
         Because _opens_until_entry == 1 > 0 at the end of data, forced entry into 100% SHY
         is still pending for the next open outside the data -> expected flag is True.
    """
    t6_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90, 0.90, 0.90, 0.90],
            "kill_active": [False, True, True, True, False],
            "forced_trade": [False, True, False, False, False],
            "operational_peak": [1.0, 1.0, 1.0, 1.0, 0.90],
            "operational_drawdown": [0.10, 0.10, 0.10, 0.10, 0.0],
            "headline_peak": [1.0, 1.0, 1.0, 1.0, 1.0],
            "days_in_pause": [0, 1, 2, 3, 0],
        },
        index=pd.Index(
            ["2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06", "2002-08-07"],
            name="date",
        ),
    )

    # Full run: not flagged
    assert is_incomplete_episode(t6_ledger, K=0.08, fill_delay=1, pause_days=3) is False

    # 4-date run (3 ledger rows, ends on Pause Day 2): mid-pause flagged
    assert (
        is_incomplete_episode(t6_ledger.iloc[:3], K=0.08, fill_delay=1, pause_days=3)
        is True
    )

    # 2-date run (1 ledger row, ends with trigger pending): pending flagged
    assert (
        is_incomplete_episode(t6_ledger.iloc[:1], K=0.08, fill_delay=1, pause_days=3)
        is True
    )

    # fill_delay=2 recovery on in-flight row: drawdown drops to 0.05 < K=0.08 on Row 1,
    # but trigger from Row 0 close is still pending (_opens_until_entry = 1) -> must be flagged
    fd2_recovery_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.95],
            "kill_active": [False, False],
            "forced_trade": [False, False],
            "operational_peak": [1.0, 1.0],
            "operational_drawdown": [0.10, 0.05],
            "headline_peak": [1.0, 1.0],
            "days_in_pause": [0, 0],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    assert (
        is_incomplete_episode(
            fd2_recovery_ledger, K=0.08, fill_delay=2, pause_days=3
        )
        is True
    )


def test_incomplete_replay_mismatch_and_empty_ledger_raise():
    """Verify is_incomplete_episode raises ValueError on a replay mismatch or zero-row ledger.

    Hand derivation of mismatch:
    - Row 0 (2002-08-01): close_equity = 0.90 -> op_dd = 0.10 >= K = 0.08 under fill_delay = 1,
      so Row 1 (2002-08-02) MUST have kill_active = True. Setting Row 1 kill_active = False
      contradicts the policy replay and must raise ValueError.
    """
    bad_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90],
            "kill_active": [False, False],
            "forced_trade": [False, False],
            "operational_peak": [1.0, 1.0],
            "operational_drawdown": [0.10, 0.10],
            "headline_peak": [1.0, 1.0],
            "days_in_pause": [0, 0],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="mismatch"):
        is_incomplete_episode(bad_ledger, K=0.08, fill_delay=1, pause_days=3)

    empty_ledger = pd.DataFrame(columns=["close_equity", "kill_active"])
    with pytest.raises(ValueError, match="non-empty"):
        is_incomplete_episode(empty_ledger, K=0.08, fill_delay=1, pause_days=3)


def test_incomplete_boundary_last_held_pause_day_returns_false():
    """Verify INCOMPLETE boundary when the ledger ends on the pause's final held day
    (days_in_pause == pause_days on the last row).

    ASSUMPTION I2 (pause completed at the last close; only the resume trade lies outside
    the data):
    - K = 0.08, fill_delay = 1, pause_days = 3, initial_peak = 1.0.
    - Row 0 (2002-08-01): close_equity = 0.90, op_peak = 1.0, op_dd = (1.0 - 0.90)/1.0 = 0.10
      >= 0.08 -> trigger fires at close (_opens_until_entry = 1); row has kill_active = False,
      forced_trade = False, days_in_pause = 0.
    - Row 1 (2002-08-02, Pause Day 1): _opens_until_entry 1 -> 0, enters 100% SHY ->
      close_equity = 0.90, kill_active = True, forced_trade = True, days_in_pause = 1.
    - Row 2 (2002-08-05, Pause Day 2): holds 100% SHY -> close_equity = 0.90,
      kill_active = True, forced_trade = False, days_in_pause = 2.
    - Row 3 (2002-08-06, Pause Day 3, final held pause day): holds 100% SHY ->
      close_equity = 0.90, kill_active = True, forced_trade = False, days_in_pause = 3.
      At Row 3 close, days_in_pause (3) >= pause_days (3), so KillSwitchPolicy.on_close
      clears _in_pause = False, _days_in_pause = 0, and resets _operational_peak = 0.90,
      with _opens_until_entry = 0.
    - Expected flag: False.
    """
    boundary_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90, 0.90, 0.90],
            "kill_active": [False, True, True, True],
            "forced_trade": [False, True, False, False],
            "operational_peak": [1.0, 1.0, 1.0, 1.0],
            "operational_drawdown": [0.10, 0.10, 0.10, 0.10],
            "headline_peak": [1.0, 1.0, 1.0, 1.0],
            "days_in_pause": [0, 1, 2, 3],
        },
        index=pd.Index(
            ["2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06"],
            name="date",
        ),
    )
    assert is_incomplete_episode(boundary_ledger, K=0.08, fill_delay=1, pause_days=3) is False


def test_scorer_two_centre_rows_and_missing_centre_exact_messages():
    """Verify ValueError and exact raised messages when variants_df has two centre rows
    or zero centre rows (while keeping row count at 27).

    Exact messages raised by score_grid:
    1. Two centre rows (row 26 overwritten with centre triplet (0.10, 40, 0.08) which
       already appeared at row 13):
       "Duplicate grid variant triplet (0.1, 40, 0.08) at row 26"
    2. Missing centre row (centre row 13 overwritten with target_vol=0.08, duplicating
       triplet (0.08, 40, 0.08) from row 4):
       "Duplicate grid variant triplet (0.08, 40, 0.08) at row 13"
    """
    base_df = _make_all_pass_grid_df()
    center_idx = [
        idx
        for idx, r in base_df.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]

    # Case 1: Two rows with the centre triplet (replace row 26 so row count stays 27)
    df_two_centers = base_df.copy()
    df_two_centers.loc[26, "target_vol"] = 0.10
    df_two_centers.loc[26, "N"] = 40
    df_two_centers.loc[26, "K"] = 0.08
    with pytest.raises(
        ValueError,
        match=r"^Duplicate grid variant triplet \(0\.1, 40, 0\.08\) at row 26$",
    ):
        score_grid(df_two_centers)

    # Case 2: Missing centre row with exact message match
    df_missing_center = base_df.copy()
    df_missing_center.loc[center_idx, "target_vol"] = 0.08
    with pytest.raises(
        ValueError,
        match=r"^Duplicate grid variant triplet \(0\.08, 40, 0\.08\) at row 13$",
    ):
        score_grid(df_missing_center)


def test_scorer_centre_c3_c5_bool_and_text_raise():
    """Verify bool True and a text string in a centre C3/C5 cell each raise ValueError."""
    base_df = _make_all_pass_grid_df()
    center_idx = [
        idx
        for idx, r in base_df.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]

    # Case 1: bool True in centre whipsaw_pp cell
    df_bool_c3 = base_df.copy()
    df_bool_c3["whipsaw_pp"] = df_bool_c3["whipsaw_pp"].astype(object)
    df_bool_c3.loc[center_idx, "whipsaw_pp"] = True
    with pytest.raises(
        ValueError,
        match=r"^Boolean value not allowed in column 'whipsaw_pp' at row 13$",
    ):
        score_grid(df_bool_c3)

    # Case 2: text value in centre late_fill_max_dd cell
    df_text_c5 = base_df.copy()
    df_text_c5["late_fill_max_dd"] = df_text_c5["late_fill_max_dd"].astype(object)
    df_text_c5.loc[center_idx, "late_fill_max_dd"] = "invalid_text"
    with pytest.raises(
        ValueError,
        match=r"^Non-numeric value 'invalid_text' in column 'late_fill_max_dd' at row 13$",
    ):
        score_grid(df_text_c5)


def test_incomplete_actual_t6_synthetic_series_from_test_dec16():
    """Verify is_incomplete_episode on the exact 8-date (7-ledger-row) T6 synthetic series
    from v2/tests/test_dec16_end_of_data.py, hand-derived without running the engine:
    - Dates: pd.bdate_range('2002-07-31', periods=8) -> prior signal date 2002-07-31 plus
      7 active dates 2002-08-01..2002-08-09.
    - Parameters: K = 0.08, fill_delay = 1, pause_days = 3, cost_rate = 0.0, V0 = 1.0,
      target_w = 1.0, SHY = 100.0 flat,
      SPY opens  = [100.0, 100.0, 90.0, 90.0, 90.0, 90.0, 86.4, 86.4],
      SPY closes = [100.0,  90.0, 90.0, 90.0, 90.0, 86.4, 86.4, 86.4].
    - Hand derivation of all 7 ledger rows:
      - Row 0 (2002-08-01): 100% SPY drops 100 -> 90 -> close_equity = 0.90,
        op_peak = 1.0, op_dd = (1.0 - 0.90)/1.0 = 0.10 >= 0.08 (triggers at close,
        _opens_until_entry = 1), headline_peak = 1.0, kill_active = False,
        forced_trade = False, days_in_pause = 0.
      - Row 1 (2002-08-02, Pause Day 1): forced entry to 100% SHY -> close_equity = 0.90,
        op_peak = 1.0, op_dd = 0.10, headline_peak = 1.0, kill_active = True,
        forced_trade = True, days_in_pause = 1.
      - Row 2 (2002-08-05, Pause Day 2): 100% SHY -> close_equity = 0.90, op_peak = 1.0,
        op_dd = 0.10, headline_peak = 1.0, kill_active = True, forced_trade = False,
        days_in_pause = 2.
      - Row 3 (2002-08-06, Pause Day 3): 100% SHY -> close_equity = 0.90, op_peak = 1.0,
        op_dd = 0.10, headline_peak = 1.0, kill_active = True, forced_trade = False,
        days_in_pause = 3 (pause ends at close; _operational_peak resets to 0.90).
      - Row 4 (2002-08-07, Resume Day): re-enters 100% SPY at open 90.0, SPY drops
        90.0 -> 86.4 (-4%) -> close_equity = 0.90 * (86.4 / 90.0) = 0.864,
        op_peak = max(0.90, 0.864) = 0.90, op_dd = (0.90 - 0.864)/0.90 = 0.04 < 0.08
        (no new trigger), headline_peak = 1.0, kill_active = False, forced_trade = False,
        days_in_pause = 0.
      - Row 5 (2002-08-08): 100% SPY flat at 86.4 -> close_equity = 0.864, op_peak = 0.90,
        op_dd = 0.04, headline_peak = 1.0, kill_active = False, forced_trade = False,
        days_in_pause = 0.
      - Row 6 (2002-08-09): 100% SPY flat at 86.4 -> close_equity = 0.864, op_peak = 0.90,
        op_dd = 0.04, headline_peak = 1.0, kill_active = False, forced_trade = False,
        days_in_pause = 0.
    - Hand-derived INCOMPLETE flags:
      - Full run (all 7 ledger rows, 8 dates): False (_in_pause = False, _opens_until_entry = 0).
      - 4-date run (run_s, first 3 ledger rows, ends on Pause Day 2 < 3): True (_in_pause = True).
      - 2-date run (run_t, first 1 ledger row, ends with trigger pending): True (_opens_until_entry = 1).
    """
    t6_exact_full = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90, 0.90, 0.90, 0.864, 0.864, 0.864],
            "kill_active": [False, True, True, True, False, False, False],
            "forced_trade": [False, True, False, False, False, False, False],
            "operational_peak": [1.0, 1.0, 1.0, 1.0, 0.90, 0.90, 0.90],
            "operational_drawdown": [0.10, 0.10, 0.10, 0.10, 0.04, 0.04, 0.04],
            "headline_peak": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0],
            "days_in_pause": [0, 1, 2, 3, 0, 0, 0],
        },
        index=pd.Index(
            [
                "2002-08-01",
                "2002-08-02",
                "2002-08-05",
                "2002-08-06",
                "2002-08-07",
                "2002-08-08",
                "2002-08-09",
            ],
            name="date",
        ),
    )

    assert is_incomplete_episode(t6_exact_full, K=0.08, fill_delay=1, pause_days=3) is False
    assert (
        is_incomplete_episode(t6_exact_full.iloc[:3], K=0.08, fill_delay=1, pause_days=3)
        is True
    )
    assert (
        is_incomplete_episode(t6_exact_full.iloc[:1], K=0.08, fill_delay=1, pause_days=3)
        is True
    )


def test_scorer_c1_epsilon_guard_inside_and_outside():
    """Verify the 1e-12 numerical guard (SCORER_EPS) on C1 max_dd <= MAX_DD_LIMIT + SCORER_EPS
    (kills mutation S9 changing dd <= MAX_DD_LIMIT + SCORER_EPS to dd <= MAX_DD_LIMIT).

    Hand derivation (MAX_DD_LIMIT = 0.10, SCORER_EPS = 1e-12, guard boundary = 0.10 + 1e-12):
    - Case 1a (non-centre inside guard): set row 0 (target_vol=0.08, N=20, K=0.07) max_dd = 0.10 + 5e-13.
      Because 5e-13 < 1e-12, 0.10 + 5e-13 <= 0.10 + 1e-12 holds: n_c1_pass = 27,
      c1_grid['passed'] is True, verdict = 'PASS'. (Under mutation S9: 0.10 + 5e-13 > 0.10
      so n_c1_pass = 26 and verdict = 'FAIL'.)
    - Case 1b (centre inside guard): set both row 0 (non-centre) and row 13 (centre:
      target_vol=0.10, N=40, K=0.08) max_dd = 0.10 + 5e-13.
      Because 0.10 + 5e-13 <= 0.10 + 1e-12 holds for both n_c1_pass and center_c1_pass:
      n_c1_pass = 27, c1_grid['passed'] is True, center_c1['passed'] is True, verdict = 'PASS'.
    - Case 2 (outside guard): set row 0 (non-centre) max_dd = 0.10 + 2e-12.
      Because 2e-12 > 1e-12, 0.10 + 2e-12 > 0.10 + 1e-12 fails the C1 check:
      n_c1_pass = 26, c1_grid['passed'] is False, verdict = 'FAIL'.
    """
    # Case 1a: non-centre variant at 0.10 + 5e-13 (inside 1e-12 guard)
    df_non_center_in = _make_all_pass_grid_df()
    df_non_center_in.loc[0, "max_dd"] = 0.10 + 5e-13
    res_non_center_in = score_grid(df_non_center_in)
    assert res_non_center_in["n_c1_pass"] == 27
    assert res_non_center_in["c1_grid"]["passed"] is True
    assert res_non_center_in["verdict"] == "PASS"

    # Case 1b: non-centre and centre row both at 0.10 + 5e-13 (inside 1e-12 guard)
    df_center_in = _make_all_pass_grid_df()
    center_idx = [
        idx
        for idx, r in df_center_in.iterrows()
        if (r["target_vol"] == 0.10 and r["N"] == 40 and r["K"] == 0.08)
    ][0]
    df_center_in.loc[0, "max_dd"] = 0.10 + 5e-13
    df_center_in.loc[center_idx, "max_dd"] = 0.10 + 5e-13
    res_center_in = score_grid(df_center_in)
    assert res_center_in["n_c1_pass"] == 27
    assert res_center_in["c1_grid"]["passed"] is True
    assert res_center_in["center_c1"]["passed"] is True
    assert res_center_in["verdict"] == "PASS"

    # Case 2: one variant at 0.10 + 2e-12 (outside 1e-12 guard)
    df_outside = _make_all_pass_grid_df()
    df_outside.loc[0, "max_dd"] = 0.10 + 2e-12
    res_outside = score_grid(df_outside)
    assert res_outside["n_c1_pass"] == 26
    assert res_outside["c1_grid"]["passed"] is False
    assert res_outside["verdict"] == "FAIL"


def test_incomplete_kill_active_only_mismatch_raises():
    """Verify is_incomplete_episode raises ValueError when kill_active is the ONLY field
    that disagrees with the fresh KillSwitchPolicy replay (kills mutation I3 removing
    the led_kill_active != bool(open_dec['kill_active']) check).

    Hand derivation (K = 0.08, fill_delay = 1, pause_days = 3, initial_peak = 1.0):
    - Row 0 (2002-08-01):
      Replayed on_open('2002-08-01', 1.0) returns kill_active = False, days_in_pause = 0,
      forced_trade = False.
      close_equity = 0.90 -> replayed on_close('2002-08-01', 0.90, fill_delay=1) computes
      operational_peak = 1.0, operational_drawdown = (1.0 - 0.90) / 1.0 = 0.10 >= 0.08,
      arming _opens_until_entry = 1.
    - Row 1 (2002-08-02):
      Replayed on_open('2002-08-02', 1.0) decrements _opens_until_entry 1 -> 0, enters pause,
      and returns kill_active = True, days_in_pause = 1, forced_trade = True.
      close_equity = 0.90 -> replayed on_close('2002-08-02', 0.90, fill_delay=1) returns
      operational_peak = 1.0, operational_drawdown = 0.10.
      In the ledger below, Row 1 has days_in_pause = 1, forced_trade = True,
      operational_peak = 1.0, and operational_drawdown = 0.10 (all matching the replay),
      and ONLY kill_active = False disagrees with replayed True.
    """
    only_kill_active_bad = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90],
            "kill_active": [False, False],
            "forced_trade": [False, True],
            "operational_peak": [1.0, 1.0],
            "operational_drawdown": [0.10, 0.10],
            "headline_peak": [1.0, 1.0],
            "days_in_pause": [0, 1],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(
        ValueError,
        match=r"^Replay kill_active mismatch on '2002-08-02': ledger=False, replayed=True$",
    ):
        is_incomplete_episode(only_kill_active_bad, K=0.08, fill_delay=1, pause_days=3)


def test_is_incomplete_episode_rejects_unsorted_ledger():
    """Verify is_incomplete_episode raises ValueError when ledger dates are not strictly increasing."""
    unsorted_ledger = pd.DataFrame(
        {
            "close_equity": [1.0, 1.0],
            "kill_active": [False, False],
        },
        index=pd.Index(["2002-08-05", "2002-08-01"], name="date"),
    )
    with pytest.raises(ValueError, match="strictly increasing"):
        is_incomplete_episode(unsorted_ledger, K=0.08, fill_delay=1, pause_days=3)


def test_is_incomplete_episode_rejects_nan_kill_active():
    """Verify is_incomplete_episode raises ValueError when kill_active contains NaN."""
    nan_ka_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90],
            "kill_active": [False, float("nan")],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="kill_active must be bool"):
        is_incomplete_episode(nan_ka_ledger, K=0.08, fill_delay=1, pause_days=3)


def test_is_incomplete_episode_rejects_string_kill_active():
    """Verify is_incomplete_episode raises ValueError when kill_active contains a string."""
    str_ka_ledger = pd.DataFrame(
        {
            "close_equity": [0.90, 0.90],
            "kill_active": [False, "false"],
        },
        index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
    )
    with pytest.raises(ValueError, match="kill_active must be bool"):
        is_incomplete_episode(str_ka_ledger, K=0.08, fill_delay=1, pause_days=3)


def test_is_incomplete_episode_rejects_nan_optional_columns():
    """Verify is_incomplete_episode raises ValueError when a present optional column contains NaN."""
    for opt_col in ("days_in_pause", "forced_trade", "operational_peak", "operational_drawdown"):
        nan_opt_ledger = pd.DataFrame(
            {
                "close_equity": [0.90, 0.90],
                "kill_active": [False, True],
                "days_in_pause": [0, 1],
                "forced_trade": [False, True],
                "operational_peak": [1.0, 1.0],
                "operational_drawdown": [0.10, 0.10],
            },
            index=pd.Index(["2002-08-01", "2002-08-02"], name="date"),
        )
        nan_opt_ledger[opt_col] = nan_opt_ledger[opt_col].astype(object)
        nan_opt_ledger.loc["2002-08-02", opt_col] = float("nan")
        with pytest.raises(ValueError, match="NaN in optional column"):
            is_incomplete_episode(nan_opt_ledger, K=0.08, fill_delay=1, pause_days=3)


