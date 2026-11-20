"""Pre-registered informational diagnostics C1-C5 for Genesis v2 (Session 4).

Implements Diagnostics C1a, C1b, C2, C3, C4, and C5 strictly as informational outputs
(cannot alter the Criterion 1-5 / Diagnostic C7 verdict in v2/scorer.py).
All kill-switch runs use a fresh KillSwitchPolicy per run via make_kill_switch_policy (R-1).
All public entrypoints accept optional in-memory DataFrames so Phase 4A synthetic tests
never read real CSV data from disk.
"""

from __future__ import annotations

import math
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd

from v2.data_loader import DEFAULT_DATA_DIR, EXPECTED_ADJ_COLUMNS, load_aligned_data, verify_manifest_hashes
from v2.kill_switch import KillSwitchPolicy
from v2.metrics import (
    compute_annualized_turnover,
    compute_annualized_vol,
    compute_avg_spy_exposure,
    compute_cagr,
    compute_daily_returns,
    compute_ledger_metrics,
    compute_max_drawdown,
    compute_sharpe_ratio,
    compute_trigger_count,
)
from v2.portfolio_engine import run_portfolio_engine
from v2.scorer import (
    CENTER_K,
    CENTER_N,
    CENTER_TARGET_VOL,
    GRID_KS,
    GRID_NS,
    GRID_TARGET_VOLS,
    is_incomplete_episode,
)
from v2.vol_signal import compute_vol_target_weights

EULER_MASCHERONI_GAMMA: float = 0.5772156649015329
DEFAULT_TRIAL_COUNTS: tuple[int, ...] = (27, 39, 68)
DEFAULT_C4_SLICES: tuple[tuple[str, str], ...] = (
    ("2002-08-01", "2009-12-31"),
    ("2010-01-01", "2019-12-31"),
    ("2020-01-01", "2026-11-05"),
)


def make_kill_switch_policy(
    k: float,
    pause_days: int = 21,
    initial_peak: float = 1.0,
) -> KillSwitchPolicy:
    """Factory returning a fresh KillSwitchPolicy instance for a single run (R-1)."""
    return KillSwitchPolicy(k, pause_days=pause_days, initial_peak=initial_peak)


def _extract_spy_close_series(spy_adj: pd.DataFrame) -> pd.Series:
    """Return SPY adjusted close Series indexed by date string."""
    if "date" in spy_adj.columns:
        out = spy_adj.set_index("date")["close"].astype(float)
    else:
        out = spy_adj["close"].astype(float)
    out.index = out.index.astype(str)
    return out


def _extract_date_strings(df: pd.DataFrame) -> pd.Index:
    """Return string date index/column values from a price DataFrame."""
    if "date" in df.columns:
        return pd.Index(df["date"].astype(str))
    return pd.Index(df.index.astype(str))


def _load_or_align_adj(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_date: str = "2002-08",
    min_warmup_returns: int = 60,
    verify_hashes: bool = True,
    spy_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Load and align SPY/SHY adjusted tables from memory or disk without CSV round-trips."""
    if (spy_adj_df is None) != (shy_adj_df is None):
        raise ValueError("Provide both spy_adj_df and shy_adj_df, or neither")
    if spy_adj_df is not None and shy_adj_df is not None:
        return load_aligned_data(
            start_month=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=False,
            spy_adj_df=spy_adj_df,
            shy_adj_df=shy_adj_df,
        )
    return load_aligned_data(
        data_dir=data_dir,
        start_month=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=verify_hashes,
    )


def run_diagnostic_c1a(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_date: str = "2002-08",
    target_vols: tuple[float, ...] = GRID_TARGET_VOLS,
    windows: tuple[int, ...] = GRID_NS,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    min_warmup_returns: int = 60,
    verify_hashes: bool = True,
    spy_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Diagnostic C1a: Vol rule only, no kill switch across 9 (target_vol, N) pairs."""
    aligned = _load_or_align_adj(
        data_dir=data_dir,
        start_date=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=verify_hashes,
        spy_adj_df=spy_adj_df,
        shy_adj_df=shy_adj_df,
    )
    spy_adj = aligned["spy_adj"]
    shy_adj = aligned["shy_adj"]
    spy_close_series = _extract_spy_close_series(spy_adj)

    summary_rows: list[dict[str, float | int]] = []
    ledgers: dict[tuple[float, int], pd.DataFrame] = {}

    for tv in target_vols:
        for n_val in windows:
            target_w = compute_vol_target_weights(spy_close_series, float(tv), int(n_val))[
                "target_spy_weight"
            ]
            ledger = run_portfolio_engine(
                spy_adj,
                shy_adj,
                target_w,
                start_date=start_date,
                rebalance_buffer=0.05,
                cost_rate=cost_rate,
                initial_equity=initial_equity,
                fill_delay=fill_delay,
                kill_switch_policy=None,
            )
            metrics = compute_ledger_metrics(
                ledger, initial_equity=initial_equity, initial_peak=initial_equity
            )
            key = (float(tv), int(n_val))
            ledgers[key] = ledger
            summary_rows.append(
                {
                    "target_vol": float(tv),
                    "N": int(n_val),
                    "cagr": float(metrics["cagr"]),
                    "annualized_vol": float(metrics["annualized_vol"]),
                    "sharpe_ratio": float(metrics["sharpe_ratio"]),
                    "max_dd": float(metrics["max_dd"]),
                    "annualized_turnover": float(metrics["annualized_turnover"]),
                    "avg_spy_exposure": float(metrics["avg_spy_exposure"]),
                }
            )

    return {
        "summary": summary_rows,
        "summary_df": pd.DataFrame(summary_rows),
        "ledgers": ledgers,
    }


def run_diagnostic_c1b(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_date: str = "2002-08",
    k_values: tuple[float, ...] = GRID_KS,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    pause_days: int = 21,
    min_warmup_returns: int = 60,
    verify_hashes: bool = True,
    spy_adj_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Diagnostic C1b: Kill switch only on 100% SPY target across K in (0.07, 0.08, 0.09)."""
    aligned = _load_or_align_adj(
        data_dir=data_dir,
        start_date=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=verify_hashes,
        spy_adj_df=spy_adj_df,
        shy_adj_df=shy_adj_df,
    )
    spy_adj = aligned["spy_adj"]
    shy_adj = aligned["shy_adj"]
    date_index = _extract_date_strings(spy_adj)
    const_w = pd.Series(1.0, index=date_index, dtype=float)

    summary_rows: list[dict[str, float | int | bool]] = []
    ledgers: dict[float, pd.DataFrame] = {}

    for k_val in k_values:
        kf = float(k_val)
        ledger = run_portfolio_engine(
            spy_adj,
            shy_adj,
            const_w,
            start_date=start_date,
            rebalance_buffer=0.05,
            cost_rate=cost_rate,
            initial_equity=initial_equity,
            fill_delay=fill_delay,
            kill_switch_policy=make_kill_switch_policy(
                kf, pause_days=pause_days, initial_peak=initial_equity
            ),
        )
        metrics = compute_ledger_metrics(
            ledger, initial_equity=initial_equity, initial_peak=initial_equity
        )
        incomplete = is_incomplete_episode(
            ledger,
            K=kf,
            fill_delay=fill_delay,
            pause_days=pause_days,
            initial_peak=initial_equity,
        )
        ledgers[kf] = ledger
        summary_rows.append(
            {
                "K": kf,
                "cagr": float(metrics["cagr"]),
                "annualized_vol": float(metrics["annualized_vol"]),
                "sharpe_ratio": float(metrics["sharpe_ratio"]),
                "max_dd": float(metrics["max_dd"]),
                "trigger_count": int(metrics["trigger_count"]),
                "avg_spy_exposure": float(metrics["avg_spy_exposure"]),
                "is_incomplete": bool(incomplete),
            }
        )

    return {
        "summary": summary_rows,
        "summary_df": pd.DataFrame(summary_rows),
        "ledgers": ledgers,
    }


def compute_diagnostic_c2(
    ledger: pd.DataFrame,
    K: float,
    target_vol: float,
    fill_delay: int = 1,
    pause_days: int = 21,
    initial_peak: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic C2: Calendar-year realized vol and kill-switch overshoot / reset-chain trough."""
    if not isinstance(ledger, pd.DataFrame) or ledger.empty:
        raise ValueError("ledger must be a non-empty DataFrame")
    required_cols = (
        "close_equity",
        "open_post_equity",
        "kill_active",
        "days_in_pause",
        "operational_peak",
        "operational_drawdown",
        "headline_peak",
    )
    for col in required_cols:
        if col not in ledger.columns:
            raise ValueError(f"ledger is missing required column '{col}' for Diagnostic C2")

    # Verify ledger against fresh KillSwitchPolicy replay and obtain final pending state.
    is_inc = is_incomplete_episode(
        ledger,
        K=K,
        fill_delay=fill_delay,
        pause_days=pause_days,
        initial_peak=initial_peak,
    )
    replay_policy = make_kill_switch_policy(K, pause_days=pause_days, initial_peak=initial_peak)
    for idx_val, row in ledger.iterrows():
        d_str = str(idx_val)
        replay_policy.on_open(d_str, 1.0)
        replay_policy.on_close(d_str, float(row["close_equity"]), fill_delay=fill_delay)

    # 1. Calendar-year realized annualized vol from full-sample daily return series.
    rets = compute_daily_returns(ledger, initial_equity=initial_peak)
    years = rets.index.astype(str).str.slice(0, 4)
    annual_vol_rows: list[dict[str, float | int]] = []
    for year_str in sorted(years.unique()):
        rets_y = rets.loc[years == year_str]
        if len(rets_y) < 2:
            realized_vol = 0.0
        else:
            realized_vol = float(rets_y.std(ddof=1) * np.sqrt(252.0))
        annual_vol_rows.append(
            {
                "year": int(year_str),
                "trading_days": int(len(rets_y)),
                "realized_vol": realized_vol,
                "target_vol": float(target_vol),
                "vol_diff": float(realized_vol - float(target_vol)),
            }
        )

    # 2. Executed kill-switch entry events.
    dates = list(ledger.index.astype(str))
    kill_active = ledger["kill_active"].astype(bool).to_numpy()
    days_in_pause = ledger["days_in_pause"].astype(int).to_numpy()
    op_dd = ledger["operational_drawdown"].astype(float).to_numpy()
    op_peak = ledger["operational_peak"].astype(float).to_numpy()
    head_peak = ledger["headline_peak"].astype(float).to_numpy()
    open_post_eq = ledger["open_post_equity"].astype(float).to_numpy()
    close_eq = ledger["close_equity"].astype(float).to_numpy()

    events: list[dict[str, Any]] = []
    n_rows = len(ledger)
    for i in range(n_rows):
        if bool(kill_active[i]) and int(days_in_pause[i]) == 1:
            t_idx = i - int(fill_delay)
            if t_idx < 0:
                raise ValueError(
                    f"Pause Day 1 entry at row {i} ({dates[i]}) precedes fill_delay={fill_delay}"
                )
            trigger_close_op_dd = float(op_dd[t_idx])
            op_peak_t = float(op_peak[t_idx])
            post_entry_open_dd = float((op_peak_t - float(open_post_eq[i])) / op_peak_t)
            single_event_overshoot_dd = float(post_entry_open_dd - trigger_close_op_dd)

            pre_peak = float(head_peak[t_idx])
            recovered = False
            end_scan_idx = n_rows - 1
            for j in range(t_idx + 1, n_rows):
                if float(close_eq[j]) >= pre_peak:
                    recovered = True
                    end_scan_idx = j
                    break

            chain_slice = close_eq[t_idx : end_scan_idx + 1]
            chain_trough_dd = float(((pre_peak - chain_slice) / pre_peak).max())

            events.append(
                {
                    "status": "EXECUTED",
                    "trigger_date": dates[t_idx],
                    "entry_date": dates[i],
                    "recovery_date": dates[end_scan_idx] if recovered else None,
                    "trigger_close_op_dd": trigger_close_op_dd,
                    "post_entry_open_dd": post_entry_open_dd,
                    "single_event_overshoot_dd": single_event_overshoot_dd,
                    "pre_trigger_headline_peak": pre_peak,
                    "chain_trough_dd": chain_trough_dd,
                    "recovered": recovered,
                }
            )

    # 3. Pending end-of-data trigger with no entry row.
    if is_inc and (not bool(kill_active[-1])) and (replay_policy._opens_until_entry > 0):
        last_head_peak = float(head_peak[-1])
        events.append(
            {
                "status": "PENDING_END_OF_DATA",
                "trigger_date": dates[-1],
                "entry_date": None,
                "recovery_date": None,
                "trigger_close_op_dd": float(op_dd[-1]),
                "post_entry_open_dd": float("nan"),
                "single_event_overshoot_dd": float("nan"),
                "pre_trigger_headline_peak": last_head_peak,
                "chain_trough_dd": float((last_head_peak - float(close_eq[-1])) / last_head_peak),
                "recovered": False,
            }
        )

    finite_overshoots = [
        float(ev["single_event_overshoot_dd"])
        for ev in events
        if np.isfinite(ev["single_event_overshoot_dd"])
    ]
    largest_single_event_overshoot_dd = (
        float(max(finite_overshoots)) if finite_overshoots else 0.0
    )
    worst_reset_chain_dd = (
        float(max(float(ev["chain_trough_dd"]) for ev in events)) if events else 0.0
    )

    return {
        "annual_realized_vol": annual_vol_rows,
        "events": events,
        "trigger_event_count": len(events),
        "largest_single_event_overshoot_dd": largest_single_event_overshoot_dd,
        "worst_reset_chain_dd": worst_reset_chain_dd,
        "is_incomplete": bool(is_inc),
    }


def run_diagnostic_c3(
    data_dir: Path | str = DEFAULT_DATA_DIR,
    start_date: str = "2002-08",
    target_vols: tuple[float, ...] = GRID_TARGET_VOLS,
    windows: tuple[int, ...] = GRID_NS,
    k_values: tuple[float, ...] = GRID_KS,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    pause_days: int = 21,
    min_warmup_returns: int = 60,
    verify_hashes: bool = True,
    spy_adj_df: pd.DataFrame | None = None,
    shy_raw_df: pd.DataFrame | None = None,
    shy_adj_df: pd.DataFrame | None = None,
    base_cagrs: dict[tuple[float, int, float], float] | None = None,
) -> dict[str, Any]:
    """Diagnostic C3: Cash-leg bound across all 27 variants using SHY raw prices."""
    if (spy_adj_df is None) != (shy_raw_df is None):
        raise ValueError("Provide both spy_adj_df and shy_raw_df, or neither")

    if spy_adj_df is None and shy_raw_df is None:
        base_dir = Path(data_dir)
        if verify_hashes:
            verify_manifest_hashes(base_dir)
        spy_in = pd.read_csv(base_dir / "spy_daily_adj.csv")
        shy_raw_in = pd.read_csv(base_dir / "shy_daily_raw.csv")
        if base_cagrs is None and shy_adj_df is None:
            shy_adj_for_base = pd.read_csv(base_dir / "shy_daily_adj.csv")
        else:
            shy_adj_for_base = shy_adj_df
    else:
        spy_in = spy_adj_df
        shy_raw_in = shy_raw_df
        shy_adj_for_base = shy_adj_df

    missing_cols = [c for c in EXPECTED_ADJ_COLUMNS if c not in shy_raw_in.columns]
    if missing_cols:
        raise ValueError(f"shy_raw_df missing required columns: {missing_cols}")
    shy_raw_6col = shy_raw_in[EXPECTED_ADJ_COLUMNS].copy()

    aligned_raw = load_aligned_data(
        start_month=start_date,
        min_warmup_returns=min_warmup_returns,
        verify_hashes=False,
        spy_adj_df=spy_in,
        shy_adj_df=shy_raw_6col,
    )
    spy_adj = aligned_raw["spy_adj"]
    shy_raw_aligned = aligned_raw["shy_adj"]
    spy_close_series = _extract_spy_close_series(spy_adj)

    resolved_base_cagrs: dict[tuple[float, int, float], float] = {}
    if base_cagrs is not None:
        resolved_base_cagrs = dict(base_cagrs)
    elif shy_adj_for_base is not None:
        aligned_adj = load_aligned_data(
            start_month=start_date,
            min_warmup_returns=min_warmup_returns,
            verify_hashes=False,
            spy_adj_df=spy_in,
            shy_adj_df=shy_adj_for_base,
        )
        for tv in target_vols:
            for n_val in windows:
                tw_base = compute_vol_target_weights(spy_close_series, float(tv), int(n_val))[
                    "target_spy_weight"
                ]
                for k_val in k_values:
                    led_base = run_portfolio_engine(
                        aligned_adj["spy_adj"],
                        aligned_adj["shy_adj"],
                        tw_base,
                        start_date=start_date,
                        rebalance_buffer=0.05,
                        cost_rate=cost_rate,
                        initial_equity=initial_equity,
                        fill_delay=fill_delay,
                        kill_switch_policy=make_kill_switch_policy(
                            float(k_val), pause_days=pause_days, initial_peak=initial_equity
                        ),
                    )
                    resolved_base_cagrs[(float(tv), int(n_val), float(k_val))] = compute_cagr(
                        led_base, initial_equity=initial_equity
                    )

    summary_rows: list[dict[str, float | int | bool]] = []
    ledgers: dict[tuple[float, int, float], pd.DataFrame] = {}

    for tv in target_vols:
        for n_val in windows:
            target_w = compute_vol_target_weights(spy_close_series, float(tv), int(n_val))[
                "target_spy_weight"
            ]
            for k_val in k_values:
                kf = float(k_val)
                key = (float(tv), int(n_val), kf)
                ledger_raw = run_portfolio_engine(
                    spy_adj,
                    shy_raw_aligned,
                    target_w,
                    start_date=start_date,
                    rebalance_buffer=0.05,
                    cost_rate=cost_rate,
                    initial_equity=initial_equity,
                    fill_delay=fill_delay,
                    kill_switch_policy=make_kill_switch_policy(
                        kf, pause_days=pause_days, initial_peak=initial_equity
                    ),
                )
                cagr_raw = compute_cagr(ledger_raw, initial_equity=initial_equity)
                max_dd_raw = compute_max_drawdown(ledger_raw, initial_peak=initial_equity)
                trig_count = compute_trigger_count(ledger_raw)
                incomplete = is_incomplete_episode(
                    ledger_raw,
                    K=kf,
                    fill_delay=fill_delay,
                    pause_days=pause_days,
                    initial_peak=initial_equity,
                )
                if key in resolved_base_cagrs:
                    cagr_diff_pp = float((resolved_base_cagrs[key] - cagr_raw) * 100.0)
                else:
                    cagr_diff_pp = float("nan")

                ledgers[key] = ledger_raw
                summary_rows.append(
                    {
                        "target_vol": float(tv),
                        "N": int(n_val),
                        "K": kf,
                        "cagr_raw_shy": float(cagr_raw),
                        "max_dd_raw_shy": float(max_dd_raw),
                        "cagr_diff_pp": cagr_diff_pp,
                        "trigger_count": int(trig_count),
                        "is_incomplete": bool(incomplete),
                    }
                )

    return {
        "summary": summary_rows,
        "summary_df": pd.DataFrame(summary_rows),
        "ledgers": ledgers,
    }


def _compute_rebased_slice_metrics(
    full_ledger: pd.DataFrame,
    slice_start: str,
    slice_end: str,
    initial_equity: float = 1.0,
) -> dict[str, float | int | str]:
    """Slice full_ledger to [slice_start, slice_end] and compute Method A rebased metrics."""
    if not isinstance(full_ledger, pd.DataFrame) or full_ledger.empty:
        raise ValueError("full_ledger must be a non-empty DataFrame")
    dates = full_ledger.index.astype(str)
    mask = (dates >= slice_start) & (dates <= slice_end)
    if not mask.any():
        raise ValueError(f"No ledger rows found in slice [{slice_start}, {slice_end}]")

    sub_ledger = full_ledger.loc[mask]
    first_pos = int(np.flatnonzero(mask)[0])
    if first_pos == 0:
        v0_slice = float(initial_equity)
    else:
        v0_slice = float(full_ledger["close_equity"].iloc[first_pos - 1])

    return {
        "first_date": str(sub_ledger.index[0]),
        "last_date": str(sub_ledger.index[-1]),
        "trading_days": int(len(sub_ledger)),
        "v0_slice": v0_slice,
        "cagr": compute_cagr(sub_ledger, initial_equity=v0_slice),
        "annualized_vol": compute_annualized_vol(sub_ledger, initial_equity=v0_slice),
        "sharpe_ratio": compute_sharpe_ratio(sub_ledger, initial_equity=v0_slice),
        "max_dd": compute_max_drawdown(sub_ledger, initial_peak=v0_slice),
    }


def compute_diagnostic_c4(
    strategy_ledger: pd.DataFrame,
    benchmark_ledger: pd.DataFrame,
    slices: tuple[tuple[str, str], ...] = DEFAULT_C4_SLICES,
    initial_equity: float = 1.0,
) -> dict[str, Any]:
    """Diagnostic C4: Sub-period descriptive table with Method A rebasing."""
    rows: list[dict[str, float | int | str]] = []
    for slice_start, slice_end in slices:
        strat_m = _compute_rebased_slice_metrics(
            strategy_ledger, slice_start, slice_end, initial_equity=initial_equity
        )
        bench_m = _compute_rebased_slice_metrics(
            benchmark_ledger, slice_start, slice_end, initial_equity=initial_equity
        )
        rows.append(
            {
                "slice_start": slice_start,
                "slice_end": slice_end,
                "first_date": strat_m["first_date"],
                "last_date": strat_m["last_date"],
                "trading_days": strat_m["trading_days"],
                "strategy_v0_slice": strat_m["v0_slice"],
                "strategy_cagr": strat_m["cagr"],
                "strategy_vol": strat_m["annualized_vol"],
                "strategy_sharpe": strat_m["sharpe_ratio"],
                "strategy_max_dd": strat_m["max_dd"],
                "benchmark_v0_slice": bench_m["v0_slice"],
                "benchmark_cagr": bench_m["cagr"],
                "benchmark_vol": bench_m["annualized_vol"],
                "benchmark_sharpe": bench_m["sharpe_ratio"],
                "benchmark_max_dd": bench_m["max_dd"],
            }
        )

    return {
        "slices": rows,
        "summary_df": pd.DataFrame(rows),
    }


def compute_return_moments_and_daily_sharpe(
    daily_returns: pd.Series | np.ndarray,
) -> dict[str, float | int]:
    """Compute daily non-annualized Sharpe (ddof=1) and population central moments (ddof=0)."""
    r = np.asarray(daily_returns, dtype=float)
    if r.ndim != 1 or len(r) < 2:
        raise ValueError("daily_returns must be a 1D array with at least 2 observations")
    if not np.isfinite(r).all():
        raise ValueError("daily_returns must contain only finite values")

    t_obs = int(len(r))
    mean_r = float(np.mean(r))
    std_r = float(np.std(r, ddof=1))
    if std_r <= 0.0:
        raise ValueError("daily_returns sample standard deviation must be > 0")
    sr_daily = float(mean_r / std_r)

    d = r - mean_r
    m2 = float(np.mean(d ** 2))
    if m2 <= 0.0:
        raise ValueError("daily_returns second central moment must be > 0")
    m3 = float(np.mean(d ** 3))
    m4 = float(np.mean(d ** 4))

    gamma_3 = float(m3 / (m2 ** 1.5))
    gamma_4 = float(m4 / (m2 ** 2))

    return {
        "T": t_obs,
        "sr_daily": sr_daily,
        "gamma_3": gamma_3,
        "gamma_4": gamma_4,
    }


def compute_deflated_sharpe_ratio(
    sr_hat: float,
    v_sr: float,
    t_obs: int,
    gamma_3: float,
    gamma_4: float,
    m_trials: int,
) -> dict[str, float | int]:
    """Compute Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio using stdlib NormalDist."""
    if m_trials < 2:
        raise ValueError(f"m_trials must be >= 2, got {m_trials}")
    if t_obs < 2:
        raise ValueError(f"t_obs must be >= 2, got {t_obs}")
    if v_sr < 0.0:
        raise ValueError(f"v_sr must be >= 0, got {v_sr}")
    if gamma_4 < 1.0:
        raise ValueError(f"non-excess kurtosis gamma_4 must be >= 1.0, got {gamma_4}")

    nd = NormalDist()
    p1 = 1.0 - 1.0 / float(m_trials)
    p2 = 1.0 - 1.0 / (float(m_trials) * math.e)
    sr_0 = math.sqrt(float(v_sr)) * (
        (1.0 - EULER_MASCHERONI_GAMMA) * nd.inv_cdf(p1)
        + EULER_MASCHERONI_GAMMA * nd.inv_cdf(p2)
    )

    denom_sq = (
        1.0
        - float(gamma_3) * float(sr_hat)
        + ((float(gamma_4) - 1.0) / 4.0) * (float(sr_hat) ** 2)
    )
    if denom_sq <= 0.0:
        raise ValueError(f"DSR denominator variance term must be > 0, got {denom_sq}")

    z_stat = ((float(sr_hat) - sr_0) * math.sqrt(float(t_obs - 1))) / math.sqrt(denom_sq)
    dsr = float(nd.cdf(z_stat))

    return {
        "m_trials": int(m_trials),
        "sr_0": float(sr_0),
        "z_stat": float(z_stat),
        "dsr": dsr,
    }


def compute_diagnostic_c5(
    base_ledgers: dict[tuple[float, int, float], pd.DataFrame],
    trial_counts: tuple[int, ...] = DEFAULT_TRIAL_COUNTS,
    initial_equity: float = 1.0,
    center_key: tuple[float, int, float] = (CENTER_TARGET_VOL, CENTER_N, CENTER_K),
) -> dict[str, Any]:
    """Diagnostic C5: Overfitting log & Deflated Sharpe Ratio across M=(27, 39, 68)."""
    if len(base_ledgers) != 27:
        raise ValueError(f"base_ledgers must contain all 27 variants, got {len(base_ledgers)}")
    if center_key not in base_ledgers:
        raise ValueError(f"center_key {center_key} missing from base_ledgers")

    stats_by_key: dict[tuple[float, int, float], dict[str, float | int]] = {}
    sr_values: list[float] = []
    for key in sorted(base_ledgers.keys()):
        rets = compute_daily_returns(base_ledgers[key], initial_equity=initial_equity)
        st = compute_return_moments_and_daily_sharpe(rets)
        stats_by_key[key] = st
        sr_values.append(float(st["sr_daily"]))

    v_sr = float(np.var(np.asarray(sr_values, dtype=float), ddof=1))
    best_key = max(sorted(stats_by_key.keys()), key=lambda k: float(stats_by_key[k]["sr_daily"]))

    def _eval_target(key: tuple[float, int, float]) -> dict[str, Any]:
        st = stats_by_key[key]
        dsr_by_m = {
            int(m): compute_deflated_sharpe_ratio(
                sr_hat=float(st["sr_daily"]),
                v_sr=v_sr,
                t_obs=int(st["T"]),
                gamma_3=float(st["gamma_3"]),
                gamma_4=float(st["gamma_4"]),
                m_trials=int(m),
            )
            for m in trial_counts
        }
        return {
            "variant": {"target_vol": key[0], "N": key[1], "K": key[2]},
            "T": int(st["T"]),
            "sr_daily": float(st["sr_daily"]),
            "gamma_3": float(st["gamma_3"]),
            "gamma_4": float(st["gamma_4"]),
            "dsr_by_m": dsr_by_m,
        }

    return {
        "v_sr": v_sr,
        "trial_counts": [int(m) for m in trial_counts],
        "best_variant": _eval_target(best_key),
        "center_variant": _eval_target(center_key),
        "trial_breakdown": {
            "M_27": {"total": 27, "base_grid": 27},
            "M_39": {"total": 39, "base_grid": 27, "c1a_vol_only": 9, "c1b_ks_only": 3},
            "M_68": {
                "total": 68,
                "base_grid": 27,
                "c1a_vol_only": 9,
                "c1b_ks_only": 3,
                "centre_stress": 2,
                "c3_cash_leg_bound": 27,
                "note": "Centre whipsaw run equals C1a (0.10, 40) and is not double-counted.",
            },
            "excluded_caveat": (
                "spy_mean_reversion_bot (hourly SPY mean reversion, 2016-01-01 to 2026-11-03) "
                "is a different strategy and is NOT added to M; disclosed as a caveat due to "
                "~11-year sample overlap."
            ),
        },
    }
