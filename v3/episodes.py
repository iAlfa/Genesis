"""Genesis v3 equity drawdown episode finder, strategy episode DD, and tie tripwire.

Carries forward DEC-2 (true pre-sample peak initialization), DEC-6 (in-progress
truncated episode at sample start is eligible), and the 1e-9 adjacent depth tie
tripwire across any equity ETF (SPY, EFA, IWM).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v3.validation import normalize_price_df, require_finite_float, require_int, validate_ledger

EPISODE_TIE_THRESHOLD: float = 1e-9


def _build_episode_record(
    dates: list[str],
    closes: np.ndarray,
    start_idx: int,
    end_idx: int,
    sample_start_date: str,
    status: str,
) -> dict[str, Any]:
    span_closes = closes[start_idx : end_idx + 1]
    trough_idx = start_idx + int(np.argmin(span_closes))

    peak_close = float(closes[start_idx])
    trough_close = float(closes[trough_idx])
    end_close = float(closes[end_idx])
    depth = float((peak_close - trough_close) / peak_close)
    start_date_str = dates[start_idx]

    return {
        "start_date": start_date_str,
        "trough_date": dates[trough_idx],
        "end_date": dates[end_idx],
        "peak_close": peak_close,
        "trough_close": trough_close,
        "end_close": end_close,
        "depth": depth,
        "status": status,
        "truncated": bool(start_date_str < sample_start_date),
    }


def find_all_equity_episodes(
    eq_df: pd.DataFrame,
    start_date: str,
) -> list[dict[str, Any]]:
    """Return all ranked peak-to-recovery episodes eligible under DEC-2 and DEC-6."""
    norm_df = normalize_price_df(eq_df, "eq_df", required_cols=("close",))
    dates = list(norm_df.index.astype(str))
    closes = norm_df["close"].to_numpy(dtype=float)

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No equity trading dates found on or after '{start_date}'")
    sample_start_idx = start_matches[0]
    sample_start_date = dates[sample_start_idx]

    episodes: list[dict[str, Any]] = []
    peak_val = float(closes[0])
    peak_idx = 0
    in_drawdown = False

    for i in range(1, len(dates)):
        c_val = float(closes[i])
        if c_val >= peak_val:
            if in_drawdown and i >= sample_start_idx:
                episodes.append(
                    _build_episode_record(
                        dates=dates,
                        closes=closes,
                        start_idx=peak_idx,
                        end_idx=i,
                        sample_start_date=sample_start_date,
                        status="RECOVERED",
                    )
                )
            peak_val = c_val
            peak_idx = i
            in_drawdown = False
        else:
            in_drawdown = True

    if in_drawdown:
        last_idx = len(dates) - 1
        if last_idx >= sample_start_idx:
            episodes.append(
                _build_episode_record(
                    dates=dates,
                    closes=closes,
                    start_idx=peak_idx,
                    end_idx=last_idx,
                    sample_start_date=sample_start_date,
                    status="OPEN",
                )
            )

    episodes.sort(key=lambda ep: (-ep["depth"], ep["start_date"]))
    return episodes


def find_equity_episodes(
    eq_df: pd.DataFrame,
    start_date: str,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Identify and return the top_k deepest equity drawdown episodes (DEC-2 / DEC-6)."""
    k = require_int(top_k, "top_k", min_val=1)
    return find_all_equity_episodes(eq_df, start_date)[:k]


def check_episode_tie_tripwire(
    eq_df: pd.DataFrame,
    start_date: str,
    top_k: int = 3,
    threshold: float = EPISODE_TIE_THRESHOLD,
) -> dict[str, Any]:
    """Check whether any adjacent ranked episodes near the top-k boundary tie within `threshold`."""
    k = require_int(top_k, "top_k", min_val=1)
    thresh = require_finite_float(threshold, "threshold", min_val=0.0, min_exclusive=True)
    all_eps = find_all_equity_episodes(eq_df, start_date)
    check_span = all_eps[: k + 1]

    if len(check_span) < 2:
        return {
            "status": "CLEAR",
            "min_adjacent_depth_diff": None,
            "tied_pairs": [],
        }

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
    """Compute strategy window-local DD and global DD within each equity episode window."""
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
        window_start = max(ep_start, first_ledger_date)
        mask = (ledger_dates >= window_start) & (ledger_dates <= ep_end)
        sub_eq = close_eq.loc[mask]
        sub_global_dd = global_dd.loc[mask]
        if sub_eq.empty:
            raise ValueError(
                f"No ledger rows found in episode window [{window_start}, {ep_end}]"
            )
        local_peak = sub_eq.cummax()
        local_dd = (local_peak - sub_eq) / local_peak

        enriched = dict(ep)
        enriched["strategy_window_start"] = window_start
        enriched["strategy_window_end"] = str(sub_eq.index[-1])
        enriched["window_local_dd"] = float(local_dd.max())
        enriched["global_dd"] = float(sub_global_dd.max())
        results.append(enriched)

    return results
