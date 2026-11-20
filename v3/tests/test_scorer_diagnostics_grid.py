"""Synthetic unit tests for v3/scorer.py, v3/diagnostics.py, v3/data_loader.py, and v3/run_grid.py."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v3.data_loader import compute_sha256, load_aligned_pair, verify_manifest_hashes
from v3.diagnostics import (
    compute_cer_comparison,
    compute_deflated_sharpe_ratio,
    compute_diagnostic_d1_series_suite,
    compute_implied_independent_trials,
    compute_jobson_korkie_memmel_test,
)
from v3.generate_integrity_report import check_adjusted_open_consistency
from v3.run_grid import run_v3_grid
from v3.scorer import (
    CENTER_N,
    CENTER_TARGET_VOL,
    GRID_NS,
    GRID_TARGET_VOLS,
    score_etf_grid,
    score_v3_all_etfs,
)
from v3.tests.conftest import make_synthetic_ohlc


def _make_grid_df(
    center_dd: float = 0.15,
    center_gap: float = -0.5,
    n_gap_fail: int = 0,
    lf_dd: float = 0.15,
    lf_gap: float = -0.4,
    dc_dd: float = 0.15,
    dc_gap: float = -0.3,
) -> pd.DataFrame:
    rows = []
    fails_left = n_gap_fail
    for tv in GRID_TARGET_VOLS:
        for n_val in GRID_NS:
            is_c = math.isclose(tv, CENTER_TARGET_VOL) and n_val == CENTER_N
            if is_c:
                dd = center_dd
                gap = center_gap
            else:
                dd = 0.22 if tv == 0.10 else 0.14  # Non-centre 10% row > 0.18 must NOT fail C1!
                if fails_left > 0:
                    gap = 1.5
                    fails_left -= 1
                else:
                    gap = 0.2
            rows.append(
                {
                    "target_vol": tv,
                    "N": n_val,
                    "max_dd": dd,
                    "cagr_gap_pp": gap,
                    "late_fill_max_dd": lf_dd if is_c else float("nan"),
                    "late_fill_cagr_gap_pp": lf_gap if is_c else float("nan"),
                    "doubled_cost_max_dd": dc_dd if is_c else float("nan"),
                    "doubled_cost_cagr_gap_pp": dc_gap if is_c else float("nan"),
                }
            )
    return pd.DataFrame(rows)


def test_scorer_passes_when_10pct_row_exceeds_dd_cap_and_fails_on_single_etf_breach() -> None:
    """SPEC Section 4: C1 checks centre + stress only; plateau checks >=7/9 on C2."""
    spy_res = score_etf_grid("SPY", _make_grid_df(center_dd=0.18, n_gap_fail=2), "CLEAR")
    efa_res = score_etf_grid("EFA", _make_grid_df(center_dd=0.20, n_gap_fail=2), "CLEAR")
    iwm_res = score_etf_grid("IWM", _make_grid_df(center_dd=0.20, n_gap_fail=0), "CLEAR")
    assert spy_res["outcome"] == "PASS"
    assert efa_res["outcome"] == "PASS"
    assert iwm_res["outcome"] == "PASS"

    global_pass = score_v3_all_etfs({"SPY": spy_res, "EFA": efa_res, "IWM": iwm_res})
    assert global_pass["outcome"] == "PASS"
    assert global_pass["verdict"] == "DEPLOY TO PAPER TRADING"

    # Plateau drop to 6/9 (n_gap_fail=3) on EFA causes global FAIL
    efa_fail = score_etf_grid("EFA", _make_grid_df(center_dd=0.18, n_gap_fail=3), "CLEAR")
    assert efa_fail["outcome"] == "FAIL"
    global_fail = score_v3_all_etfs({"SPY": spy_res, "EFA": efa_fail, "IWM": iwm_res})
    assert global_fail["outcome"] == "FAIL"
    assert global_fail["verdict"] == "REJECT"

    # Triggered tie tripwire causes FAIL even if metrics pass
    spy_trip = score_etf_grid("SPY", _make_grid_df(center_dd=0.12), "TRIGGERED")
    assert spy_trip["outcome"] == "FAIL"


def test_dsr_reproduces_bailey_lopez_de_prado_2014_page99_exact() -> None:
    """Exact reproduction of Bailey & Lopez de Prado (2014) p. 99 Numerical Example."""
    sr_daily = 2.5 / math.sqrt(250.0)
    v_daily = 0.5 / 250.0

    r100 = compute_deflated_sharpe_ratio(sr_daily, v_daily, 1250, -3.0, 10.0, 100.0)
    assert math.isclose(r100["sr_0_daily"], 0.113172, abs_tol=1e-4)
    assert math.isclose(r100["dsr"], 0.9004, abs_tol=1e-4)

    r46 = compute_deflated_sharpe_ratio(sr_daily, v_daily, 1250, -3.0, 10.0, 46.0)
    assert math.isclose(r46["dsr"], 0.9505, abs_tol=1e-4)

    r88_norm = compute_deflated_sharpe_ratio(sr_daily, v_daily, 1250, 0.0, 3.0, 88.0)
    assert math.isclose(r88_norm["dsr"], 0.9505, abs_tol=1e-4)

    # v_sr <= 0 must raise (prevents silent collapse to single-trial PSR)
    with pytest.raises(ValueError, match="v_sr"):
        compute_deflated_sharpe_ratio(sr_daily, 0.0, 1250, 0.0, 3.0, 10.0)

    # n_eff <= 2.0 falls back cleanly to single-trial PSR(0) with small_n_fallback=True
    r_small = compute_deflated_sharpe_ratio(sr_daily, v_daily, 1250, 0.0, 3.0, 1.5)
    assert r_small["small_n_fallback"] is True
    assert r_small["sr_0_daily"] == 0.0


def test_implied_independent_trials_and_variance_floor_detection() -> None:
    rng = np.random.default_rng(42)
    base = rng.normal(0.0005, 0.01, size=500)
    # 5 nearly identical copies -> rho_hat near 1.0 -> N_hat near 1.0, collapsed empirical v_sr
    near_copies = [base + rng.normal(0.0, 1e-4, size=500) for _ in range(5)]
    indep = compute_implied_independent_trials(near_copies)
    assert indep["rho_hat"] > 0.99
    assert indep["n_hat"] < 1.1
    assert indep["well_conditioned"] is True

    suite = compute_diagnostic_d1_series_suite(near_copies[0], near_copies, trial_counts=(9, 27))
    assert suite["empirical_variance_collapsed_below_floor"] is True
    assert math.isclose(suite["v_floor_daily"], 1.0 / 499.0, rel_tol=1e-12)
    assert suite["tiers"]["sampling_floor_1_over_Tm1"]["v_daily"] >= suite["v_floor_daily"]


def test_jobson_korkie_memmel_and_cer_edge_cases() -> None:
    rng = np.random.default_rng(7)
    base = rng.normal(0.0, 0.01, size=1000)
    ra = base - float(np.mean(base)) + 0.0020  # exact mean 0.0020
    noise = rng.normal(0.0, 0.01, size=1000)
    rb = noise - float(np.mean(noise)) + 0.0002  # exact mean 0.0002

    # Identical series must yield z=0, p=1 without division by zero
    same = compute_jobson_korkie_memmel_test(ra, ra)
    assert same["z_stat"] == 0.0
    assert same["p_value"] == 1.0

    # Exact closed-form check against Memmel (2003)
    diff = compute_jobson_korkie_memmel_test(ra, rb)
    sr_a = float(np.mean(ra) / np.std(ra, ddof=1))
    sr_b = float(np.mean(rb) / np.std(rb, ddof=1))
    rho = float(np.corrcoef(ra, rb)[0, 1])
    expected_theta = (1.0 / 1000.0) * (
        2.0 * (1.0 - rho) + 0.5 * (sr_a ** 2 + sr_b ** 2 - 2.0 * sr_a * sr_b * (rho ** 2))
    )
    expected_z = (sr_a - sr_b) / math.sqrt(expected_theta)
    assert math.isclose(diff["z_stat"], expected_z, rel_tol=1e-12)
    assert diff["delta_sr_ann"] > 0.0
    assert diff["p_value"] < 0.01

    cer = compute_cer_comparison(ra, rb, gammas=(2.0, 5.0, 10.0))
    assert set(cer.keys()) == {"gamma_2", "gamma_5", "gamma_10"}
    assert cer["gamma_2"]["delta_cer_ann"] > 0.0


def test_data_loader_manifest_verification_and_adjusted_open_check(tmp_path: Path) -> None:
    df_eq = make_synthetic_ohlc([0.002, -0.001] * 40, start_date="2002-04-01")
    df_shy = make_synthetic_ohlc([0.0001] * 80, start_date="2002-04-01")
    eq_path = tmp_path / "spy_daily_adj.csv"
    shy_path = tmp_path / "shy_daily_adj.csv"
    df_eq.to_csv(eq_path, index=False)
    df_shy.to_csv(shy_path, index=False)

    manifest = {
        "files": {
            "spy_daily_adj.csv": {"row_count": len(df_eq), "sha256": compute_sha256(eq_path)},
            "shy_daily_adj.csv": {"row_count": len(df_shy), "sha256": compute_sha256(shy_path)},
        }
    }
    (tmp_path / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")

    verify_manifest_hashes(tmp_path)
    aligned = load_aligned_pair(
        "SPY", data_dir=tmp_path, start_month="2002-07", min_warmup_returns=60, max_fill_delay=2
    )
    assert aligned["warmup_row_count"] >= 62

    # Tampering with a file triggers SHA-256 mismatch
    eq_path.write_text(eq_path.read_text() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_manifest_hashes(tmp_path)

    # Adjusted-open consistency check
    raw_df = df_eq.copy()
    raw_df["open"] = df_eq["open"] * 1.25
    raw_df["close"] = df_eq["close"] * 1.25
    chk = check_adjusted_open_consistency(raw_df, df_eq)
    assert chk["passed"] is True
    assert chk["max_rel_error"] < 1e-12


def test_end_to_end_synthetic_run_v3_grid_never_touches_disk(tmp_path: Path) -> None:
    """Smoke-test full multi-ETF runner + diagnostics + Markdown report on pure synthetic data."""
    rng = np.random.default_rng(123)
    n_rets = 260  # ~1 year of business days (enough for 62 warmup + 198 trading days)

    def _gen_etf(vol_scale: float) -> pd.DataFrame:
        r = rng.normal(0.0004, vol_scale, size=n_rets)
        # Inject a small controlled crash around day 140..155
        r[140:152] = -0.015
        return make_synthetic_ohlc(r, start_date="2002-04-01")

    shy_df = make_synthetic_ohlc(np.full(n_rets, 0.0001), start_date="2002-04-01")
    synth = {
        "SPY": _gen_etf(0.008),
        "EFA": _gen_etf(0.010),
        "IWM": _gen_etf(0.012),
        "SHY": shy_df,
        "SHY_RAW": make_synthetic_ohlc(np.full(n_rets, 0.00002), start_date="2002-04-01"),
    }

    start_d = str(shy_df["date"].iloc[70])
    mid_d = str(shy_df["date"].iloc[150])
    end_d = str(shy_df["date"].iloc[-1])

    out_dir = tmp_path / "results"
    result = run_v3_grid(
        results_dir=out_dir,
        ledger_path=None,
        start_date=start_d,
        in_memory_data=synth,
        subperiod_slices=((start_d, mid_d), (mid_d, end_d)),
        crisis_windows={"ex_synth_crash": (str(shy_df["date"].iloc[135]), str(shy_df["date"].iloc[155]))},
    )

    assert result["global_verdict"]["outcome"] in ("PASS", "FAIL")
    assert set(result["etfs"].keys()) == {"SPY", "EFA", "IWM"}
    assert len(result["etfs"]["SPY"]["variants"]) == 9
    assert result["etfs"]["SPY"]["diagnostics"]["d5_ablations"]["spy_v2_demeaned_std_bridge"] is not None
    assert result["etfs"]["EFA"]["diagnostics"]["d5_ablations"]["spy_v2_demeaned_std_bridge"] is None
    assert (out_dir / "v3_grid_metrics.json").exists()
    assert (out_dir / "v3_baseline_report.md").exists()
    assert "Genesis v3 — Frozen Gate 2 Multi-ETF Backtest Report" in result["report_markdown"]
