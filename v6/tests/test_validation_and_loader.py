"""100%-synthetic TDD tests for v6/validation.py and v6/data_loader.py."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v6.data_loader import load_basket, load_ticker_csv
from v6.tests.conftest import make_business_dates, make_synthetic_ohlcv
from v6.validation import (
    assert_exact_date_alignment,
    atomic_write_text,
    normalize_price_df,
    require_finite_float,
    require_int,
    sha256_file,
    validate_iso_date_index,
)


def test_require_int_and_float_reject_booleans_and_nan() -> None:
    assert require_int(15, "w", min_val=2) == 15
    assert require_finite_float(0.08, "tv", min_val=0.0, min_exclusive=True) == 0.08
    with pytest.raises(TypeError):
        require_int(True, "w")
    with pytest.raises(TypeError):
        require_finite_float(False, "tv")
    with pytest.raises(ValueError):
        require_finite_float(float("nan"), "tv")
    with pytest.raises(ValueError):
        require_finite_float(float("inf"), "tv")


def test_validate_iso_date_index_and_normalize_price_df_fail_closed() -> None:
    dates = make_business_dates("2020-01-02", 5)
    assert validate_iso_date_index(pd.Index(dates)) == dates
    with pytest.raises(ValueError):
        validate_iso_date_index(pd.Index([dates[0], dates[0], dates[1]]))
    with pytest.raises(ValueError):
        validate_iso_date_index(pd.Index([dates[1], dates[0]]))

    df_bad = make_synthetic_ohlcv(dates, [100.0, 101.0, -5.0, 102.0, 103.0])
    with pytest.raises(ValueError):
        normalize_price_df(df_bad)

    df_bool = make_synthetic_ohlcv(dates, [100.0] * 5)
    df_bool["close"] = True
    with pytest.raises(ValueError):
        normalize_price_df(df_bool)


def test_exact_date_alignment_and_manifest_verified_loader(tmp_path: Path) -> None:
    dates = make_business_dates("2020-01-02", 10)
    df_a = make_synthetic_ohlcv(dates, np.linspace(100.0, 110.0, 10))
    df_b = make_synthetic_ohlcv(dates[:-1], np.linspace(50.0, 55.0, 9))
    with pytest.raises(ValueError):
        assert_exact_date_alignment({"A": df_a, "B": df_b})

    csv_a = tmp_path / "spy_daily_adj.csv"
    csv_b = tmp_path / "bil_daily_adj.csv"
    atomic_write_text(csv_a, df_a.reset_index().to_csv(index=False))
    df_b_full = make_synthetic_ohlcv(dates, np.linspace(100.0, 100.5, 10))
    atomic_write_text(csv_b, df_b_full.reset_index().to_csv(index=False))

    manifest = {
        "schema_version": "1.0",
        "files": {
            csv_a.name: {
                "sha256": sha256_file(csv_a),
                "row_count": 10,
                "first_date": dates[0],
                "last_date": dates[-1],
            },
            csv_b.name: {
                "sha256": sha256_file(csv_b),
                "row_count": 10,
                "first_date": dates[0],
                "last_date": dates[-1],
            },
        },
    }
    m_path = tmp_path / "MANIFEST.json"
    atomic_write_text(m_path, json.dumps(manifest, indent=2))

    basket = load_basket(tmp_path, ("SPY", "BIL"), manifest_path=m_path)
    assert list(basket["SPY"].index) == dates

    # Tamper CSV -> must fail SHA-256 check
    csv_a.write_text(csv_a.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_ticker_csv(csv_a, manifest_path=m_path)
