"""Shared strict input-validation helpers for Genesis v3 (V3-DEC-11).

Centralizes NaN/inf/bool checks, price-frame normalization, ledger validation, and
exact date-alignment guards so every module enforces identical safety boundaries
without duplicating logic.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def require_finite_float(
    val: Any,
    name: str,
    *,
    min_val: float | None = None,
    min_exclusive: bool = False,
    max_val: float | None = None,
    max_exclusive: bool = False,
) -> float:
    """Validate that `val` is a non-bool finite real number within optional bounds."""
    if isinstance(val, (bool, np.bool_)):
        raise ValueError(f"{name} must not be boolean, got {val!r}")
    if val is None or not isinstance(val, (int, float, np.number)):
        raise ValueError(f"{name} must be a real number, got {val!r}")
    fval = float(val)
    if not np.isfinite(fval):
        raise ValueError(f"{name} must be finite, got {fval}")
    if min_val is not None:
        if min_exclusive and fval <= min_val:
            raise ValueError(f"{name} must be > {min_val}, got {fval}")
        if not min_exclusive and fval < min_val:
            raise ValueError(f"{name} must be >= {min_val}, got {fval}")
    if max_val is not None:
        if max_exclusive and fval >= max_val:
            raise ValueError(f"{name} must be < {max_val}, got {fval}")
        if not max_exclusive and fval > max_val:
            raise ValueError(f"{name} must be <= {max_val}, got {fval}")
    return fval


def require_int(val: Any, name: str, *, min_val: int | None = None) -> int:
    """Validate that `val` is a non-bool exact integer >= optional min_val."""
    if isinstance(val, (bool, np.bool_)):
        raise ValueError(f"{name} must not be boolean, got {val!r}")
    if isinstance(val, (int, np.integer)):
        ival = int(val)
    elif isinstance(val, (float, np.floating)):
        fval = float(val)
        if not np.isfinite(fval) or not fval.is_integer():
            raise ValueError(f"{name} must be an integer, got {val!r}")
        ival = int(round(fval))
    else:
        raise ValueError(f"{name} must be an integer, got {val!r}")
    if min_val is not None and ival < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {ival}")
    return ival


def normalize_price_df(
    df: pd.DataFrame,
    label: str,
    required_cols: tuple[str, ...] = ("open", "close"),
) -> pd.DataFrame:
    """Return a date-indexed DataFrame with strictly increasing dates and positive finite prices."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"{label} must be a non-empty DataFrame")

    out = df.copy()
    if "date" in out.columns:
        out = out.set_index("date", drop=True)

    date_idx = out.index.astype(str)
    if date_idx.duplicated().any():
        raise ValueError(f"{label} index contains duplicate dates")
    if not date_idx.is_monotonic_increasing:
        raise ValueError(f"{label} dates must be strictly increasing")
    out.index = date_idx

    for col in required_cols:
        if col not in out.columns:
            raise ValueError(f"{label} is missing required column '{col}'")
        if pd.api.types.is_bool_dtype(out[col].dtype):
            raise ValueError(f"{label} column '{col}' must not be boolean")
        arr = out[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all():
            raise ValueError(f"{label} column '{col}' contains NaN or non-finite values")
        if not (arr > 0.0).all():
            raise ValueError(f"{label} column '{col}' must contain strictly positive prices")

    return out[list(required_cols)].astype(float)


def validate_ledger(ledger: pd.DataFrame, label: str = "ledger") -> None:
    """Validate that a ledger is non-empty with strictly increasing dates and positive finite close_equity."""
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError(f"{label} must be a non-empty DataFrame")
    dates = ledger.index.astype(str)
    if dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise ValueError(f"{label} dates must be strictly increasing")
    if "close_equity" not in ledger.columns:
        raise ValueError(f"{label} is missing required column 'close_equity'")
    if pd.api.types.is_bool_dtype(ledger["close_equity"].dtype):
        raise ValueError(f"{label} column 'close_equity' must not be boolean")
    arr = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(arr).all():
        raise ValueError(f"{label} column 'close_equity' contains NaN or non-finite values")
    if not (arr > 0.0).all():
        raise ValueError(f"{label} column 'close_equity' must be strictly positive")


def assert_exact_date_alignment(
    eq_dates: list[str],
    shy_df: pd.DataFrame,
    first_required_date: str,
) -> None:
    """Verify exact 1-to-1 date equality between equity dates and SHY from `first_required_date` onward."""
    if first_required_date not in shy_df.index:
        raise ValueError(f"Required date '{first_required_date}' missing from SHY")
    shy_dates = list(shy_df.loc[first_required_date:].index.astype(str))
    if shy_dates != eq_dates:
        eq_set = set(eq_dates)
        shy_set = set(shy_dates)
        only_eq = sorted(eq_set - shy_set)[:5]
        only_shy = sorted(shy_set - eq_set)[:5]
        raise ValueError(
            f"Exact date misalignment from '{first_required_date}' onward: "
            f"len(equity)={len(eq_dates)}, len(SHY)={len(shy_dates)}, "
            f"only_in_equity={only_eq}, only_in_SHY={only_shy}"
        )
