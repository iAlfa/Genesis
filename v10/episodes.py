"""Drawdown episode finder (V0=1.0 peak anchor) and Top-3 (+#4) tie tripwire for Genesis v10."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

TIE_EPS: float = 1e-9


def analyze_top3_episodes(equity: pd.Series) -> dict[str, Any]:
    dates = equity.index.astype(str).tolist()
    eq = equity.to_numpy(dtype=float)
    n = len(eq)
    if n < 2 or not np.isfinite(eq).all() or (eq <= 0.0).any():
        raise ValueError("Invalid equity series for episode analysis")

    episodes: list[dict[str, Any]] = []
    peak_val = max(1.0, float(eq[0]))
    peak_idx = 0
    in_dd = float(eq[0]) < 1.0
    trough_val = float(eq[0])
    trough_idx = 0

    for i in range(1, n):
        v = eq[i]
        if v >= peak_val:
            if in_dd:
                depth = 1.0 - (trough_val / peak_val)
                if depth > 0.0:
                    episodes.append(
                        {
                            "start_date": dates[peak_idx],
                            "trough_date": dates[trough_idx],
                            "end_date": dates[i],
                            "peak_value": float(peak_val),
                            "trough_value": float(trough_val),
                            "depth": float(depth),
                            "status": "RECOVERED",
                            "truncated": False,
                        }
                    )
                in_dd = False
            peak_val = v
            peak_idx = i
            trough_val = v
            trough_idx = i
        else:
            if not in_dd:
                in_dd = True
                trough_val = v
                trough_idx = i
            elif v < trough_val:
                trough_val = v
                trough_idx = i

    if in_dd:
        depth = 1.0 - (trough_val / peak_val)
        if depth > 0.0:
            episodes.append(
                {
                    "start_date": dates[peak_idx],
                    "trough_date": dates[trough_idx],
                    "end_date": dates[-1],
                    "peak_value": float(peak_val),
                    "trough_value": float(trough_val),
                    "depth": float(depth),
                    "status": "INCOMPLETE",
                    "truncated": True,
                }
            )

    ranked = sorted(episodes, key=lambda ep: ep["depth"], reverse=True)
    top4 = ranked[:4]
    adj_diffs = [abs(top4[k]["depth"] - top4[k + 1]["depth"]) for k in range(len(top4) - 1)]
    min_diff = min(adj_diffs) if adj_diffs else float("inf")
    tripwire = "CLEAR" if min_diff > TIE_EPS else "TRIPPED"
    return {
        "top3_episodes": ranked[:3],
        "total_episodes": len(ranked),
        "min_adjacent_depth_diff": float(min_diff),
        "tripwire_status": tripwire,
    }
