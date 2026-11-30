"""Synthetic tests for v10/validation.py and v10/data_loader.py (TDD RED phase)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v10.data_loader import load_basket, load_ticker_csv
from v10.validation import (
    atomic_write_text,
    require_finite_float,
    require_int,
    sanitize_json,
    sha256_file,
    validate_pillar_weights,
)


def test_validators_sanitize_and_pillar_weights_fail_closed() -> None:
    assert require_int(5, "n", min_val=1) == 5
    with pytest.raises(TypeError):
        require_int(True, "flag", min_val=0)
    with pytest.raises(ValueError):
        require_int(0, "n", min_val=1)

    assert require_finite_float(0.25, "x", min_val=0.0, max_val=1.0) == 0.25
    with pytest.raises(ValueError):
        require_finite_float(float("nan"), "x")
    with pytest.raises(TypeError):
        require_finite_float(False, "x")

    w = validate_pillar_weights(("A", "B", "C"), {"A": 0.5, "B": 0.25, "C": 0.25})
    assert np.allclose(w, [0.5, 0.25, 0.25])
    with pytest.raises(ValueError, match="sum"):
        validate_pillar_weights(("A", "B"), {"A": 0.6, "B": 0.5})
    with pytest.raises(ValueError, match="> 0.0"):
        validate_pillar_weights(("A", "B"), {"A": 1.0, "B": 0.0})

    clean = sanitize_json({"a": float("nan"), "b": float("inf"), "c": [1.5, -float("inf")]})
    assert clean == {"a": None, "b": None, "c": [1.5, None]}
    json.dumps(clean, allow_nan=False)


def test_data_loader_manifest_sha_and_alignment(tmp_path: Path) -> None:
    dates = ["2020-01-02", "2020-01-03", "2020-01-06"]
    df_a = pd.DataFrame({"date": dates, "open": [10.0, 10.5, 11.0], "high": [11.0, 11.0, 11.5], "low": [9.5, 10.0, 10.5], "close": [10.2, 10.8, 11.2], "volume": [1000, 1000, 1000]})
    df_b = pd.DataFrame({"date": dates, "open": [20.0, 20.1, 20.2], "high": [20.5, 20.5, 20.5], "low": [19.5, 19.5, 19.5], "close": [20.1, 20.2, 20.3], "volume": [2000, 2000, 2000]})
    pa = tmp_path / "aaa_daily_adj.csv"
    pb = tmp_path / "bbb_daily_adj.csv"
    df_a.to_csv(pa, index=False)
    df_b.to_csv(pb, index=False)
    manifest = {"files": {pa.name: {"sha256": sha256_file(pa), "row_count": 3}, pb.name: {"sha256": sha256_file(pb), "row_count": 3}}}
    mp = tmp_path / "MANIFEST.json"
    atomic_write_text(mp, json.dumps(manifest))

    basket = load_basket(tmp_path, ("AAA", "BBB"), manifest_path=mp)
    assert list(basket["AAA"].index) == dates
    pa.write_text(pa.read_text(encoding="utf-8") + "2020-01-07,11,12,10,11.5,1000\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        load_ticker_csv(pa, manifest_path=mp)
