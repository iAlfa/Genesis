"""Genesis v3 multi-ETF data loader and SHA-256 precondition verifier (SPEC Section 3).

Supports SPY, EFA, IWM paired with SHY from disk (verifying MANIFEST.json SHA-256
digests and row counts) or from in-memory synthetic DataFrames for unit tests.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from v3.validation import require_int

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
EQUITY_TICKERS: tuple[str, ...] = ("SPY", "EFA", "IWM")
EXPECTED_ADJ_COLUMNS: list[str] = ["date", "open", "high", "low", "close", "volume"]
PRICE_COLUMNS: list[str] = ["open", "high", "low", "close"]


def compute_sha256(file_path: Path) -> str:
    """Compute hex SHA-256 digest of a file on disk."""
    sha = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while chunk := fh.read(65536):
            sha.update(chunk)
    return sha.hexdigest()


def verify_manifest_hashes(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    manifest_filename: str = "MANIFEST.json",
) -> dict[str, Any]:
    """Verify every file listed in MANIFEST.json exists, is non-empty, and matches SHA-256."""
    base_dir = Path(data_dir)
    manifest_path = base_dir / manifest_filename
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing manifest file: {manifest_path}")

    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    if not isinstance(manifest, dict) or "files" not in manifest or not manifest["files"]:
        raise ValueError(f"Malformed manifest file (missing 'files' mapping): {manifest_path}")

    for filename, meta in manifest["files"].items():
        file_path = base_dir / filename
        if not file_path.exists():
            raise FileNotFoundError(f"File listed in manifest is missing from disk: {file_path}")
        if file_path.stat().st_size <= 0:
            raise ValueError(f"File listed in manifest is empty: {file_path}")
        expected_hash = meta.get("sha256")
        if not expected_hash:
            raise ValueError(f"Manifest entry for {filename} is missing 'sha256'")
        actual_hash = compute_sha256(file_path)
        if actual_hash != expected_hash:
            raise ValueError(
                f"SHA-256 mismatch for {filename}: expected {expected_hash}, got {actual_hash}"
            )

    return manifest


def validate_adj_dataframe(df: pd.DataFrame, label: str) -> None:
    """Validate schema, finiteness, date ordering, positive prices, and non-negative volume."""
    if list(df.columns) != EXPECTED_ADJ_COLUMNS:
        raise ValueError(
            f"{label} columns {list(df.columns)} do not match expected {EXPECTED_ADJ_COLUMNS}"
        )
    if len(df) == 0:
        raise ValueError(f"{label} dataframe is empty")
    if df[EXPECTED_ADJ_COLUMNS].isna().any().any():
        raise ValueError(f"{label} contains missing (NaN/null) values")
    if df["date"].duplicated().any():
        raise ValueError(f"{label} contains duplicate dates")

    parsed_dates = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="raise")
    if not parsed_dates.is_monotonic_increasing:
        raise ValueError(f"{label} dates are not strictly sorted in ascending order")

    for col in PRICE_COLUMNS:
        arr = df[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all():
            raise ValueError(f"{label} contains non-finite values in '{col}'")
        if not (arr > 0.0).all():
            raise ValueError(f"{label} contains non-positive prices in '{col}'")

    vol_arr = df["volume"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(vol_arr).all() or not (vol_arr >= 0.0).all():
        raise ValueError(f"{label} contains negative or non-finite volume values")


def load_aligned_pair(
    ticker: str,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_month: str = "2002-08",
    min_warmup_returns: int = 60,
    max_fill_delay: int = 2,
    verify_hashes: bool = True,
    eq_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
    verified_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load and validate an equity ETF + SHY adjusted pair with strict alignment checks.

    Requires at least `min_warmup_returns + max_fill_delay` equity rows strictly before
    `first_trading_date` (e.g., 62 rows for N=60 and fill_delay=2), and exact 1-to-1
    date equality between the equity ETF and SHY from `first_trading_idx - max_fill_delay`
    through the end of both files.
    """
    n_warm = require_int(min_warmup_returns, "min_warmup_returns", min_val=2)
    fd_max = require_int(max_fill_delay, "max_fill_delay", min_val=1)
    if (eq_adj_df is None) != (shy_adj_df is None):
        raise ValueError("Provide both eq_adj_df and shy_adj_df, or neither")

    ticker_upper = str(ticker).upper()
    ticker_lower = ticker_upper.lower()

    if eq_adj_df is None and shy_adj_df is None:
        base_dir = Path(data_dir)
        if verified_manifest is not None:
            manifest: dict[str, Any] | None = verified_manifest
        else:
            manifest = verify_manifest_hashes(base_dir) if verify_hashes else None

        eq_filename = f"{ticker_lower}_daily_adj.csv"
        shy_filename = "shy_daily_adj.csv"
        eq_path = base_dir / eq_filename
        shy_path = base_dir / shy_filename
        if not eq_path.exists():
            raise FileNotFoundError(f"Missing {ticker_upper} adjusted file: {eq_path}")
        if not shy_path.exists():
            raise FileNotFoundError(f"Missing SHY adjusted file: {shy_path}")

        eq_df = pd.read_csv(eq_path)
        shy_df = pd.read_csv(shy_path)

        if manifest is not None:
            for fname, frame in ((eq_filename, eq_df), (shy_filename, shy_df)):
                if fname not in manifest["files"]:
                    raise ValueError(f"File '{fname}' is missing from MANIFEST.json")
                expected_rows = manifest["files"][fname]["row_count"]
                if len(frame) != expected_rows:
                    raise ValueError(
                        f"{fname} row count {len(frame)} != manifest {expected_rows}"
                    )
    else:
        assert eq_adj_df is not None and shy_adj_df is not None
        eq_df = eq_adj_df.copy()
        shy_df = shy_adj_df.copy()

    validate_adj_dataframe(eq_df, f"{ticker_upper} adjusted")
    validate_adj_dataframe(shy_df, "SHY adjusted")

    eq_dates = eq_df["date"].astype(str).tolist()
    shy_dates = shy_df["date"].astype(str).tolist()

    start_candidates = [idx for idx, d in enumerate(eq_dates) if d >= start_month]
    if not start_candidates:
        raise ValueError(f"No {ticker_upper} trading dates found on or after '{start_month}'")

    first_eq_idx = start_candidates[0]
    first_trading_date = eq_dates[first_eq_idx]
    if not first_trading_date.startswith(start_month[:7]):
        raise ValueError(
            f"First trading date on or after '{start_month}' is '{first_trading_date}', "
            f"not in month '{start_month[:7]}'"
        )

    # For fill_delay=fd_max, earliest signal date is first_eq_idx - fd_max, which itself
    # needs n_warm prior returns (n_warm + 1 closes ending on earliest signal date),
    # i.e., first_eq_idx - fd_max >= n_warm => first_eq_idx >= n_warm + fd_max.
    required_warmup_rows = n_warm + fd_max
    if first_eq_idx < required_warmup_rows:
        raise ValueError(
            f"Insufficient pre-{start_month} {ticker_upper} warm-up rows: found {first_eq_idx}, "
            f"need at least {required_warmup_rows} for N={n_warm} and fill_delay={fd_max}"
        )

    earliest_signal_date = eq_dates[first_eq_idx - fd_max]
    initial_signal_date = eq_dates[first_eq_idx - 1]
    if earliest_signal_date not in shy_dates:
        raise ValueError(
            f"Earliest signal date '{earliest_signal_date}' missing from SHY adjusted data"
        )

    first_shy_idx = shy_dates.index(earliest_signal_date)
    eq_active_with_prior = eq_dates[first_eq_idx - fd_max :]
    shy_active_with_prior = shy_dates[first_shy_idx:]
    if eq_active_with_prior != shy_active_with_prior:
        eq_set = set(eq_active_with_prior)
        shy_set = set(shy_active_with_prior)
        raise ValueError(
            f"Date misalignment between {ticker_upper} and SHY from '{earliest_signal_date}': "
            f"len({ticker_upper})={len(eq_active_with_prior)}, len(SHY)={len(shy_active_with_prior)}, "
            f"only_{ticker_upper}={sorted(eq_set - shy_set)[:5]}, only_SHY={sorted(shy_set - eq_set)[:5]}"
        )

    return {
        "ticker": ticker_upper,
        "eq_adj": eq_df,
        "shy_adj": shy_df,
        "trading_dates": eq_dates[first_eq_idx:],
        "first_trading_date": first_trading_date,
        "initial_signal_date": initial_signal_date,
        "earliest_signal_date": earliest_signal_date,
        "warmup_row_count": first_eq_idx,
        "eq_row_count": len(eq_df),
        "shy_row_count": len(shy_df),
    }
