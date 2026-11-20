"""SPY drawdown episode finder and per-episode strategy drawdown calculator.

Implements Section E of the Session 3 specification (DEC-2, DEC-6, D6, D14):
- SPY's running peak is initialized from full pre-sample history so episodes begin at
  true peaks.
- Any SPY episode that ended strictly before the sample start is dropped; an episode
  in progress at the sample start begins at the true pre-sample peak and is marked
  'truncated' (ASSUMPTION E4).
- Episodes are ranked by depth descending, ties broken by earlier start_date, returning
  the top_k (default 3) deepest episodes.
- An episode that has not recovered by the end of the dataset is labeled status='OPEN'.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _normalize_close_df(df: pd.DataFrame, label: str) -> pd.DataFrame:
    """Return a DataFrame indexed by string date with a validated 'close' column."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"{label} must be a non-empty DataFrame")
    out = df.copy()
    if "date" in out.columns:
        out = out.set_index("date", drop=True)

    if "close" not in out.columns:
        raise ValueError(f"{label} is missing required column 'close'")
    if out["close"].isna().any():
        raise ValueError(f"{label} column 'close' contains NaN values")
    if not (out["close"].astype(float) > 0.0).all():
        raise ValueError(f"{label} column 'close' must contain strictly positive prices")
    if out.index.duplicated().any():
        raise ValueError(f"{label} index contains duplicate dates")
    if not out.index.astype(str).is_monotonic_increasing:
        raise ValueError(f"{label} dates must be strictly increasing")

    return out[["close"]].astype(float)


def _build_episode_record(
    dates: list[str],
    closes: np.ndarray,
    start_idx: int,
    end_idx: int,
    sample_start_date: str,
    status: str,
) -> dict[str, Any]:
    """Construct a single episode summary dictionary over closes[start_idx : end_idx + 1]."""
    # ASSUMPTION (E1): Pre-sample portion of a truncated episode span counts toward SPY
    # depth and trough date; ties in trough close break by earliest date (np.argmin).
    span_closes = closes[start_idx : end_idx + 1]
    trough_rel_idx = int(np.argmin(span_closes))
    trough_idx = start_idx + trough_rel_idx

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


def find_spy_episodes(
    spy_df: pd.DataFrame,
    start_date: str,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Identify and rank the deepest peak-to-recovery SPY drawdown episodes.

    Parameters
    ----------
    spy_df : pd.DataFrame
        SPY adjusted daily prices including pre-sample history, with 'close' column and
        'date' column or index.
    start_date : str
        First trading day (YYYY-MM-DD) or start month prefix (YYYY-MM), matching
        run_portfolio_engine start_date semantics.
    top_k : int
        Maximum number of deepest episodes to return (default 3).
    """
    if top_k < 1:
        raise ValueError(f"top_k must be >= 1, got {top_k}")

    norm_df = _normalize_close_df(spy_df, "spy_df")
    dates = list(norm_df.index.astype(str))
    closes = norm_df["close"].to_numpy(dtype=float)

    start_matches = [i for i, d in enumerate(dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No SPY trading dates found on or after '{start_date}'")
    sample_start_idx = start_matches[0]
    sample_start_date = dates[sample_start_idx]

    episodes: list[dict[str, Any]] = []
    peak_val = float(closes[0])
    peak_idx = 0
    in_drawdown = False

    # ASSUMPTION (E2): An episode requires at least one close strictly below peak_val
    # (depth > 0); consecutive new highs advance peak_idx without emitting 0-depth episodes.
    # ASSUMPTION (E4): Drop any SPY episode that ended strictly before sample_start_date
    # (end_idx < sample_start_idx); keep only the episode in progress at sample start,
    # marked truncated=True (DEC-2, DEC-6).
    for i in range(1, len(dates)):
        c_val = float(closes[i])
        if c_val >= peak_val:
            if in_drawdown:
                if i >= sample_start_idx:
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
    return episodes[:top_k]


def compute_episode_drawdowns(
    ledger: pd.DataFrame,
    episodes: list[dict[str, Any]],
    initial_peak: float = 1.0,
) -> list[dict[str, Any]]:
    """Compute strategy window-local DD and global DD within each SPY episode window.

    For each episode, the strategy window is [max(episode.start_date, first_ledger_date),
    episode.end_date].
    """
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    if "close_equity" not in ledger.columns:
        raise ValueError("ledger is missing required column 'close_equity'")
    if initial_peak <= 0.0:
        raise ValueError(f"initial_peak must be > 0, got {initial_peak}")

    close_eq = ledger["close_equity"].astype(float)
    if close_eq.isna().any() or not (close_eq > 0.0).all():
        raise ValueError("ledger column 'close_equity' must be strictly positive and non-NaN")

    ledger_dates = ledger.index.astype(str)
    if ledger_dates.duplicated().any() or not ledger_dates.is_monotonic_increasing:
        raise ValueError("ledger dates must be strictly increasing")
    first_ledger_date = str(ledger_dates[0])

    # Full-sample never-reset running peak P_t = max(initial_peak, cummax(close_equity))
    global_peak_series = np.maximum(float(initial_peak), close_eq.cummax())
    global_dd_series = (global_peak_series - close_eq) / global_peak_series

    results: list[dict[str, Any]] = []
    for ep in episodes:
        ep_start = str(ep["start_date"])
        ep_end = str(ep["end_date"])
        window_start = max(ep_start, first_ledger_date)

        mask = (ledger_dates >= window_start) & (ledger_dates <= ep_end)
        sub_eq = close_eq.loc[mask]
        sub_global_dd = global_dd_series.loc[mask]
        if sub_eq.empty:
            raise ValueError(
                f"No ledger rows found in episode window [{window_start}, {ep_end}]"
            )

        # ASSUMPTION (E3): Strategy window-local DD resets its running peak to the first
        # close_equity inside [max(start, first_ledger_date), end] (sub_eq.cummax()),
        # whereas global DD uses the full-sample never-reset peak over the same window.
        local_peak = sub_eq.cummax()
        local_dd = (local_peak - sub_eq) / local_peak

        enriched = dict(ep)
        enriched["strategy_window_start"] = window_start
        enriched["strategy_window_end"] = str(sub_eq.index[-1])
        enriched["window_local_dd"] = float(local_dd.max())
        enriched["global_dd"] = float(sub_global_dd.max())
        results.append(enriched)

    return results
