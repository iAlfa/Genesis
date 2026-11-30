"""100%-synthetic TDD tests for Genesis v7 validation and manifest-verified loader."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from v7.data_loader import load_basket, load_ticker_csv
from v7.tests.conftest import make_business_dates, make_synthetic_ohlcv
from v7.validation import (
    assert_exact_date_alignment,
    normalize_price_df,
    require_finite_float,
    require_int,
    sha256_file,
    validate_pillar_weights,
)


def test_require_int_float_and_pillar_weights_fail_closed() -> None:
    assert require_int(5, "x", min_val=1) == 5
    with pytest.raises(TypeError):
        require_int(True, "x")
    with pytest.raises(ValueError):
        require_int(0, "x", min_val=1)

    assert require_finite_float(0.08, "v", min_val=0.0, max_val=1.0) == pytest.approx(0.08)
    with pytest.raises(TypeError):
        require_finite_float(False, "v")
    with pytest.raises(ValueError):
        require_finite_float(float("nan"), "v")
    with pytest.raises(ValueError):
        require_finite_float(float("inf"), "v")

    w = validate_pillar_weights({"A": 0.5, "B": 0.5})
    assert sum(w.values()) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        validate_pillar_weights({"A": 0.6, "B": 0.6})
    with pytest.raises(ValueError):
        validate_pillar_weights({"A": 1.0, "B": 0.0})


def test_normalize_alignment_and_manifest_loader(tmp_path: Path) -> None:
    dates = make_business_dates("2020-01-02", 20)
    df = make_synthetic_ohlcv(dates, np.linspace(100.0, 105.0, 20))

    bad = df.copy()
    bad.iloc[3, 0] = -1.0
    with pytest.raises(ValueError):
        normalize_price_df(bad, name="BAD")

    df2 = make_synthetic_ohlcv(dates[:-1], np.linspace(100.0, 104.0, 19))
    with pytest.raises(ValueError, match="mismatch"):
        assert_exact_date_alignment({"A": df, "B": df2})

    # Write manifest-locked CSVs and test tamper rejection
    p_a = tmp_path / "aaa_daily_adj.csv"
    p_b = tmp_path / "bbb_daily_adj.csv"
    df.reset_index().to_csv(p_a, index=False)
    df.reset_index().to_csv(p_b, index=False)
    manifest = {
        "schema_version": "1.0",
        "files": {
            p_a.name: {"sha256": sha256_file(p_a), "row_count": 20, "first_date": dates[0], "last_date": dates[-1]},
            p_b.name: {"sha256": sha256_file(p_b), "row_count": 20, "first_date": dates[0], "last_date": dates[-1]},
        },
    }
    m_path = tmp_path / "MANIFEST.json"
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    loaded = load_basket(tmp_path, ("AAA", "BBB"), manifest_path=m_path)
    assert list(loaded.keys()) == ["AAA", "BBB"]
    assert len(loaded["AAA"]) == 20

    # Tamper 1 byte -> must fail closed
    p_a.write_text(p_a.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_ticker_csv(p_a, manifest_path=m_path)
