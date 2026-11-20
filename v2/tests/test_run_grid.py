"""Synthetic end-to-end tests for v2/run_grid.py (Phase 4A — ZERO real CSV reads).

All test inputs are constructed in memory; v2/data/*.csv is never accessed.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

import v2.diagnostics as diagnostics_mod
import v2.run_grid as run_grid_mod
from v2.metrics import cagr_gap_pp, compute_cagr, whipsaw_pp
from v2.run_grid import run_phase2_grid


def _make_ohlcv_df(
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    """Build a valid 6-column adjusted OHLCV DataFrame."""
    highs = [max(o, c) * 1.001 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.999 for o, c in zip(opens, closes)]
    volumes = [1_000_000 for _ in dates]
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


def _build_full_span_synthetic_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Construct compact in-memory SPY adj, SHY adj, and 9-col SHY raw DataFrames
    spanning all three default C4 slices (2002-08-01, 2010-01-01, 2020-01-01) with:
    - 66 warm-up rows prior to 2002-08-01 (min_warmup_returns=60 satisfied)
    - Truncated Episode 1 starting at pre-sample peak 120.0 (2002-07-15) and recovering
      in 2002-08 (Probe (b) coverage)
    - Pre-Slice-2 drawdown (2009-12-15..2009-12-31) recovering on 2010-01-04 exact
      first trading day of Slice 2 (Probe (a) coverage)
    - Distinct SPY episode depths (no <= 1e-9 tie) and monotonic positive SHY adj
      so solve_benchmark converges cleanly for all 27 variants.
    """
    warm_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-05-01", periods=66)]
    assert warm_dates[-1] == "2002-07-31"

    # Mild alternating warm-up returns (~11% annualized vol) with pre-sample peak at index -12
    warm_closes: list[float] = []
    px = 100.0
    for i in range(len(warm_dates)):
        if i < 50:
            px *= 1.007 if (i % 2 == 0) else 0.9935
            warm_closes.append(px)
        elif i < 54:
            # Climb to true pre-sample peak 120.0
            warm_closes.append(105.0 + (i - 50) * 5.0)
        else:
            # Drop from 120.0 into 2002-07-31 close 100.0 (in progress at 2002-08-01)
            frac = (i - 53) / float(len(warm_dates) - 53)
            warm_closes.append(120.0 - 20.0 * frac)
    warm_closes[53] = 120.0
    warm_closes[-1] = 100.0

    # Active period dates across the 3 default C4 slices
    slice1_2002 = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-08-01", periods=15)]
    slice1_mid = [
        "2003-01-02", "2003-02-03", "2003-03-03", "2003-04-01", "2003-05-01",
        "2004-01-02", "2004-06-01", "2005-01-03", "2006-01-03", "2007-01-03",
        "2008-01-02", "2008-03-03", "2008-06-02", "2008-09-02", "2008-10-01",
        "2008-11-03", "2008-12-01", "2009-03-02", "2009-06-01", "2009-09-01",
        "2009-12-01", "2009-12-15", "2009-12-21", "2009-12-31",
    ]
    slice2_dates = [
        "2010-01-04", "2010-02-01", "2010-06-01", "2011-01-03", "2011-08-01",
        "2012-01-03", "2013-01-02", "2014-01-02", "2015-01-02", "2016-01-04",
        "2017-01-03", "2018-01-02", "2018-12-03", "2019-01-02", "2019-06-03",
        "2019-12-31",
    ]
    slice3_dates = [
        "2020-01-02", "2020-02-03", "2020-03-02", "2020-03-23", "2020-04-01",
        "2020-06-01", "2021-01-04", "2022-01-03", "2022-06-01", "2023-01-03",
        "2024-01-02", "2025-01-02", "2026-01-02", "2026-06-01", "2026-11-05",
    ]

    # Map active closes with clear, distinct episode depths:
    # - Truncated Ep1 (2002-07-15 peak 120 -> 2002-08-02 trough 95 -> 2002-08-15 recov 125): 20.83%
    # - Ep2 (2003-01-02 126 -> 2003-03-03 105 -> 2004-01-02 130): 16.67%
    # - Ep3 (2008-01-02 140 -> 2008-11-03 98 -> 2009-09-01 142): 30.00% (deepest)
    # - Pre-Slice-2 recovery (2009-12-15 150 -> 2009-12-21 135 -> 2010-01-04 152): 10.00%
    # - Ep5 (2018-01-02 180 -> 2018-12-03 160 -> 2019-06-03 185): 11.11%
    # - Ep6 (2020-02-03 200 -> 2020-03-23 150 -> 2020-06-01 205): 25.00% (2nd deepest)
    # - Ep7 (2022-01-03 215 -> 2022-06-01 190 -> 2023-01-03 220): 11.63%
    slice1_2002_closes = [
        98.0, 95.0, 97.0, 100.0, 104.0,
        108.0, 112.0, 116.0, 119.0, 119.0,
        125.0, 124.0, 125.5, 125.0, 126.0,
    ]
    slice1_mid_closes = [
        126.0, 115.0, 105.0, 112.0, 120.0,
        130.0, 132.0, 134.0, 136.0, 138.0,
        140.0, 132.0, 124.0, 115.0, 108.0,
        98.0, 110.0, 122.0, 134.0, 142.0,
        145.0, 150.0, 135.0, 141.0,
    ]
    slice2_closes = [
        152.0, 154.0, 156.0, 158.0, 150.0,
        160.0, 164.0, 168.0, 172.0, 174.0,
        177.0, 180.0, 160.0, 172.0, 185.0,
        192.0,
    ]
    slice3_closes = [
        196.0, 200.0, 180.0, 150.0, 175.0,
        205.0, 210.0, 215.0, 190.0, 220.0,
        225.0, 230.0, 235.0, 240.0, 245.0,
    ]

    all_dates = warm_dates + slice1_2002 + slice1_mid + slice2_dates + slice3_dates
    all_spy_closes = warm_closes + slice1_2002_closes + slice1_mid_closes + slice2_closes + slice3_closes
    # Slight open offset from prior close so overnight & intraday both occur cleanly
    all_spy_opens = [all_spy_closes[0]] + [
        0.5 * (all_spy_closes[i - 1] + all_spy_closes[i]) for i in range(1, len(all_spy_closes))
    ]
    spy_adj_df = _make_ohlcv_df(all_dates, all_spy_opens, all_spy_closes)

    # SHY adj grows +0.0005 (+5 bps) per row (DD=0 for 100% SHY); SHY raw stays flat at 100.0
    n_total = len(all_dates)
    shy_adj_closes = [100.0 * (1.0005 ** i) for i in range(n_total)]
    shy_adj_opens = [100.0] + [100.0 * (1.0005 ** (i - 0.5)) for i in range(1, n_total)]
    shy_adj_df = _make_ohlcv_df(all_dates, shy_adj_opens, shy_adj_closes)

    shy_raw_6 = _make_ohlcv_df(all_dates, [100.0] * n_total, [100.0] * n_total)
    shy_raw_9 = shy_raw_6.copy()
    shy_raw_9["adj_close"] = shy_adj_closes
    shy_raw_9["dividends"] = 0.0
    shy_raw_9["stock_splits"] = 0.0
    shy_raw_df = shy_raw_9[
        ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits"]
    ]
    return spy_adj_df, shy_adj_df, shy_raw_df


def test_run_phase2_grid_end_to_end_r1_dec1_dec4_dec16_probes_and_outputs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    """End-to-end synthetic test of v2/run_grid.py covering:
    - R-1: fresh KillSwitchPolicy per run (27 base + 2 centre stress + 3 Diagnostic C1b + 1 Diagnostic C2 replay + 27 Diagnostic C3 = 60 unique instances)
    - DEC-1 Reading A: centre has finite whipsaw/stress; 26 non-centre rows have NaN
    - DEC-4: stress runs compare against centre's fixed base-run benchmark CAGR
    - DEC-16: is_incomplete flags on all kill-switch runs
    - Probes (a) and (b) across default C4 slices (2002-08-01, 2010-01-01, 2020-01-01)
    - JSON & Markdown output persistence when output_dir is specified.
    """
    spy_adj_df, shy_adj_df, shy_raw_df = _build_full_span_synthetic_frames()

    created_policies: list[object] = []
    orig_factory = diagnostics_mod.make_kill_switch_policy

    def _spy_factory(k: float, pause_days: int = 21, initial_peak: float = 1.0):
        pol = orig_factory(k, pause_days=pause_days, initial_peak=initial_peak)
        created_policies.append(pol)
        return pol

    monkeypatch.setattr(diagnostics_mod, "make_kill_switch_policy", _spy_factory)
    monkeypatch.setattr(run_grid_mod, "make_kill_switch_policy", _spy_factory)

    res = run_phase2_grid(
        spy_adj_df=spy_adj_df,
        shy_adj_df=shy_adj_df,
        shy_raw_df=shy_raw_df,
        output_dir=tmp_path,
    )

    # R-1: 27 base + 2 centre stress + 3 Diagnostic C1b + 1 Diagnostic C2 replay + 27 Diagnostic C3 = 60 distinct policy instances
    assert len(created_policies) == 60
    assert len({id(p) for p in created_policies}) == 60

    variants_df = res["variants_df"]
    assert len(variants_df) == 27
    assert res["verdict"]["verdict"] in ("PASS", "FAIL")

    # DEC-1 Reading A: centre vs 26 non-centre rows
    center_rows = variants_df[variants_df["is_center"]]
    non_center_rows = variants_df[~variants_df["is_center"]]
    assert len(center_rows) == 1
    assert len(non_center_rows) == 26

    center_row = center_rows.iloc[0]
    for col in (
        "whipsaw_pp",
        "late_fill_max_dd",
        "late_fill_cagr_gap_pp",
        "doubled_cost_max_dd",
        "doubled_cost_cagr_gap_pp",
    ):
        assert math.isfinite(float(center_row[col]))
        assert non_center_rows[col].isna().all()

    assert isinstance(bool(center_row["late_fill_is_incomplete"]), bool)
    assert isinstance(bool(center_row["doubled_cost_is_incomplete"]), bool)
    assert non_center_rows["late_fill_is_incomplete"].isna().all()
    assert non_center_rows["doubled_cost_is_incomplete"].isna().all()

    # DEC-16 on all 27 base rows
    assert variants_df["is_incomplete"].map(lambda v: isinstance(v, (bool, np.bool_))).all()

    # DEC-4: stress runs reuse fixed centre base-run benchmark CAGR
    fixed_bench_cagr = float(res["center_bench"]["cagr"])
    lf_cagr = compute_cagr(res["center_late_fill_ledger"], initial_equity=1.0)
    dc_cagr = compute_cagr(res["center_doubled_cost_ledger"], initial_equity=1.0)
    assert pytest.approx(float(center_row["late_fill_cagr_gap_pp"]), abs=1e-12) == cagr_gap_pp(
        fixed_bench_cagr, lf_cagr
    )
    assert pytest.approx(float(center_row["doubled_cost_cagr_gap_pp"]), abs=1e-12) == cagr_gap_pp(
        fixed_bench_cagr, dc_cagr
    )

    # Criterion 3 whipsaw matches C1a (0.10, 40) vs centre
    no_ks_cagr = compute_cagr(res["center_no_ks_ledger"], initial_equity=1.0)
    ks_cagr = compute_cagr(res["center_ledger"], initial_equity=1.0)
    assert pytest.approx(float(center_row["whipsaw_pp"]), abs=1e-12) == whipsaw_pp(
        no_ks_cagr, ks_cagr
    )

    # Probe (a): Slice 2 (2010-01-01) starts on 2010-01-04 where pre-slice DD recovers same day
    probe_a = res["probes"]["probe_a"]
    assert probe_a["any_same_day_recovery"] is True
    by_slice = {s["slice_start"]: s for s in probe_a["slices"]}
    assert by_slice["2002-08-01"]["has_same_day_recovery"] is False
    assert by_slice["2010-01-01"]["first_trading_date"] == "2010-01-04"
    assert by_slice["2010-01-01"]["has_same_day_recovery"] is True
    assert by_slice["2020-01-01"]["has_same_day_recovery"] is False

    # Probe (b): Truncated episode from 2002-07-15..2002-08-15 logged with exact day counts
    probe_b = res["probes"]["probe_b"]
    assert len(probe_b) == 1
    assert probe_b[0]["start_date"] == "2002-07-15"
    assert probe_b[0]["end_date"] == "2002-08-15"
    # Active window is 2002-08-01..2002-08-15 (11 weekdays)
    assert probe_b[0]["active_trading_days"] == 11
    assert probe_b[0]["full_episode_trading_days"] > 11

    # C4 covers all 3 slices & C5 covers M=(27, 39, 68)
    assert len(res["diagnostics"]["c4"]["slices"]) == 3
    assert res["diagnostics"]["c5"]["trial_counts"] == [27, 39, 68]

    # Output artifacts written cleanly to tmp_path
    json_file = tmp_path / "phase2_grid_metrics.json"
    md_file = tmp_path / "phase2_baseline_report.md"
    assert json_file.exists() and md_file.exists()
    with open(json_file, "r", encoding="utf-8") as fh:
        loaded_json = json.load(fh)
    assert loaded_json["verdict"]["verdict"] == res["verdict"]["verdict"]
    md_text = md_file.read_text(encoding="utf-8")
    assert "Table 1" in md_text
    assert "Table 2" in md_text
    assert "Diagnostic C7" in md_text


def test_episode_depth_tie_tripwire_rank3_vs_rank4():
    """Verify the 1e-9 Episode-Depth Tie Tripwire catches a tie between Rank 3 and Rank 4
    episodes (after full extraction with top_k=len(spy_adj)) and raises RuntimeError.

    Hand-derived episode depths:
    - Ep 1: 100 -> 60 -> 100 => depth = 0.40 (Rank 1)
    - Ep 2: 100 -> 70 -> 100 => depth = 0.30 (Rank 2)
    - Ep 3: 100 -> 80 - 5e-8 -> 100 => depth = 0.20 + 5e-10 (Rank 3)
    - Ep 4: 100 -> 80 -> 100 => depth = 0.20 (Rank 4)
    - |depth_3 - depth_4| = 5e-10 <= 1e-9 -> emits TRIPWIRE_EPISODE_DEPTH_TIE.
    """
    warm_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-05-01", periods=66)]
    active_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2002-08-01", periods=15)]
    all_dates = warm_dates + active_dates

    warm_closes = [100.0] * len(warm_dates)
    active_closes = [
        100.0, 60.0, 100.0,                  # Ep 1: depth 0.40
        100.0, 70.0, 100.0,                  # Ep 2: depth 0.30
        100.0, 80.0 - 5e-8, 100.0,           # Ep 3: depth 0.20 + 5e-10
        100.0, 80.0, 100.0,                  # Ep 4: depth 0.20
        101.0, 102.0, 103.0,
    ]
    all_closes = warm_closes + active_closes
    spy_adj_df = _make_ohlcv_df(all_dates, all_closes, all_closes)
    shy_adj_df = _make_ohlcv_df(all_dates, [100.0] * len(all_dates), [100.0] * len(all_dates))
    shy_raw_df = shy_adj_df.copy()

    with pytest.raises(RuntimeError, match="TRIPWIRE_EPISODE_DEPTH_TIE"):
        run_phase2_grid(
            spy_adj_df=spy_adj_df,
            shy_adj_df=shy_adj_df,
            shy_raw_df=shy_raw_df,
            c4_slices=(("2002-08-01", "2002-08-21"),),
            output_dir=None,
        )
