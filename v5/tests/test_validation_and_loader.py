"""TDD unit tests for v5 validation, strict manifest integrity, and CSV loading."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v5.data_loader import load_basket, load_ticker_csv
from v5.tests.conftest import make_business_dates, make_synthetic_ohlcv
from v5.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    validate_iso_date_index,
)


def test_require_int_and_float_reject_booleans_and_nan() -> None:
    with pytest.raises(TypeError):
        require_int(True, "window")
    with pytest.raises(TypeError):
        require_finite_float(False, "target_vol")
    with pytest.raises(ValueError):
        require_finite_float(float("nan"), "target_vol")
    with pytest.raises(ValueError):
        require_finite_float(-0.01, "target_vol", min_val=0.0)


def test_validate_iso_date_index_rejects_duplicates_and_non_monotonic() -> None:
    with pytest.raises(ValueError):
        validate_iso_date_index(pd.Index(["2020-01-02", "2020-01-02"]), "test")
    with pytest.raises(ValueError):
        validate_iso_date_index(pd.Index(["2020-01-03", "2020-01-02"]), "test")
    with pytest.raises(ValueError):
        validate_iso_date_index(pd.Index(["01/02/2020"]), "test")


def test_normalize_price_df_rejects_bool_column_and_non_positive_prices() -> None:
    dates = ["2020-01-02", "2020-01-03"]
    bad_bool = pd.DataFrame({"open": [True, False], "close": [10.0, 11.0]}, index=dates)
    with pytest.raises(ValueError):
        normalize_price_df(bad_bool, "bad_bool")

    bad_neg = pd.DataFrame({"open": [10.0, 0.0], "close": [10.0, 11.0]}, index=dates)
    with pytest.raises(ValueError):
        normalize_price_df(bad_neg, "bad_neg")


def test_exact_date_alignment_fails_on_single_date_mismatch() -> None:
    d1 = ["2020-01-02", "2020-01-03"]
    d2 = ["2020-01-02", "2020-01-06"]
    df1 = make_synthetic_ohlcv(d1, [100.0, 101.0])
    df2 = make_synthetic_ohlcv(d2, [100.0, 101.0])
    with pytest.raises(ValueError, match="align"):
        assert_exact_date_alignment({"SPY": df1, "IEF": df2})


def _write_synthetic_manifest_dir(base_dir: Path, tickers: list[str], n_days: int = 10) -> dict:
    dates = make_business_dates("2020-01-02", n_days)
    files_meta: dict[str, dict] = {}
    for t in tickers:
        fname = f"{t.lower()}_daily_adj.csv"
        df = make_synthetic_ohlcv(dates, np.linspace(100.0, 105.0, n_days))
        fpath = base_dir / fname
        df.to_csv(fpath, index=True, index_label="date")
        sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        files_meta[fname] = {
            "sha256": sha,
            "row_count": n_days,
            "first_date": dates[0],
            "last_date": dates[-1],
        }
    manifest = {"schema_version": "1.0", "files": files_meta}
    (base_dir / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def test_load_ticker_csv_verifies_sha256_and_row_count(tmp_path: Path) -> None:
    _write_synthetic_manifest_dir(tmp_path, ["SPY", "IEF", "GLD", "BIL"], n_days=12)
    df = load_ticker_csv(tmp_path / "spy_daily_adj.csv", manifest_path=tmp_path / "MANIFEST.json")
    assert len(df) == 12

    # Unlisted filename must fail closed
    unlisted = tmp_path / "extra_daily_adj.csv"
    df.to_csv(unlisted, index=True, index_label="date")
    with pytest.raises(ValueError, match="not listed"):
        load_ticker_csv(unlisted, manifest_path=tmp_path / "MANIFEST.json")

    # 1-byte tamper must fail SHA-256 verification
    spy_path = tmp_path / "spy_daily_adj.csv"
    spy_path.write_text(spy_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        load_ticker_csv(spy_path, manifest_path=tmp_path / "MANIFEST.json")


def test_load_basket_enforces_exact_alignment(tmp_path: Path) -> None:
    _write_synthetic_manifest_dir(tmp_path, ["SPY", "IEF", "GLD", "BIL"], n_days=10)
    frames = load_basket(tmp_path, tickers=("SPY", "IEF", "GLD", "BIL"))
    assert set(frames.keys()) == {"SPY", "IEF", "GLD", "BIL"}
    assert all(len(v) == 10 for v in frames.values())
