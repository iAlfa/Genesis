"""Strict fail-closed input validators for Genesis v4 (SPEC_v4.0.md Section 0.3 & 2)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

DATE_ISO_FORMAT: str = "%Y-%m-%d"
SIMPLEX_TOL: float = 1e-9
ZERO_STD_EPS: float = 1e-12


def require_finite_float(
    value: Any,
    name: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
    min_exclusive: bool = False,
    max_exclusive: bool = False,
) -> float:
    """Validate that `value` is a finite non-bool real number within optional bounds."""
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{name} must be a real number, not bool")
    try:
        val = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a real number, got {value!r}") from exc
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite, got {val!r}")
    if min_val is not None:
        if (min_exclusive and val <= min_val) or (not min_exclusive and val < min_val):
            op = ">" if min_exclusive else ">="
            raise ValueError(f"{name} must be {op} {min_val}, got {val}")
    if max_val is not None:
        if (max_exclusive and val >= max_val) or (not max_exclusive and val > max_val):
            op = "<" if max_exclusive else "<="
            raise ValueError(f"{name} must be {op} {max_val}, got {val}")
    return val


def require_int(
    value: Any,
    name: str,
    *,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    """Validate that `value` is a non-bool integer within optional bounds."""
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be an integer (not bool), got {value!r}")
    val = int(value)
    if min_val is not None and val < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"{name} must be <= {max_val}, got {val}")
    return val


def validate_iso_date_index(index: pd.Index, name: str) -> pd.Index:
    """Enforce zero-padded YYYY-MM-DD unique strictly increasing date strings."""
    if len(index) == 0:
        raise ValueError(f"{name} date index must be non-empty")
    if index.isna().any():
        raise ValueError(f"{name} date index contains NaN")
    date_strs = pd.Index(index.astype(str), name="date")
    if date_strs.duplicated().any():
        raise ValueError(f"{name} contains duplicate dates")
    parsed = pd.to_datetime(date_strs, format=DATE_ISO_FORMAT, errors="raise")
    if not parsed.is_monotonic_increasing:
        raise ValueError(f"{name} dates must be strictly increasing")
    canonical = pd.Index(parsed.strftime(DATE_ISO_FORMAT), name="date")
    if not date_strs.equals(canonical):
        raise ValueError(f"{name} dates must be canonical zero-padded YYYY-MM-DD strings")
    return date_strs


def normalize_price_df(
    df: pd.DataFrame,
    name: str,
    required_cols: tuple[str, ...] = ("open", "close"),
) -> pd.DataFrame:
    """Validate and return a copy indexed by canonical strictly increasing ISO date strings."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"{name} must be a non-empty DataFrame")

    out = df.copy()
    if "date" in out.columns:
        out = out.set_index("date")
    out.index = validate_iso_date_index(out.index, name)

    missing = [c for c in required_cols if c not in out.columns]
    if missing:
        raise ValueError(f"{name} is missing required columns: {missing}")

    for col in required_cols:
        if pd.api.types.is_bool_dtype(out[col]):
            raise ValueError(f"{name} column '{col}' must be numeric, not bool")
        arr = out[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{name} column '{col}' must contain strictly positive finite values")

    return out


def validate_aligned_price_frames(
    price_frames: dict[str, pd.DataFrame],
    tickers: tuple[str, ...],
    required_cols: tuple[str, ...] = ("open", "close"),
) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Normalize every ticker frame and enforce exact 1-to-1 date equality across all tickers."""
    if not tickers:
        raise ValueError("tickers must be non-empty")
    if len(set(tickers)) != len(tickers):
        raise ValueError(f"Duplicate tickers supplied: {tickers}")

    normalized: dict[str, pd.DataFrame] = {}
    ref_dates: list[str] | None = None
    ref_ticker: str = ""
    for ticker in tickers:
        if ticker not in price_frames:
            raise ValueError(f"Missing price DataFrame for ticker '{ticker}'")
        norm = normalize_price_df(
            price_frames[ticker], f"price_frames[{ticker}]", required_cols=required_cols
        )
        dates = list(norm.index.astype(str))
        if ref_dates is None:
            ref_dates = dates
            ref_ticker = ticker
        elif dates != ref_dates:
            raise ValueError(
                f"Date alignment mismatch between '{ref_ticker}' ({len(ref_dates)} rows) "
                f"and '{ticker}' ({len(dates)} rows)"
            )
        normalized[ticker] = norm

    assert ref_dates is not None
    return normalized, ref_dates


def validate_ledger(ledger: pd.DataFrame) -> None:
    """Validate minimal daily portfolio ledger invariants (sorted dates, finite positive close_equity)."""
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    if "close_equity" not in ledger.columns:
        raise ValueError("ledger is missing required column 'close_equity'")
    validate_iso_date_index(ledger.index, "ledger")
    if pd.api.types.is_bool_dtype(ledger["close_equity"]):
        raise ValueError("ledger 'close_equity' must be numeric, not bool")
    eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(eq).all() or not (eq > 0.0).all():
        raise ValueError("ledger 'close_equity' must be strictly positive finite")
