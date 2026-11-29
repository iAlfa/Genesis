"""Fail-closed validation helpers for Genesis v5 (SPEC_v5.0.md)."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import tempfile
from typing import Iterable

import numpy as np
import pandas as pd

ZERO_STD_EPS: float = 1e-12
WEIGHT_SUM_TOL: float = 1e-9
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def require_int(
    value: object,
    name: str,
    *,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    out = int(value)
    if min_val is not None and out < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {out}")
    if max_val is not None and out > max_val:
        raise ValueError(f"{name} must be <= {max_val}, got {out}")
    return out


def require_finite_float(
    value: object,
    name: str,
    *,
    min_val: float | None = None,
    min_exclusive: bool = False,
    max_val: float | None = None,
    max_exclusive: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise TypeError(f"{name} must be a finite float, got {type(value).__name__}")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite, got {out}")
    if min_val is not None:
        if (min_exclusive and out <= min_val) or (not min_exclusive and out < min_val):
            op = ">" if min_exclusive else ">="
            raise ValueError(f"{name} must be {op} {min_val}, got {out}")
    if max_val is not None:
        if (max_exclusive and out >= max_val) or (not max_exclusive and out > max_val):
            op = "<" if max_exclusive else "<="
            raise ValueError(f"{name} must be {op} {max_val}, got {out}")
    return out


def validate_iso_date_index(idx: pd.Index, name: str = "df") -> list[str]:
    if not isinstance(idx, pd.Index) or len(idx) == 0:
        raise ValueError(f"{name} index must be a non-empty Index")
    dates = [str(x) for x in idx]
    for pos, d in enumerate(dates):
        if not ISO_DATE_RE.match(d):
            raise ValueError(f"{name} index at position {pos} is not ISO YYYY-MM-DD: '{d}'")
    # Verify calendar validity & strict ascending order (no duplicates)
    parsed = pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    for i in range(1, len(dates)):
        if dates[i] <= dates[i - 1]:
            raise ValueError(
                f"{name} dates must be strictly ascending without duplicates: "
                f"'{dates[i - 1]}' followed by '{dates[i]}'"
            )
    _ = parsed  # verified parseable calendar dates
    return dates


def normalize_price_df(
    df: pd.DataFrame,
    name: str = "df",
    required_cols: Iterable[str] = ("open", "close"),
) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"{name} must be a non-empty DataFrame")
    req = tuple(required_cols)
    missing = [c for c in req if c not in df.columns]
    if missing:
        raise ValueError(f"{name} missing required columns: {missing}")

    if "date" in df.columns:
        out = df.copy()
        out.index = pd.Index([str(d) for d in out["date"]], name="date")
    else:
        out = df.copy()
        out.index = pd.Index([str(d) for d in out.index], name="date")

    validate_iso_date_index(out.index, name=name)
    for col in req:
        if pd.api.types.is_bool_dtype(out[col]):
            raise ValueError(f"{name}.{col} must be numeric, not bool")
        arr = out[col].astype(float).to_numpy(dtype=float)
        if not np.isfinite(arr).all() or not (arr > 0.0).all():
            raise ValueError(f"{name}.{col} must contain strictly positive finite values")
        out[col] = arr
    return out


def assert_exact_date_alignment(frames: dict[str, pd.DataFrame]) -> list[str]:
    if not frames:
        raise ValueError("frames dictionary must be non-empty")
    items = list(frames.items())
    ref_name, ref_df = items[0]
    ref_dates = list(ref_df.index.astype(str))
    for name, df in items[1:]:
        cur_dates = list(df.index.astype(str))
        if cur_dates != ref_dates:
            raise ValueError(
                f"Frames '{ref_name}' ({len(ref_dates)} rows) and '{name}' ({len(cur_dates)} rows) "
                f"do not align 1-to-1 on exact trading dates"
            )
    return ref_dates


def validate_base_weights(base_weights: dict[str, float]) -> dict[str, float]:
    if not isinstance(base_weights, dict) or not base_weights:
        raise ValueError("base_weights must be a non-empty dict")
    cleaned: dict[str, float] = {}
    for ticker, w in base_weights.items():
        if not isinstance(ticker, str) or not ticker.strip():
            raise ValueError(f"Invalid ticker key in base_weights: {ticker!r}")
        cleaned[ticker] = require_finite_float(
            w, f"base_weights[{ticker}]", min_val=0.0, min_exclusive=True, max_val=1.0
        )
    total = sum(cleaned.values())
    if abs(total - 1.0) > WEIGHT_SUM_TOL:
        raise ValueError(f"base_weights must sum to 1.0 (±{WEIGHT_SUM_TOL}), got {total:.12f}")
    return cleaned


def validate_ledger(ledger: pd.DataFrame) -> None:
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    if "close_equity" not in ledger.columns:
        raise ValueError("ledger missing required column 'close_equity'")
    if pd.api.types.is_bool_dtype(ledger["close_equity"]):
        raise ValueError("ledger.close_equity must not be bool")
    eq = ledger["close_equity"].astype(float).to_numpy(dtype=float)
    if not np.isfinite(eq).all() or not (eq > 0.0).all():
        raise ValueError("ledger.close_equity must contain strictly positive finite values")
    validate_iso_date_index(ledger.index, name="ledger")


def sha256_file(path: Path | str) -> str:
    """Compute SHA-256 hex digest of a file cleanly."""
    p = Path(path)
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path | str, text: str) -> None:
    """Atomically write UTF-8 text via temporary file in target directory, cleaning up on error."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp.write(text)
            tmp_path = Path(tmp.name)
        tmp_path.replace(target)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
