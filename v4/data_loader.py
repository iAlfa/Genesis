"""Genesis v4 SHA-256 manifest verifier and strict multi-ETF aligned data loader.

Implements SPEC_v4.0.md Section 3.1:
- Verifies every file listed in MANIFEST.json by SHA-256 before reading.
- Enforces that every loaded CSV is explicitly declared in MANIFEST.json with matching row_count.
- Aligns all basket tickers (K risky + 1 cash sleeve) to their exact overlapping window.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

from v4.validation import normalize_price_df, require_int

DEFAULT_DATA_DIR: Path = Path(__file__).resolve().parent / "data"
PRIMARY_RISKY_TICKERS: tuple[str, ...] = ("TLT", "GLD", "DBC")
OOS_RISKY_TICKERS: tuple[str, ...] = ("LQD", "VNQ", "EEM")
CASH_TICKER: str = "BIL"
ALL_V4_TICKERS: tuple[str, ...] = ("TLT", "GLD", "DBC", "BIL", "LQD", "VNQ", "EEM", "SPY", "SHY")


def compute_sha256(path: Path) -> str:
    """Compute hex SHA-256 digest of a file using 64 KiB streaming reads."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest_hashes(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any]:
    """Load MANIFEST.json and verify SHA-256 checksums of every declared file."""
    manifest_path = Path(data_dir) / "MANIFEST.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest file: {manifest_path}")
    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest: dict[str, Any] = json.load(fh)

    files_meta = manifest.get("files")
    if not isinstance(files_meta, dict) or not files_meta:
        raise ValueError("MANIFEST.json missing non-empty 'files' mapping")

    for fname, entry in files_meta.items():
        fpath = Path(data_dir) / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Manifest file missing on disk: {fpath}")
        expected_sha = entry.get("sha256")
        if not isinstance(expected_sha, str) or len(expected_sha) != 64:
            raise ValueError(f"Manifest entry for '{fname}' has invalid sha256")
        actual_sha = compute_sha256(fpath)
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for '{fname}': expected {expected_sha}, got {actual_sha}"
            )
    return manifest


def load_ticker_csv(
    ticker: str,
    data_dir: Path = DEFAULT_DATA_DIR,
    series_type: str = "adj",
    verified_manifest: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Load and validate a single ticker CSV ('adj' or 'raw') from `data_dir`.

    When `verified_manifest` is supplied, enforces that the opened CSV is explicitly listed
    in `verified_manifest["files"]` and matches its declared `row_count` (Finding #3).
    """
    if series_type not in ("adj", "raw"):
        raise ValueError(f"series_type must be 'adj' or 'raw', got {series_type!r}")
    fname = f"{ticker.lower()}_daily_{series_type}.csv"
    fpath = Path(data_dir) / fname
    if not fpath.exists():
        raise FileNotFoundError(f"Missing CSV for {ticker}: {fpath}")

    if verified_manifest is not None:
        files_meta = verified_manifest.get("files", {})
        if fname not in files_meta:
            raise ValueError(f"CSV '{fname}' is not declared in MANIFEST.json")
        expected_rows = files_meta[fname].get("row_count")
        df_raw = pd.read_csv(fpath)
        if expected_rows is not None and len(df_raw) != int(expected_rows):
            raise ValueError(
                f"CSV '{fname}' row count {len(df_raw)} != manifest row_count {expected_rows}"
            )
    else:
        df_raw = pd.read_csv(fpath)

    return normalize_price_df(df_raw, f"{ticker}_{series_type}", required_cols=("open", "high", "low", "close"))


def load_aligned_basket(
    risky_tickers: tuple[str, ...],
    cash_ticker: str = CASH_TICKER,
    data_dir: Path = DEFAULT_DATA_DIR,
    start_date: str = "2008-06-02",
    min_warmup_bars: int = 252,
    max_fill_delay: int = 2,
    series_type: str = "adj",
    verify_hashes: bool = True,
    verified_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load and strictly align all tickers for a basket over the common start+warm-up span."""
    if not risky_tickers:
        raise ValueError("risky_tickers must be non-empty")
    if cash_ticker in risky_tickers:
        raise ValueError(f"cash_ticker '{cash_ticker}' cannot also appear in risky_tickers")
    w_bars = require_int(min_warmup_bars, "min_warmup_bars", min_val=2)
    f_delay = require_int(max_fill_delay, "max_fill_delay", min_val=1, max_val=2)

    manifest = verify_manifest_hashes(data_dir) if verify_hashes else verified_manifest
    if manifest is None:
        raise ValueError("verified_manifest must be supplied when verify_hashes=False")

    all_tickers = tuple(risky_tickers) + (cash_ticker,)
    raw_frames: dict[str, pd.DataFrame] = {}
    for t in all_tickers:
        st = series_type if t == cash_ticker else "adj"
        raw_frames[t] = load_ticker_csv(t, data_dir=data_dir, series_type=st, verified_manifest=manifest)

    common_first = max(str(df.index[0]) for df in raw_frames.values())
    common_last = min(str(df.index[-1]) for df in raw_frames.values())
    if common_first >= common_last:
        raise ValueError(f"No overlapping date range across {all_tickers}")

    aligned_frames: dict[str, pd.DataFrame] = {}
    ref_dates: list[str] | None = None
    ref_ticker = ""
    for t, df in raw_frames.items():
        sliced = df.loc[(df.index >= common_first) & (df.index <= common_last)].copy()
        dates = list(sliced.index.astype(str))
        if ref_dates is None:
            ref_dates = dates
            ref_ticker = t
        elif dates != ref_dates:
            only_ref = sorted(set(ref_dates) - set(dates))[:5]
            only_t = sorted(set(dates) - set(ref_dates))[:5]
            raise ValueError(
                f"Date mismatch over [{common_first}, {common_last}] between {ref_ticker} and {t}: "
                f"only_{ref_ticker}={only_ref}, only_{t}={only_t}"
            )
        aligned_frames[t] = sliced

    assert ref_dates is not None
    start_matches = [i for i, d in enumerate(ref_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No trading dates found on or after start_date='{start_date}'")
    first_trade_idx = start_matches[0]
    first_trade_date = ref_dates[first_trade_idx]

    min_required_idx = w_bars + f_delay
    if first_trade_idx < min_required_idx:
        raise ValueError(
            f"Insufficient warm-up bars before '{first_trade_date}': have {first_trade_idx}, "
            f"need >= {min_required_idx} (min_warmup_bars={w_bars} + max_fill_delay={f_delay})"
        )

    return {
        "risky_tickers": tuple(risky_tickers),
        "cash_ticker": cash_ticker,
        "price_frames": aligned_frames,
        "all_dates": ref_dates,
        "first_trade_idx": first_trade_idx,
        "first_trade_date": first_trade_date,
        "trading_dates": ref_dates[first_trade_idx:],
        "manifest": manifest,
    }
