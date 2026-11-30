"""Input validators, strict JSON sanitization, and atomic I/O helpers for Genesis v10."""

from __future__ import annotations

import hashlib
import math
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ZERO_STD_EPS: float = 1e-12
SCORER_EPS: float = 1e-9


def sanitize_json(obj: Any) -> Any:
    """Recursively convert non-finite floats to None and numpy scalars to Python primitives."""
    if isinstance(obj, dict):
        return {k: sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return None if not math.isfinite(f) else f
    return obj


def require_int(
    value: object,
    name: str,
    min_val: int | None = None,
    max_val: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int (not bool), got {type(value).__name__}")
    if min_val is not None and value < min_val:
        raise ValueError(f"{name} must be >= {min_val}, got {value}")
    if max_val is not None and value > max_val:
        raise ValueError(f"{name} must be <= {max_val}, got {value}")
    return value


def require_finite_float(
    value: object,
    name: str,
    min_val: float | None = None,
    max_val: float | None = None,
    strict_min: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.floating)):
        raise TypeError(f"{name} must be a finite float (not bool), got {type(value).__name__}")
    f = float(value)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be finite, got {f}")
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f"{name} must be > {min_val}, got {f}")
        if not strict_min and f < min_val:
            raise ValueError(f"{name} must be >= {min_val}, got {f}")
    if max_val is not None and f > max_val:
        raise ValueError(f"{name} must be <= {max_val}, got {f}")
    return f


def validate_pillar_weights(
    tickers: tuple[str, ...],
    pillar_weights: dict[str, float],
) -> np.ndarray:
    if not tickers:
        raise ValueError("tickers must be non-empty")
    if len(set(tickers)) != len(tickers):
        raise ValueError("tickers must not contain duplicates")
    if set(pillar_weights.keys()) != set(tickers):
        raise ValueError("pillar_weights keys must match tickers exactly")
    arr = np.empty(len(tickers), dtype=float)
    for i, t in enumerate(tickers):
        val = require_finite_float(pillar_weights[t], f"pillar_weights[{t}]", min_val=0.0, strict_min=True)
        arr[i] = val
    total = float(np.sum(arr))
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"pillar_weights must sum to 1.0 (got {total:.8f})")
    return arr / total


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
