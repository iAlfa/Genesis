"""Offline end-to-end integration test for Study No. 1 runner."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from study1_factor_lab.data_loader import KEN_FRENCH_FILES
from study1_factor_lab.run_study1 import run_study1


def _write_mock_kf_zip(path: Path, inner_name: str, cols: list[str], data: np.ndarray, dates: list[str]) -> None:
    lines = ["Mock Ken French CSV", "", "," + ",".join(cols)]
    for d, row in zip(dates, data):
        vals = ", ".join(f"{v:.2f}" for v in row)
        lines.append(f"{d}, {vals}")
    lines.append("Copyright Mock")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(inner_name, "\n".join(lines))
    path.write_bytes(buf.getvalue())


def test_run_study1_offline_end_to_end(tmp_path: Path) -> None:
    # Span 1999-01-04 to 2001-12-31 so Pre-2000 and Modern subperiods both have data
    b_dates = pd.bdate_range("1999-01-04", "2001-12-31").strftime("%Y%m%d").tolist()
    n = len(b_dates)
    rng = np.random.default_rng(123)

    mkt_rf = rng.normal(0.04, 1.0, size=n)
    smb = rng.normal(0.01, 0.5, size=n)
    hml = rng.normal(0.02, 0.5, size=n)
    rmw = rng.normal(0.02, 0.4, size=n)
    cma = rng.normal(0.015, 0.4, size=n)
    mom = rng.normal(0.03, 0.7, size=n)
    rf = np.full(n, 0.015)

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    out_dir = tmp_path / "results"

    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["ff5"],
        "ff5.csv",
        ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "RF"],
        np.column_stack([mkt_rf, smb, hml, rmw, cma, rf]),
        b_dates,
    )
    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["mom"],
        "mom.csv",
        ["Mom"],
        mom[:, None],
        b_dates,
    )

    base = mkt_rf + rf
    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["bm_2x3"],
        "bm.csv",
        ["SMALL LoBM", "ME1 BM2", "SMALL HiBM", "BIG LoBM", "ME2 BM2", "BIG HiBM"],
        np.column_stack([base, base + 0.01, base + hml, base, base + 0.01, base + hml]),
        b_dates,
    )
    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["op_2x3"],
        "op.csv",
        ["SMALL LoOP", "ME1 OP2", "SMALL HiOP", "BIG LoOP", "ME2 OP2", "BIG HiOP"],
        np.column_stack([base, base + 0.01, base + rmw, base, base + 0.01, base + rmw]),
        b_dates,
    )
    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["inv_2x3"],
        "inv.csv",
        ["SMALL LoINV", "ME1 INV2", "SMALL HiINV", "BIG LoINV", "ME2 INV2", "BIG HiINV"],
        np.column_stack([base + cma, base + 0.01, base, base + cma, base + 0.01, base]),
        b_dates,
    )
    _write_mock_kf_zip(
        data_dir / KEN_FRENCH_FILES["prior_2x3"],
        "prior.csv",
        ["SMALL LoPRIOR", "ME1 PRIOR2", "SMALL HiPRIOR", "BIG LoPRIOR", "ME2 PRIOR2", "BIG HiPRIOR"],
        np.column_stack([base, base + 0.01, base + mom, base, base + 0.01, base + mom]),
        b_dates,
    )

    report = run_study1(data_dir=data_dir, out_dir=out_dir, force_refresh=False)
    assert (out_dir / "study1_report.json").exists()
    assert (out_dir / "study1_report.md").exists()

    parsed = json.loads((out_dir / "study1_report.json").read_text(encoding="utf-8"))
    assert parsed["metadata"]["trading_days"] == n
    assert "Full Sample (1963-2026)" in parsed["subperiods"]
    assert "Modern Era (2000-2026)" in parsed["subperiods"]
    assert len(parsed["cost_sensitivity_full"]) == 35
    assert "Ensemble 4F L/S (Val+Prof+Inv+Mom, Collat)" in report["top_drawdowns"]
