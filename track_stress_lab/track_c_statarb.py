"""Track C Stress Test: Cross-Sectional Stat-Arb / Daily Alpha (49 Industries & Sector ETFs)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from track_stress_lab.common import TRADING_DAYS_PER_YEAR, parse_ken_french_first_table, slice_metrics

IND49_ZIP_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/49_Industry_Portfolios_daily_CSV.zip"
FF5_ZIP_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"


def simulate_xs_strategy(
    asset_returns: pd.DataFrame,
    rf: pd.Series,
    mode: str = "reversal_5d",
    exec_lag: int = 1,
    cost_bps: float = 0.0,
) -> dict[str, Any]:
    """Simulate strictly dollar-neutral (sum w = 0, sum |w| = 1) cross-sectional alpha.

    Modes:
    - `reversal_5d`: negative of trailing 5-day cumulative return (short-term stat-arb reversal)
    - `xs_mom_252_21`: trailing 252-day return skipping most recent 21 days
    """
    if exec_lag < 1:
        raise ValueError("exec_lag must be >= 1 to avoid lookahead")
    if mode not in {"reversal_5d", "xs_mom_252_21"}:
        raise ValueError(f"Unsupported mode: {mode}")

    n_days, n_assets = asset_returns.shape
    mat = asset_returns.to_numpy(dtype=float)
    rf_arr = rf.reindex(asset_returns.index).ffill().bfill().to_numpy(dtype=float)

    weights = np.zeros((n_days, n_assets), dtype=float)
    port_rets = np.empty(n_days, dtype=float)
    turnover_daily = np.zeros(n_days, dtype=float)

    warmup = (5 if mode == "reversal_5d" else 252) + exec_lag
    w_cur = np.zeros(n_assets, dtype=float)

    for t in range(n_days):
        if t < warmup:
            w_tgt = np.zeros(n_assets, dtype=float)
        else:
            sig_end = t - exec_lag + 1  # exec_lag=1 -> end at t (slice [:t], i.e. up to t-1)
            if mode == "reversal_5d":
                window = mat[sig_end - 5 : sig_end]
                raw = -(np.prod(1.0 + window, axis=0) - 1.0)
            else:
                window = mat[sig_end - 252 : sig_end - 21]
                raw = np.prod(1.0 + window, axis=0) - 1.0

            demean = raw - np.mean(raw)
            l1 = float(np.sum(np.abs(demean)))
            w_tgt = (demean / l1) if l1 > 1e-12 else np.zeros(n_assets, dtype=float)

        traded = float(np.sum(np.abs(w_tgt - w_cur)))
        turnover_daily[t] = traded
        cost = traded * (cost_bps * 1e-4)

        weights[t] = w_tgt
        port_rets[t] = rf_arr[t] + float(np.dot(w_tgt, mat[t])) - cost
        w_cur = w_tgt

    return {
        "returns": pd.Series(port_rets, index=asset_returns.index, name=f"{mode}_lag{exec_lag}"),
        "weights": pd.DataFrame(weights, index=asset_returns.index, columns=asset_returns.columns),
        "turnover_ann": float(np.mean(turnover_daily[warmup:]) * TRADING_DAYS_PER_YEAR) if n_days > warmup else 0.0,
    }


def _load_or_fetch_kf(cache_dir: Path, filename: str, url: str) -> pd.DataFrame:
    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_path = cache_dir / filename
    if zip_path.exists():
        raw = zip_path.read_bytes()
    else:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        raw = resp.content
        zip_path.write_bytes(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        txt = zf.read(zf.namelist()[0]).decode("utf-8", errors="replace")
    return parse_ken_french_first_table(txt)


def run_track_c_stress(repo_root: Path) -> dict[str, Any]:
    """Stress test cross-sectional STR (5d) and Industry/Sector Momentum across cost & lag."""
    cache_dir = repo_root / "track_stress_lab/data"
    ff5 = _load_or_fetch_kf(cache_dir, "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip", FF5_ZIP_URL)
    ind49 = _load_or_fetch_kf(cache_dir, "49_Industry_Portfolios_daily_CSV.zip", IND49_ZIP_URL)
    ind49 = ind49.loc[ind49.index >= "1963-07-01"].dropna(axis=1)
    common_ind = ind49.index.intersection(ff5.index).sort_values()
    ind49 = ind49.loc[common_ind]
    rf_ind = ff5.loc[common_ind, "RF"]

    ind_slices = {
        "full_1964_2026": ("1964-07-01", "2026-09-30"),
        "pre2000_1964_1999": ("1964-07-01", "1999-12-31"),
        "modern_2000_2026": ("2000-01-03", "2026-09-30"),
        "crowded_2015_2026": ("2015-01-02", "2026-09-30"),
    }

    ind_results: dict[str, Any] = {}
    for mode in ("reversal_5d", "xs_mom_252_21"):
        for lag in (1, 2):
            for bps in (0.0, 5.0, 10.0):
                if lag == 2 and bps != 0.0:
                    continue
                key = f"ind49_{mode}_lag{lag}_{int(bps)}bps"
                sim = simulate_xs_strategy(ind49, rf_ind, mode=mode, exec_lag=lag, cost_bps=bps)
                ind_results[key] = {
                    "turnover_ann": sim["turnover_ann"],
                    **{sl: slice_metrics(sim["returns"], rf_ind, d0, d1) for sl, (d0, d1) in ind_slices.items()},
                }

    # Tradable US Sector ETFs (2006-01-03 .. 2026-12-01)
    from track_stress_lab.common import fetch_yahoo_closes
    sectors = ["XLF", "XLE", "XLK", "XLV", "XLI", "XLP", "XLU", "XLB", "XLY"]
    px = fetch_yahoo_closes(sectors + ["SHY"], "2006-01-01", cache_dir / "yf_sectors.csv").dropna()
    sec_rets = px[sectors].pct_change().dropna()
    rf_sec = px["SHY"].pct_change().loc[sec_rets.index]
    eval_sec_start = str(sec_rets.index[255])

    sec_slices = {
        "full_2007_2026": (eval_sec_start, "2026-12-31"),
        "recent_2015_2026": ("2015-01-02", "2026-12-31"),
    }
    sec_results: dict[str, Any] = {}
    for mode in ("reversal_5d", "xs_mom_252_21"):
        for lag in (1, 2):
            for bps in (0.0, 5.0, 10.0):
                if lag == 2 and bps != 0.0:
                    continue
                key = f"etf9_{mode}_lag{lag}_{int(bps)}bps"
                sim = simulate_xs_strategy(sec_rets, rf_sec, mode=mode, exec_lag=lag, cost_bps=bps)
                sec_results[key] = {
                    "turnover_ann": sim["turnover_ann"],
                    **{sl: slice_metrics(sim["returns"], rf_sec, d0, d1) for sl, (d0, d1) in sec_slices.items()},
                }

    return {"ind49": ind_results, "sector_etfs_9": sec_results}
