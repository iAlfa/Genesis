"""Manifest SHA-256 verified CSV loader and multi-asset basket loader for Genesis v5."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from v5.validation import assert_exact_date_alignment, normalize_price_df, sha256_file


def load_ticker_csv(
    csv_path: Path | str,
    manifest_path: Path | str | None = None,
) -> pd.DataFrame:
    """Load an adjusted OHLCV CSV, strictly enforcing MANIFEST.json SHA-256 and row count."""
    p = Path(csv_path)
    if not p.is_file():
        raise FileNotFoundError(f"CSV not found: {p}")

    m_path = Path(manifest_path) if manifest_path is not None else p.parent / "MANIFEST.json"
    if not m_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {m_path}")

    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    files_meta = manifest.get("files", {})
    fname = p.name
    if fname not in files_meta:
        raise ValueError(f"File '{fname}' is not listed in MANIFEST.json ({m_path})")

    expected = files_meta[fname]
    actual_sha = sha256_file(p)
    if actual_sha != expected["sha256"]:
        raise ValueError(
            f"SHA-256 mismatch for '{fname}': expected {expected['sha256']}, got {actual_sha}"
        )

    raw_df = pd.read_csv(p)
    if "date" not in raw_df.columns:
        raise ValueError(f"CSV '{fname}' missing required 'date' column")
    norm = normalize_price_df(raw_df, name=fname, required_cols=("open", "high", "low", "close"))
    if int(expected["row_count"]) != len(norm):
        raise ValueError(
            f"Row count mismatch for '{fname}': expected {expected['row_count']}, got {len(norm)}"
        )
    if expected.get("first_date") and str(norm.index[0]) != str(expected["first_date"]):
        raise ValueError(
            f"First date mismatch for '{fname}': expected {expected['first_date']}, got {norm.index[0]}"
        )
    if expected.get("last_date") and str(norm.index[-1]) != str(expected["last_date"]):
        raise ValueError(
            f"Last date mismatch for '{fname}': expected {expected['last_date']}, got {norm.index[-1]}"
        )
    return norm


def load_basket(
    data_dir: Path | str,
    tickers: tuple[str, ...],
    suffix: str = "_daily_adj.csv",
    manifest_path: Path | str | None = None,
) -> dict[str, pd.DataFrame]:
    """Load multiple tickers from data_dir, verify manifest hashes, and assert 1-to-1 date alignment."""
    base = Path(data_dir)
    m_path = Path(manifest_path) if manifest_path is not None else base / "MANIFEST.json"
    frames: dict[str, pd.DataFrame] = {}
    for t in tickers:
        safe_name = t.lower().replace(".", "_")
        candidate = base / f"{safe_name}{suffix}"
        if not candidate.is_file():
            candidate = base / f"{t.lower()}{suffix}"
        frames[t] = load_ticker_csv(candidate, manifest_path=m_path)
    assert_exact_date_alignment(frames)
    return frames
