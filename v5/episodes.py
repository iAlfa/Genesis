"""Genesis v5 drawdown episode finder (DEC-2/DEC-6) and 1e-9 tie tripwire."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v5.validation import require_finite_float, validate_iso_date_index

EPISODE_TIE_THRESHOLD: float = 1e-9


def find_all_series_episodes(
    series: pd.Series,
    start_date: str,
    initial_peak: float | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(series, pd.Series) or series.empty:
        raise ValueError("series must be a non-empty Series")
    if pd.api.types.is_bool_dtype(series):
        raise ValueError("series must be numeric, not bool")
    dates = validate_iso_date_index(series.index, name="series")
    vals = series.astype(float).to_numpy(dtype=float)
    if not np.isfinite(vals).all() or not (vals > 0.0).all():
        raise ValueError("series must contain strictly positive finite values")

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No dates on or after '{start_date}'")
    sample_start_idx = start_matches[0]
    sample_start_date = dates[sample_start_idx]

    if initial_peak is not None:
        p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
        peak_val = max(p0, float(vals[0]))
        in_dd = bool(float(vals[0]) < p0)
        peak_override: float | None = p0 if in_dd else None
    else:
        peak_val = float(vals[0])
        in_dd = False
        peak_override = None
    peak_idx = 0

    episodes: list[dict[str, Any]] = []

    def _emit(s_idx: int, e_idx: int, status: str, pk_ov: float | None) -> None:
        span = vals[s_idx : e_idx + 1]
        trough_idx = s_idx + int(np.argmin(span))
        pk = float(vals[s_idx]) if pk_ov is None else float(pk_ov)
        tr = float(vals[trough_idx])
        depth = float((pk - tr) / pk)
        if e_idx >= sample_start_idx and depth > 0.0:
            episodes.append(
                {
                    "start_date": dates[s_idx],
                    "trough_date": dates[trough_idx],
                    "end_date": dates[e_idx],
                    "peak_value": pk,
                    "trough_value": tr,
                    "depth": depth,
                    "status": status,
                    "truncated": bool(dates[s_idx] < sample_start_date),
                }
            )

    for i in range(1, len(vals)):
        v = float(vals[i])
        if v >= peak_val:
            if in_dd:
                _emit(peak_idx, i, "RECOVERED", peak_override)
                in_dd = False
                peak_override = None
            peak_val = v
            peak_idx = i
        else:
            if not in_dd:
                in_dd = True
                peak_override = None

    if in_dd:
        _emit(peak_idx, len(vals) - 1, "IN_PROGRESS", peak_override)

    episodes.sort(key=lambda ep: (-float(ep["depth"]), str(ep["start_date"])))
    return episodes


def compute_episodes_and_tripwire(
    series: pd.Series,
    start_date: str,
    initial_peak: float | None = None,
    top_k: int = 3,
) -> dict[str, Any]:
    all_eps = find_all_series_episodes(series, start_date=start_date, initial_peak=initial_peak)
    depths = [float(ep["depth"]) for ep in all_eps[: top_k + 1]]
    if len(depths) >= 2:
        diffs = [abs(depths[i] - depths[i + 1]) for i in range(len(depths) - 1)]
        min_diff = float(min(diffs))
    else:
        min_diff = float("inf")
    tripwire = "CLEAR" if min_diff > EPISODE_TIE_THRESHOLD else "FAIL_TIE_TRIPWIRE"
    return {
        "top3_episodes": all_eps[:top_k],
        "total_episodes": len(all_eps),
        "min_adjacent_depth_diff": None if math.isinf(min_diff) else min_diff,
        "tripwire_status": tripwire,
    }


import math  # noqa: E402
