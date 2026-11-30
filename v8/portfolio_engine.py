"""Multi-asset portfolio execution engine with monthly_carver_prop_edge and periodic_21d_exact (SPEC_v8.0.md)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from v8.validation import ZERO_STD_EPS, require_finite_float, require_int

VALID_MODES: tuple[str, ...] = ("monthly_carver_prop_edge", "periodic_21d_exact")


def run_engine_arrays(
    open_mat: np.ndarray,
    close_mat: np.ndarray,
    target_mat: np.ndarray,
    start_idx: int,
    end_idx: int,
    mode: str = "monthly_carver_prop_edge",
    prop_buffer: float = 0.50,
    min_trade: float = 0.02,
    rebalance_cycle: int = 21,
    rebalance_offset: int = 0,
    cost_rate: float = 0.0003,
    fill_delay: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fast pure-NumPy portfolio loop over [start_idx..end_idx] inclusive.

    Columns 0..N-1 are risky assets; column N is cash.
    Returns (close_equity, close_weights, traded_notional, open_pre_equity, rebalance_flags, traded_legs).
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

    equity = 1.0
    w = np.zeros(n_cols, dtype=float)
    w[n_risky] = 1.0

    for step in range(n_active):
        t = start_idx + step
        sig_idx = t - fill_delay
        tw = target_mat[sig_idx]
        if not np.isfinite(tw).all():
            raise ValueError(f"Non-finite target weights at signal index {sig_idx}")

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
                # V8-DEC-1 & V8-DEC-7: monthly_carver_prop_edge
                nw = np.empty(n_risky, dtype=float)
                for i in range(n_risky):
                    tw_i = float(tw[i])
                    wp_i = float(w_pre[i])
                    if tw_i <= ZERO_STD_EPS:
                        # Clean zero-exit: unconditional bypass of min_trade floor
                        nw[i] = 0.0
                    else:
                        lo_b = (1.0 - prop_buffer) * tw_i
                        hi_b = (1.0 + prop_buffer) * tw_i
                        if wp_i < lo_b:
                            cand = lo_b
                        elif wp_i > hi_b:
                            cand = hi_b
                        else:
                            cand = wp_i
                        nw[i] = cand if abs(cand - wp_i) >= min_trade else wp_i

                # Buy-only simplex cap (theorem: sum(buys) >= excess when sum(w_pre_risky) <= 1.0)
                s_nw = float(np.sum(nw))
                if s_nw > 1.0 + ZERO_STD_EPS:
                    excess = s_nw - 1.0
                    buys = np.maximum(0.0, nw - w_pre[:n_risky])
                    s_buys = float(np.sum(buys))
                    if s_buys >= excess - ZERO_STD_EPS and s_buys > ZERO_STD_EPS:
                        nw = nw - excess * (buys / s_buys)
                        nw = np.maximum(0.0, nw)
                    else:
                        nw = nw / s_nw

                new_w = np.empty(n_cols, dtype=float)
                new_w[:n_risky] = nw
                new_w[n_risky] = max(0.0, 1.0 - float(np.sum(nw)))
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

    return eq_out, w_out, trn_out, pre_eq_out, reb_flags, legs_out


def run_portfolio_engine(
    frames: dict[str, pd.DataFrame],
    risky_tickers: tuple[str, ...],
    cash_ticker: str,
    target_weights: pd.DataFrame,
    active_start: str,
    active_end: str,
    mode: str = "monthly_carver_prop_edge",
    prop_buffer: float = 0.50,
    min_trade: float = 0.02,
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

    pb = require_finite_float(prop_buffer, "prop_buffer", min_val=0.0, max_val=1.0)
    mt = require_finite_float(min_trade, "min_trade", min_val=0.0, max_val=1.0)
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
    target_mat = target_weights[all_cols].to_numpy(dtype=float)

    eq, w, trn, pre_eq, reb_flags, legs = run_engine_arrays(
        open_mat, close_mat, target_mat, start_idx, end_idx,
        mode=mode, prop_buffer=pb, min_trade=mt,
        rebalance_cycle=rc, rebalance_offset=ro, cost_rate=cr, fill_delay=fd,
    )

    act_idx = pd.Index(dates[start_idx : end_idx + 1], name="date")
    ledger = pd.DataFrame(
        {
            "open_pre_equity": pre_eq,
            "close_equity": eq,
            "traded_notional": trn,
            "rebalance_flag": reb_flags,
            "traded_legs": legs,
        },
        index=act_idx,
    )
    return {
        "equity": pd.Series(eq, index=act_idx, name="equity"),
        "weights": pd.DataFrame(w, index=act_idx, columns=all_cols),
        "ledger": ledger,
        "total_turnover": float(np.sum(trn / pre_eq)),
        "total_ongoing_legs": int(np.sum(legs[1:])),
    }
