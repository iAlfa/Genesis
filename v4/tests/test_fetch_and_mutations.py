"""Synthetic tests for v4/fetch_daily.py validation & targeted mutation proofs (SPEC 7.2)."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pandas as pd
import pytest

from v4.fetch_daily import _normalize_yfinance_frames, _validate_and_truncate_frames


def test_fetch_daily_validator_truncates_and_rejects_bad_frames() -> None:
    """_validate_and_truncate_frames enforces exact locked end_date, finiteness, and alignment."""
    dates = ["2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]
    raw = pd.DataFrame(
        {
            "date": dates,
            "open": [100.0, 101.0, 102.0, 103.0],
            "high": [101.0, 102.0, 103.0, 104.0],
            "low": [99.0, 100.0, 101.0, 102.0],
            "close": [100.5, 101.5, 102.5, 103.5],
            "adj_close": [100.5, 101.5, 102.5, 103.5],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "dividends": [0.0, 0.0, 0.0, 0.0],
            "stock_splits": [0.0, 0.0, 0.0, 0.0],
        }
    )
    adj = raw[["date", "open", "high", "low", "close", "volume"]].copy()

    r_out, a_out = _validate_and_truncate_frames(raw, adj, "TLT", end_date="2026-11-05")
    assert list(r_out["date"]) == ["2026-11-03", "2026-11-04", "2026-11-05"]
    assert list(a_out["date"]) == ["2026-11-03", "2026-11-04", "2026-11-05"]

    with pytest.raises(ValueError, match="end_date"):
        _validate_and_truncate_frames(raw.iloc[:2], adj.iloc[:2], "TLT", end_date="2026-11-05")

    dup_raw = pd.concat([raw.iloc[:3], raw.iloc[2:3]], ignore_index=True)
    dup_adj = pd.concat([adj.iloc[:3], adj.iloc[2:3]], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        _validate_and_truncate_frames(dup_raw, dup_adj, "TLT", end_date="2026-11-05")

    neg_adj = adj.copy()
    neg_adj.loc[1, "close"] = 0.0
    with pytest.raises(ValueError, match="positive"):
        _validate_and_truncate_frames(raw, neg_adj, "TLT", end_date="2026-11-05")

    tz_idx = pd.to_datetime(dates).tz_localize("America/New_York")
    yf_raw = pd.DataFrame(
        {
            "Open": [100.0, 101.0, 102.0, 103.0],
            "High": [101.0, 102.0, 103.0, 104.0],
            "Low": [99.0, 100.0, 101.0, 102.0],
            "Close": [100.5, 101.5, 102.5, 103.5],
            "Adj Close": [100.5, 101.5, 102.5, 103.5],
            "Volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "Dividends": [0.0, 0.0, 0.0, 0.0],
            "Stock Splits": [0.0, 0.0, 0.0, 0.0],
        },
        index=tz_idx,
    )
    yf_adj = yf_raw[["Open", "High", "Low", "Close", "Volume"]].copy()
    nr, na = _normalize_yfinance_frames(yf_raw, yf_adj, "GLD", end_date="2026-11-05")
    assert len(nr) == 3 and len(na) == 3


@pytest.mark.parametrize(
    "mutant_id,rel_file,target,replacement",
    [
        (
            "M1_lookahead_signal_idx",
            "portfolio_engine.py",
            "sig_idx = d_idx - fill_delay",
            "sig_idx = d_idx",
        ),
        (
            "M2_renormalize_active_weights",
            "trend_signal.py",
            "cash_w = 1.0 - risky_w.sum(axis=1)",
            "risky_w = risky_w / np.where(risky_w.sum(axis=1, keepdims=True) > 0, risky_w.sum(axis=1, keepdims=True), 1.0); cash_w = 1.0 - risky_w.sum(axis=1)",
        ),
        (
            "M3_drop_cash_from_traded_notional",
            "portfolio_engine.py",
            "t_notional = float(pre_eq * np.abs(w_target - drift_w).sum())",
            "t_notional = float(pre_eq * np.abs(w_target[:-1] - drift_w[:-1]).sum())",
        ),
        (
            "M4_day1_double_rebalance_month",
            "portfolio_engine.py",
            "last_rebalance_month = curr_ym\n        else:",
            "last_rebalance_month = ''\n        else:",
        ),
        (
            "M5_disable_zero_vol_guard",
            "trend_signal.py",
            "if not np.isfinite(v_valid).all() or (v_valid <= MIN_VALID_RMS_VOL).any():",
            "if False:",
        ),
        (
            "M6_disable_sha256_check",
            "data_loader.py",
            "if actual_sha != expected_sha:",
            "if False:",
        ),
    ],
)
def test_targeted_mutation_proofs_are_killed(
    tmp_path: Path,
    mutant_id: str,
    rel_file: str,
    target: str,
    replacement: str,
) -> None:
    """SPEC 7.2(5): Inject each critical bug into an isolated temp copy and prove tests kill it."""
    src_v4 = Path(__file__).resolve().parent.parent
    dst_root = tmp_path / mutant_id
    dst_v4 = dst_root / "v4"
    shutil.copytree(
        src_v4,
        dst_v4,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "data", "results", "shadow"),
    )

    mut_file = dst_v4 / rel_file
    text = mut_file.read_text(encoding="utf-8")
    assert target in text, f"Mutation target not found in {rel_file} for {mutant_id}"
    mut_file.write_text(text.replace(target, replacement, 1), encoding="utf-8")

    # Run only the fast Layer 1 test file inside the isolated temp workspace
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            str(dst_v4 / "tests" / "test_signal_and_engine.py"),
        ],
        cwd=str(dst_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0, f"Mutant {mutant_id} SURVIVED test_signal_and_engine.py!"
