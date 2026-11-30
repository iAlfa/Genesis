"""Fail-closed validation, hashing, and atomic I/O helpers for Genesis v7 (SPEC_v7.0.md)."""

from __future__ import annotations

import hashlib
import math
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path

import numpy as np
import pandas as pd

ZERO_STD_EPS: float = 1e-12
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path | str, content: str, encoding: str = "utf-8") -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding=encoding, dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp", delete=False
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(content)
        tmp_path.replace(target)
    except BaseException:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def require_int(value: object, name: str, *, min_val: int | None = None, max_val: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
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
    if min_val is not None and ((min_exclusive and out <= min_val) or (not min_exclusive and out < min_val)):
        op = ">" if min_exclusive else ">="
        raise ValueError(f"{name} must be {op} {min_val}, got {out}")
    if max_val is not None and ((max_exclusive and out >= max_val) or (not max_exclusive and out > max_val)):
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
    pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    for i in range(1, len(dates)):
        if dates[i] <= dates[i - 1]:
            raise ValueError(f"{name} dates must be strictly increasing: '{dates[i - 1]}' >= '{dates[i]}' at pos {i}")
    return dates


def normalize_price_df(
    df: pd.DataFrame,
    name: str = "df",
    required_cols: Iterable[str] = ("open", "high", "low", "close"),
) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"{name} must be a non-empty DataFrame")
    out = df.copy()
    if "date" in out.columns:
        out = out.set_index("date", drop=True)
    out.index = pd.Index([str(d) for d in out.index], name="date")
    validate_iso_date_index(out.index, name=name)

    req = tuple(required_cols)
    missing = [c for c in req if c not in out.columns]
    if missing:
        raise ValueError(f"{name} missing required columns: {missing}")

    for col in req:
        vals = out[col].to_numpy(dtype=float)
        if not np.isfinite(vals).all():
            raise ValueError(f"{name} column '{col}' contains NaN or infinite values")
        if (vals <= 0.0).any():
            raise ValueError(f"{name} column '{col}' contains non-positive values")
        out[col] = vals
    return out


def assert_exact_date_alignment(frames: dict[str, pd.DataFrame]) -> list[str]:
    if not frames:
        raise ValueError("frames dictionary must be non-empty")
    items = list(frames.items())
    ref_name, ref_df = items[0]
    ref_dates = validate_iso_date_index(ref_df.index, name=ref_name)
    for name, df in items[1:]:
        d = validate_iso_date_index(df.index, name=name)
        if d != ref_dates:
            raise ValueError(
                f"Date index mismatch between '{ref_name}' (n={len(ref_dates)}) and '{name}' (n={len(d)})"
            )
    return ref_dates


def validate_pillar_weights(pillar_weights: dict[str, float]) -> dict[str, float]:
    if not pillar_weights:
        raise ValueError("pillar_weights must be non-empty")
    cleaned: dict[str, float] = {}
    for k, v in pillar_weights.items():
        cleaned[str(k)] = require_finite_float(v, f"pillar_weights[{k}]", min_val=0.0, min_exclusive=True, max_val=1.0)
    total = sum(cleaned.values())
    if abs(total - 1.0) > 1e-9:
        raise ValueError(f"pillar_weights must sum to 1.0, got {total:.12f}")
    return cleaned
