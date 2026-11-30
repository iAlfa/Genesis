"""Drawdown episode finder, Top-3 (+#4) Tie Tripwire, JKM z-test, and DeMiguel CER for Genesis v7."""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from v7.validation import ZERO_STD_EPS, validate_iso_date_index

TIE_TRIPWIRE_EPS: float = 1e-9
_STD_NORMAL = NormalDist(0.0, 1.0)


def compute_episodes_and_tripwire(
    close_equity: pd.Series,
    sample_start_date: str,
    top_k: int = 3,
    initial_peak: float = 1.0,
) -> dict[str, Any]:
    dates = validate_iso_date_index(close_equity.index, name="close_equity")
    vals = close_equity.to_numpy(dtype=float)
    if not np.isfinite(vals).all() or (vals <= 0.0).any():
        raise ValueError("close_equity must contain strictly positive finite values")

    episodes: list[dict[str, Any]] = []
    peak_val = float(initial_peak)
    peak_date = dates[0]
    in_dd = False
    trough_val = peak_val
    trough_date = dates[0]

    for d, v in zip(dates, vals, strict=True):
        if v >= peak_val:
            if in_dd:
                depth = (peak_val - trough_val) / peak_val
                if trough_date >= sample_start_date and depth > 0.0:
                    episodes.append(
                        {
                            "start_date": peak_date,
                            "trough_date": trough_date,
                            "end_date": d,
                            "peak_value": float(peak_val),
                            "trough_value": float(trough_val),
                            "depth": float(depth),
                            "status": "RECOVERED",
                            "truncated": False,
                        }
                    )
                in_dd = False
            peak_val = float(v)
            peak_date = d
            trough_val = float(v)
            trough_date = d
        else:
            if not in_dd:
                in_dd = True
                trough_val = float(v)
                trough_date = d
            elif v < trough_val:
                trough_val = float(v)
                trough_date = d

    if in_dd:
        depth = (peak_val - trough_val) / peak_val
        if trough_date >= sample_start_date and depth > 0.0:
            episodes.append(
                {
                    "start_date": peak_date,
                    "trough_date": trough_date,
                    "end_date": None,
                    "peak_value": float(peak_val),
                    "trough_value": float(trough_val),
                    "depth": float(depth),
                    "status": "INCOMPLETE",
                    "truncated": True,
                }
            )

    ranked = sorted(episodes, key=lambda ep: (-ep["depth"], ep["start_date"]))
    scope = ranked[: min(len(ranked), top_k + 1)]
    min_adj_diff: float | None = None
    tripped = False
    for i in range(1, len(scope)):
        diff = abs(scope[i - 1]["depth"] - scope[i]["depth"])
        if min_adj_diff is None or diff < min_adj_diff:
            min_adj_diff = diff
        if diff <= TIE_TRIPWIRE_EPS:
            tripped = True

    return {
        "top3_episodes": ranked[:top_k],
        "total_episodes": len(ranked),
        "min_adjacent_depth_diff": min_adj_diff,
        "tripwire_status": "TRIPPED" if tripped else "CLEAR",
    }


def compute_jkm_sharpe_test(ex_a: pd.Series, ex_b: pd.Series) -> dict[str, float]:
    a = ex_a.to_numpy(dtype=float)
    b = ex_b.to_numpy(dtype=float)
    n = len(a)
    if n != len(b) or n < 3:
        return {"delta_sr": 0.0, "z_stat": 0.0, "p_value": 1.0}
    mu_a, mu_b = float(np.mean(a)), float(np.mean(b))
    sd_a, sd_b = float(np.std(a, ddof=1)), float(np.std(b, ddof=1))
    if sd_a <= ZERO_STD_EPS or sd_b <= ZERO_STD_EPS:
        return {"delta_sr": 0.0, "z_stat": 0.0, "p_value": 1.0}
    sr_a, sr_b = mu_a / sd_a, mu_b / sd_b
    rho = float(np.corrcoef(a, b)[0, 1])
    rho = max(-0.999999, min(0.999999, rho))
    theta = (1.0 / float(n)) * (
        2.0 * (1.0 - rho) + 0.5 * (sr_a**2 + sr_b**2 - 2.0 * sr_a * sr_b * (rho**2))
    )
    if theta <= ZERO_STD_EPS:
        return {"delta_sr": (sr_a - sr_b) * math.sqrt(252.0), "z_stat": 0.0, "p_value": 1.0}
    z = (sr_a - sr_b) / math.sqrt(theta)
    p_val = 2.0 * (1.0 - _STD_NORMAL.cdf(abs(z)))
    return {
        "delta_sr": float((sr_a - sr_b) * math.sqrt(252.0)),
        "z_stat": float(z),
        "p_value": float(p_val),
    }


def compute_cer_diff_pp(ex_a: pd.Series, ex_b: pd.Series, gammas: tuple[float, ...] = (2.0, 5.0, 10.0)) -> dict[str, float]:
    a = ex_a.to_numpy(dtype=float)
    b = ex_b.to_numpy(dtype=float)
    mu_a, var_a = float(np.mean(a)) * 252.0, float(np.var(a, ddof=1)) * 252.0
    mu_b, var_b = float(np.mean(b)) * 252.0, float(np.var(b, ddof=1)) * 252.0
    return {f"gamma_{int(g)}": float(((mu_a - 0.5 * g * var_a) - (mu_b - 0.5 * g * var_b)) * 100.0) for g in gammas}
