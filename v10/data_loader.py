"""Manifest-verified CSV data loader and strict date alignment for Genesis v10."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from v10.validation import sha256_file

REQUIRED_OHLC_COLS: tuple[str, ...] = ("open", "high", "low", "close")


def _load_manifest_files(manifest_path: Path) -> dict[str, dict]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"MANIFEST.json not found at {manifest_path}")
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = data.get("files")
    if not isinstance(files, dict):
        raise TypeError(f"Invalid MANIFEST.json schema at {manifest_path}")
    return files


def load_ticker_csv(csv_path: Path, manifest_path: Path | None = None) -> pd.DataFrame:
    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    if manifest_path is not None:
        files = _load_manifest_files(manifest_path)
        meta = files.get(csv_path.name)
        if meta is None:
            raise ValueError(f"{csv_path.name} missing from MANIFEST.json")
        actual_sha = sha256_file(csv_path)
        if actual_sha != meta.get("sha256"):
            raise ValueError(f"SHA-256 mismatch on {csv_path.name}: {actual_sha} != {meta.get('sha256')}")

    df = pd.read_csv(csv_path)
    if "date" not in df.columns:
        raise ValueError(f"{csv_path.name} missing 'date' column")
    for col in REQUIRED_OHLC_COLS:
        if col not in df.columns:
            raise ValueError(f"{csv_path.name} missing required OHLC column '{col}'")

    dates = df["date"].astype(str).tolist()
    if len(dates) == 0:
        raise ValueError(f"{csv_path.name} is empty")
    if any(dates[i] >= dates[i + 1] for i in range(len(dates) - 1)):
        raise ValueError(f"{csv_path.name} dates must be strictly increasing without duplicates")

    out = df.set_index(pd.Index(dates, name="date"))
    for col in REQUIRED_OHLC_COLS:
        vals = out[col].to_numpy(dtype=float)
        if not np.isfinite(vals).all() or (vals <= 0.0).any():
            raise ValueError(f"{csv_path.name} has non-finite or non-positive '{col}'")
    return out


def ticker_to_filename(ticker: str) -> str:
    return f"{ticker.lower().replace('.', '_')}_daily_adj.csv"


def load_basket(
    data_dir: Path,
    tickers: tuple[str, ...],
    manifest_path: Path | None = None,
    require_exact_dates: bool = True,
) -> dict[str, pd.DataFrame]:
    if not tickers:
        raise ValueError("tickers must be non-empty")
    frames: dict[str, pd.DataFrame] = {}
    for t in tickers:
        frames[t] = load_ticker_csv(data_dir / ticker_to_filename(t), manifest_path=manifest_path)

    if require_exact_dates:
        ref_idx = frames[tickers[0]].index
        for t in tickers[1:]:
            if not frames[t].index.equals(ref_idx):
                raise ValueError(f"Date index mismatch between {tickers[0]} and {t}")
        return frames

    common = sorted(set.intersection(*(set(df.index) for df in frames.values())))
    if not common:
        raise ValueError("Empty common date intersection across basket")
    idx = pd.Index(common, name="date")
    return {t: df.loc[idx].copy() for t, df in frames.items()}
