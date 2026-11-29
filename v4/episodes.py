"""Genesis v4 drawdown episode finder, strategy episode DD, and 1e-9 tie tripwire.

Carries forward DEC-2 (true pre-sample peak initialization), DEC-6 (in-progress truncated
episode at sample start is eligible), and the 1e-9 adjacent depth tie tripwire across
multi-asset basket series (100% static 1/K risky basket and strategy equity curves).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v4.validation import (
    require_finite_float,
    require_int,
    validate_iso_date_index,
    validate_ledger,
)

EPISODE_TIE_THRESHOLD: float = 1e-9


def _validate_series(series: pd.Series, name: str = "series") -> tuple[list[str], np.ndarray]:
    if not isinstance(series, pd.Series) or series.empty:
        raise ValueError(f"{name} must be a non-empty Series")
    dates = validate_iso_date_index(series.index, name)
    if pd.api.types.is_bool_dtype(series):
        raise ValueError(f"{name} must be numeric, not bool")
    vals = series.astype(float).to_numpy(dtype=float)
    if not np.isfinite(vals).all() or not (vals > 0.0).all():
        raise ValueError(f"{name} must contain strictly positive finite values")
    return list(dates), vals


def _build_episode_record(
    dates: list[str],
    closes: np.ndarray,
    start_idx: int,
    end_idx: int,
    sample_start_date: str,
    status: str,
    peak_override: float | None = None,
) -> dict[str, Any]:
    span = closes[start_idx : end_idx + 1]
    trough_idx = start_idx + int(np.argmin(span))
    peak_val = float(closes[start_idx]) if peak_override is None else float(peak_override)
    trough_val = float(closes[trough_idx])
    end_val = float(closes[end_idx])
    depth = float((peak_val - trough_val) / peak_val)
    start_date_str = dates[start_idx]
    return {
        "start_date": start_date_str,
        "trough_date": dates[trough_idx],
        "end_date": dates[end_idx],
        "peak_value": peak_val,
        "trough_value": trough_val,
        "end_value": end_val,
        "depth": depth,
        "status": status,
        "truncated": bool(start_date_str < sample_start_date),
    }


def find_all_series_episodes(
    series: pd.Series,
    start_date: str,
    initial_peak: float | None = None,
) -> list[dict[str, Any]]:
    """Return all ranked peak-to-recovery episodes eligible under DEC-2 and DEC-6."""
    dates, closes = _validate_series(series)
    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No dates found on or after '{start_date}'")
    sample_start_idx = start_matches[0]
    sample_start_date = dates[sample_start_idx]

    episodes: list[dict[str, Any]] = []
    if initial_peak is not None:
        p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
        peak_val = max(p0, float(closes[0]))
        in_dd = bool(float(closes[0]) < p0)
        peak_override: float | None = p0 if in_dd else None
    else:
        peak_val = float(closes[0])
        in_dd = False
        peak_override = None
    peak_idx = 0

    for i in range(1, len(dates)):
        c_val = float(closes[i])
        if c_val >= peak_val:
            if in_dd and i >= sample_start_idx:
                episodes.append(
                    _build_episode_record(
                        dates, closes, peak_idx, i, sample_start_date, "RECOVERED", peak_override
                    )
                )
            peak_val = c_val
            peak_idx = i
            in_dd = False
            peak_override = None
        else:
            in_dd = True

    if in_dd:
        last_idx = len(dates) - 1
        if last_idx >= sample_start_idx:
            episodes.append(
                _build_episode_record(
                    dates, closes, peak_idx, last_idx, sample_start_date, "OPEN", peak_override
                )
            )

    episodes.sort(key=lambda ep: (-ep["depth"], ep["start_date"]))
    return episodes


def find_series_episodes(
    series: pd.Series,
    start_date: str,
    top_k: int = 3,
    initial_peak: float | None = None,
) -> list[dict[str, Any]]:
    """Identify and return the top_k deepest peak-to-recovery episodes (DEC-2 / DEC-6)."""
    k = require_int(top_k, "top_k", min_val=1)
    return find_all_series_episodes(series, start_date, initial_peak=initial_peak)[:k]


def check_episode_tie_tripwire(
    series: pd.Series,
    start_date: str,
    top_k: int = 3,
    threshold: float = EPISODE_TIE_THRESHOLD,
) -> dict[str, Any]:
    """Check whether adjacent ranked episodes near top-k tie within `threshold`."""
    k = require_int(top_k, "top_k", min_val=1)
    thresh = require_finite_float(threshold, "threshold", min_val=0.0, min_exclusive=True)
    all_eps = find_all_series_episodes(series, start_date)
    check_span = all_eps[: k + 1]

    if len(check_span) < 2:
        return {"status": "CLEAR", "min_adjacent_depth_diff": None, "tied_pairs": []}

    diffs: list[float] = []
    tied_pairs: list[dict[str, Any]] = []
    for idx in range(len(check_span) - 1):
        d_diff = float(check_span[idx]["depth"] - check_span[idx + 1]["depth"])
        diffs.append(d_diff)
        if d_diff <= thresh:
            tied_pairs.append(
                {
                    "rank_a": idx + 1,
                    "rank_b": idx + 2,
                    "start_a": check_span[idx]["start_date"],
                    "start_b": check_span[idx + 1]["start_date"],
                    "depth_diff": d_diff,
                }
            )
    return {
        "status": "TRIGGERED" if tied_pairs else "CLEAR",
        "min_adjacent_depth_diff": float(min(diffs)),
        "tied_pairs": tied_pairs,
    }


def compute_episode_drawdowns(
    ledger: pd.DataFrame,
    episodes: list[dict[str, Any]],
    initial_peak: float = 1.0,
) -> list[dict[str, Any]]:
    """Compute strategy window-local DD and global DD inside each basket episode window."""
    validate_ledger(ledger)
    p0 = require_finite_float(initial_peak, "initial_peak", min_val=0.0, min_exclusive=True)
    close_eq = ledger["close_equity"].astype(float)
    ledger_dates = ledger.index.astype(str)
    first_ledger_date = str(ledger_dates[0])

    global_peak = np.maximum(p0, close_eq.cummax())
    global_dd = (global_peak - close_eq) / global_peak

    results: list[dict[str, Any]] = []
    for ep in episodes:
        ep_start = str(ep["start_date"])
        ep_end = str(ep["end_date"])
        win_start = max(ep_start, first_ledger_date)
        mask = (ledger_dates >= win_start) & (ledger_dates <= ep_end)
        sub_eq = close_eq.loc[mask]
        sub_gdd = global_dd.loc[mask]
        if sub_eq.empty:
            raise ValueError(f"No ledger rows found in episode window [{win_start}, {ep_end}]")
        local_peak = sub_eq.cummax()
        local_dd = (local_peak - sub_eq) / local_peak
        rec = dict(ep)
        rec["strategy_window_start"] = win_start
        rec["strategy_window_end"] = str(sub_eq.index[-1])
        rec["window_local_dd"] = float(local_dd.max())
        rec["global_dd"] = float(sub_gdd.max())
        results.append(rec)
    return results
