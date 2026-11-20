"""Building Block B1: Data loader and precondition checker.

Validates cryptographic SHA-256 checksums against MANIFEST.json, verifies row counts,
checks schema and price positivity, retains pre-2002-08 SPY warm-up history, and
enforces strict date alignment between SPY and SHY from the backtest start onward.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
EXPECTED_ADJ_COLUMNS = ["date", "open", "high", "low", "close", "volume"]
PRICE_COLUMNS = ["open", "high", "low", "close"]


def _compute_sha256(file_path: Path) -> str:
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
    """Verify that every file in MANIFEST.json exists and matches its SHA-256 hash.

    Parameters
    ----------
    data_dir : Path or str
        Directory containing MANIFEST.json and the CSV data files.
    manifest_filename : str
        Name of the manifest JSON file inside data_dir.

    Returns
    -------
    dict
        Parsed manifest dictionary after all file hashes pass verification.

    Raises
    ------
    FileNotFoundError
        If the manifest or any listed CSV file is missing.
    ValueError
        If the manifest is malformed, a file is empty, or any SHA-256 hash mismatches.
    """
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

        actual_hash = _compute_sha256(file_path)
        if actual_hash != expected_hash:
            raise ValueError(
                f"SHA-256 mismatch for {filename}: expected {expected_hash}, got {actual_hash}"
            )

    return manifest


def _validate_adj_dataframe(df: pd.DataFrame, label: str) -> None:
    """Validate schema, missing values, date monotonicity, and price positivity."""
    if list(df.columns) != EXPECTED_ADJ_COLUMNS:
        raise ValueError(
            f"{label} columns {list(df.columns)} do not match expected {EXPECTED_ADJ_COLUMNS}"
        )

    if len(df) == 0:
        raise ValueError(f"{label} dataframe is empty")

    if df[EXPECTED_ADJ_COLUMNS].isna().any().any():
        raise ValueError(f"{label} contains missing (NaN/null) values")

    if df["date"].duplicated().any():
        dup_dates = df.loc[df["date"].duplicated(), "date"].tolist()[:5]
        raise ValueError(f"{label} contains duplicate dates: {dup_dates}")

    parsed_dates = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="raise")
    if not parsed_dates.is_monotonic_increasing:
        raise ValueError(f"{label} dates are not strictly sorted in ascending order")

    for col in PRICE_COLUMNS:
        if not (df[col] > 0).all():
            bad_rows = df.loc[df[col] <= 0, ["date", col]].head(5).to_dict(orient="records")
            raise ValueError(f"{label} contains non-positive prices in column '{col}': {bad_rows}")

    if not (df["volume"] >= 0).all():
        raise ValueError(f"{label} contains negative volume values")


def load_aligned_data(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_month: str = "2002-08",
    min_warmup_returns: int = 60,
    verify_hashes: bool = True,
    spy_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Load and validate SPY and SHY adjusted daily data and check preconditions.

    Does not compute any returns, volatility, or equity. Verifies file hashes and row
    counts (when loading from disk), validates date ordering and positive prices,
    checks that pre-2002-08 SPY warm-up rows are present, and verifies 1-for-1 date
    alignment between SPY and SHY from the initial signal date onward.

    Parameters
    ----------
    data_dir : Path or str
        Directory containing MANIFEST.json and CSV files (ignored if both spy_adj_df
        and shy_adj_df are provided directly for synthetic testing).
    start_month : str
        YYYY-MM prefix (or YYYY-MM-DD date) where trading begins (default '2002-08').
    min_warmup_returns : int
        Minimum number of daily return intervals required on or before the initial
        signal date prior to start_month (default 60, requiring >= 61 SPY close rows
        strictly before the first trading day of start_month).
    verify_hashes : bool
        Whether to verify MANIFEST.json SHA-256 hashes and row counts when loading
        from disk.
    spy_adj_df : pd.DataFrame, optional
        In-memory SPY adjusted table for synthetic unit tests.
    shy_adj_df : pd.DataFrame, optional
        In-memory SHY adjusted table for synthetic unit tests.

    Returns
    -------
    dict
        Dictionary with keys:
        - 'spy_adj': full validated SPY adjusted DataFrame (with warm-up history kept)
        - 'shy_adj': full validated SHY adjusted DataFrame
        - 'trading_dates': list of aligned trading date strings from start_month onward
        - 'first_trading_date': first trading date string in start_month
        - 'initial_signal_date': trading date immediately before first_trading_date
        - 'warmup_row_count': count of SPY rows strictly before first_trading_date
        - 'spy_row_count': total rows in spy_adj
        - 'shy_row_count': total rows in shy_adj
    """
    if min_warmup_returns < 1:
        raise ValueError("min_warmup_returns must be >= 1")

    if (spy_adj_df is None) != (shy_adj_df is None):
        raise ValueError("Provide both spy_adj_df and shy_adj_df, or neither")

    if spy_adj_df is None and shy_adj_df is None:
        base_dir = Path(data_dir)
        manifest = verify_manifest_hashes(base_dir) if verify_hashes else None

        spy_adj_path = base_dir / "spy_daily_adj.csv"
        shy_adj_path = base_dir / "shy_daily_adj.csv"
        if not spy_adj_path.exists():
            raise FileNotFoundError(f"Missing SPY adjusted file: {spy_adj_path}")
        if not shy_adj_path.exists():
            raise FileNotFoundError(f"Missing SHY adjusted file: {shy_adj_path}")

        spy_df = pd.read_csv(spy_adj_path)
        shy_df = pd.read_csv(shy_adj_path)

        if manifest is not None:
            expected_spy_rows = manifest["files"]["spy_daily_adj.csv"]["row_count"]
            expected_shy_rows = manifest["files"]["shy_daily_adj.csv"]["row_count"]
            if len(spy_df) != expected_spy_rows:
                raise ValueError(
                    f"SPY adjusted row count {len(spy_df)} != manifest {expected_spy_rows}"
                )
            if len(shy_df) != expected_shy_rows:
                raise ValueError(
                    f"SHY adjusted row count {len(shy_df)} != manifest {expected_shy_rows}"
                )
    else:
        spy_df = spy_adj_df.copy()
        shy_df = shy_adj_df.copy()

    _validate_adj_dataframe(spy_df, "SPY adjusted")
    _validate_adj_dataframe(shy_df, "SHY adjusted")

    spy_dates = spy_df["date"].tolist()
    shy_dates = shy_df["date"].tolist()

    start_candidates = [idx for idx, d in enumerate(spy_dates) if d >= start_month]
    if not start_candidates:
        raise ValueError(f"No SPY trading dates found on or after '{start_month}'")

    first_spy_idx = start_candidates[0]
    first_trading_date = spy_dates[first_spy_idx]
    if not first_trading_date.startswith(start_month[:7]):
        raise ValueError(
            f"First trading date on or after '{start_month}' is '{first_trading_date}', "
            f"which is not in month '{start_month[:7]}'"
        )

    # To have at least min_warmup_returns daily close-to-close transitions on or before
    # the initial signal date (the close before first_trading_date), SPY must have at
    # least (min_warmup_returns + 1) rows strictly before first_trading_date.
    warmup_row_count = first_spy_idx
    required_warmup_rows = min_warmup_returns + 1
    if warmup_row_count < required_warmup_rows:
        raise ValueError(
            f"Insufficient pre-{start_month} SPY warm-up rows: found {warmup_row_count}, "
            f"need at least {required_warmup_rows} for {min_warmup_returns} daily returns"
        )

    initial_signal_date = spy_dates[first_spy_idx - 1]

    if initial_signal_date not in shy_df["date"].values:
        raise ValueError(
            f"Initial signal date '{initial_signal_date}' (close before {first_trading_date}) "
            f"is missing from SHY adjusted data"
        )

    first_shy_signal_idx = shy_dates.index(initial_signal_date)
    spy_active_dates = spy_dates[first_spy_idx - 1 :]
    shy_active_dates = shy_dates[first_shy_signal_idx:]

    if spy_active_dates != shy_active_dates:
        spy_set = set(spy_active_dates)
        shy_set = set(shy_active_dates)
        only_spy = sorted(spy_set - shy_set)[:5]
        only_shy = sorted(shy_set - spy_set)[:5]
        raise ValueError(
            f"Date misalignment between SPY and SHY from '{initial_signal_date}' onward: "
            f"len(SPY)={len(spy_active_dates)}, len(SHY)={len(shy_active_dates)}, "
            f"only_in_SPY={only_spy}, only_in_SHY={only_shy}"
        )

    trading_dates = spy_dates[first_spy_idx:]

    return {
        "spy_adj": spy_df,
        "shy_adj": shy_df,
        "trading_dates": trading_dates,
        "first_trading_date": first_trading_date,
        "initial_signal_date": initial_signal_date,
        "warmup_row_count": warmup_row_count,
        "spy_row_count": len(spy_df),
        "shy_row_count": len(shy_df),
    }
