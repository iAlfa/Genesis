"""Multi-asset portfolio execution engine (`monthly_boyd_l1_topk` + Systemic Crash Valve, SPEC_v9.0.md)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v9.validation import ZERO_STD_EPS, require_finite_float, require_int

VALID_MODES: tuple[str, ...] = ("monthly_boyd_l1_topk", "periodic_21d_exact")


def run_engine_arrays(
    open_mat: np.ndarray,
    close_mat: np.ndarray,
    target_mat: np.ndarray,
    start_idx: int,
    end_idx: int,
    mode: str = "monthly_boyd_l1_topk",
    tau_norm: float = 0.100,
    top_k_norm: int = 2,
    min_trade: float = 0.01,
    crash_valve_thresh: float | None = 0.25,
    tau_crash: float = 0.40,
    top_k_crash: int = 6,
    rebalance_cycle: int = 21,
    rebalance_offset: int = 0,
    cost_rate: float = 0.0003,
    fill_delay: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fast pure-NumPy portfolio loop over [start_idx..end_idx] inclusive.

    Columns 0..N-1 are risky assets; column N is cash.
    Returns (close_equity, close_weights, traded_notional, open_pre_equity, rebalance_flags, traded_legs, crash_flags).
    """
    n_active = end_idx - start_idx + 1
    n_cols = open_mat.shape[1]
    n_risky = n_cols - 1

    eq_out = np.empty(n_active, dtype=float)
    w_out = np.empty((n_active, n_cols), dtype=float)
    trn_out = np.zeros(n_active, dtype=float)
    pre_eq_out = np.empty(n_active, dtype=float)
    reb_flags = np.zeros(n_active, dtype=bool)
    legs_out = np.zeros(n_active, dtype=np.int64)
    crash_flags = np.zeros(n_active, dtype=bool)

    equity = 1.0
    w = np.zeros(n_cols, dtype=float)
    w[n_risky] = 1.0

    for step in range(n_active):
        t = start_idx + step
        sig_idx = t - fill_delay
        tw = target_mat[sig_idx]
        if not np.isfinite(tw).all():
            raise ValueError(f"Non-finite target weights at signal index {sig_idx}")
        if (tw < -1e-9).any() or abs(float(np.sum(tw)) - 1.0) > 1e-6:
            raise ValueError(f"Target weights violate unlevered simplex at signal index {sig_idx}")

        if step == 0:
            open_pre_eq = 1.0
            # DEC-3 / DEC-7: Day-0 enters from USD cash (one-side buy across risky + cash ETFs -> notional = 1.0)
            w_pre = np.zeros(n_cols, dtype=float)
        else:
            o_prev_c = open_mat[t] / close_mat[t - 1]
            gross_on = w * o_prev_c
            port_on = float(np.sum(gross_on))
            if port_on <= 0.0 or not np.isfinite(port_on):
                raise ValueError(f"Non-positive overnight equity factor at idx {t}")
            open_pre_eq = equity * port_on
            w_pre = gross_on / port_on

        pre_eq_out[step] = open_pre_eq
        do_reb = (step == 0) or ((step - rebalance_offset) % rebalance_cycle == 0)

        if step == 0:
            new_w = tw.copy()
            reb_flags[step] = True
        elif do_reb:
            reb_flags[step] = True
            if mode == "periodic_21d_exact":
                new_w = tw.copy()
            else:
                # V9-DEC-1 & V9-DEC-7: Symmetric Boyd L1 Turnover-Budget + Top-K + Systemic Crash Valve
                derisk_need = float(np.sum(w_pre[:n_risky]) - np.sum(tw[:n_risky]))
                is_crash = (crash_valve_thresh is not None) and (derisk_need >= crash_valve_thresh)
                if is_crash:
                    crash_flags[step] = True
                    # Sell-only candidate: never increase any risky weight during a systemic risk-off shock
                    cand = np.minimum(w_pre[:n_risky], tw[:n_risky])
                    tk = top_k_crash
                    tau = tau_crash
                else:
                    cand = w_pre[:n_risky].copy()
                    for i in range(n_risky):
                        tw_i = float(tw[i])
                        wp_i = float(w_pre[i])
                        if tw_i <= ZERO_STD_EPS or abs(tw_i - wp_i) >= min_trade:
                            cand[i] = tw_i
                    tk = top_k_norm
                    tau = tau_norm

                # Deterministic Top-K filter sorted by (-|cand_i - w_pre_i|, i)
                changed = [i for i in range(n_risky) if abs(float(cand[i]) - float(w_pre[i])) > ZERO_STD_EPS]
                if len(changed) > tk:
                    changed.sort(key=lambda idx: (-abs(float(cand[idx]) - float(w_pre[idx])), idx))
                    for idx in changed[tk:]:
                        cand[idx] = w_pre[idx]

                # Buy-only simplex trim if sum(cand) > 1.0 (preserves sells, guarantees feasibility)
                s_cand = float(np.sum(cand))
                if s_cand > 1.0 + ZERO_STD_EPS:
                    excess = s_cand - 1.0
                    buys = np.maximum(0.0, cand - w_pre[:n_risky])
                    s_buys = float(np.sum(buys))
                    if s_buys >= excess - ZERO_STD_EPS and s_buys > ZERO_STD_EPS:
                        cand = cand - excess * (buys / s_buys)
                        cand = np.maximum(0.0, cand)
                    else:
                        cand = cand / s_cand

                cand_full = np.empty(n_cols, dtype=float)
                cand_full[:n_risky] = cand
                cand_full[n_risky] = max(0.0, 1.0 - float(np.sum(cand)))

                # Closed-form convex L1 turnover-budget projection onto ||w_new - w_pre||_1 <= tau
                raw_to = float(np.sum(np.abs(cand_full - w_pre)))
                if raw_to > tau:
                    lam = tau / raw_to
                    new_w = w_pre + lam * (cand_full - w_pre)
                else:
                    new_w = cand_full
        else:
            new_w = w_pre

        diffs = np.abs(new_w - w_pre)
        turnover_frac = float(np.sum(diffs))
        if turnover_frac > ZERO_STD_EPS:
            trn_out[step] = turnover_frac * open_pre_eq
            legs_out[step] = int(np.sum(diffs > 1e-9))
            open_post_eq = open_pre_eq * (1.0 - cost_rate * turnover_frac)
        else:
            open_post_eq = open_pre_eq
            new_w = w_pre

        if open_post_eq <= 0.0 or not np.isfinite(open_post_eq):
            raise ValueError(f"Equity wiped out at idx {t}")

        c_over_o = close_mat[t] / open_mat[t]
        gross_intra = new_w * c_over_o
        port_intra = float(np.sum(gross_intra))
        if port_intra <= 0.0 or not np.isfinite(port_intra):
            raise ValueError(f"Non-positive intraday equity factor at idx {t}")

        equity = open_post_eq * port_intra
        w = gross_intra / port_intra
        eq_out[step] = equity
        w_out[step] = w

    return eq_out, w_out, trn_out, pre_eq_out, reb_flags, legs_out, crash_flags


def run_portfolio_engine(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    target_weights: pd.DataFrame,
    active_start: str,
    active_end: str,
    mode: str = "monthly_boyd_l1_topk",
    tau_norm: float = 0.100,
    top_k_norm: int = 2,
    min_trade: float = 0.01,
    crash_valve_thresh: float | None = 0.25,
    tau_crash: float = 0.40,
    top_k_crash: int = 6,
    rebalance_cycle: int = 21,
    rebalance_offset: int = 0,
    cost_rate: float = 0.0003,
    fill_delay: int = 1,
) -> dict[str, Any]:
    if mode not in VALID_MODES:
        raise ValueError(f"Invalid mode '{mode}'; expected one of {VALID_MODES}")
    if not risky_tickers:
        raise ValueError("risky_tickers must be non-empty")
    if cash_ticker in risky_tickers:
        raise ValueError(f"cash_ticker '{cash_ticker}' must be disjoint from risky_tickers")

    tn = require_finite_float(tau_norm, "tau_norm", min_val=0.0, strict_min=True, max_val=2.0)
    tkn = require_int(top_k_norm, "top_k_norm", min_val=1)
    mt = require_finite_float(min_trade, "min_trade", min_val=0.0, max_val=1.0)
    cvt = (
        require_finite_float(crash_valve_thresh, "crash_valve_thresh", min_val=0.0, strict_min=True, max_val=1.0)
        if crash_valve_thresh is not None
        else None
    )
    tc = require_finite_float(tau_crash, "tau_crash", min_val=0.0, strict_min=True, max_val=2.0)
    tkc = require_int(top_k_crash, "top_k_crash", min_val=1)
    rc = require_int(rebalance_cycle, "rebalance_cycle", min_val=1)
    ro = require_int(rebalance_offset, "rebalance_offset", min_val=0)
    cr = require_finite_float(cost_rate, "cost_rate", min_val=0.0, max_val=0.10)
    fd = require_int(fill_delay, "fill_delay", min_val=1)

    all_cols = [*list(risky_tickers), cash_ticker]
    ref_idx = frames[all_cols[0]].index
    for t in all_cols[1:]:
        if not frames[t].index.equals(ref_idx):
            raise ValueError(f"Date index mismatch on {t}")
    if not target_weights.index.equals(ref_idx):
        raise ValueError("target_weights index must match frames date index")
    if list(target_weights.columns) != all_cols:
        raise ValueError(f"target_weights columns {list(target_weights.columns)} != {all_cols}")

    dates = ref_idx.astype(str).tolist()
    act_indices = [i for i, d in enumerate(dates) if active_start <= d <= active_end]
    if len(act_indices) < 2:
        raise ValueError(f"Insufficient active dates in [{active_start}..{active_end}]")
    start_idx, end_idx = act_indices[0], act_indices[-1]
    if start_idx < fd:
        raise ValueError(f"active_start '{active_start}' (idx {start_idx}) < fill_delay {fd}")

    open_mat = np.column_stack([frames[t]["open"].to_numpy(dtype=float) for t in all_cols])
    close_mat = np.column_stack([frames[t]["close"].to_numpy(dtype=float) for t in all_cols])
    if (
        not np.isfinite(open_mat).all()
        or (open_mat <= 0.0).any()
        or not np.isfinite(close_mat).all()
        or (close_mat <= 0.0).any()
    ):
        raise ValueError("Non-finite or non-positive OHLC prices in frames")
    target_mat = target_weights[all_cols].to_numpy(dtype=float)

    eq, w, trn, pre_eq, reb_flags, legs, crash_flags = run_engine_arrays(
        open_mat,
        close_mat,
        target_mat,
        start_idx,
        end_idx,
        mode=mode,
        tau_norm=tn,
        top_k_norm=tkn,
        min_trade=mt,
        crash_valve_thresh=cvt,
        tau_crash=tc,
        top_k_crash=tkc,
        rebalance_cycle=rc,
        rebalance_offset=ro,
        cost_rate=cr,
        fill_delay=fd,
    )

    act_idx = pd.Index(dates[start_idx : end_idx + 1], name="date")
    ledger = pd.DataFrame(
        {
            "open_pre_equity": pre_eq,
            "close_equity": eq,
            "traded_notional": trn,
            "rebalance_flag": reb_flags,
            "traded_legs": legs,
            "crash_valve_flag": crash_flags,
        },
        index=act_idx,
    )
    return {
        "equity": pd.Series(eq, index=act_idx, name="equity"),
        "weights": pd.DataFrame(w, index=act_idx, columns=all_cols),
        "ledger": ledger,
        "total_turnover": float(np.sum(trn / pre_eq)),
        "total_ongoing_legs": int(np.sum(legs[1:])),
        "crash_valve_count": int(np.sum(crash_flags)),
    }
