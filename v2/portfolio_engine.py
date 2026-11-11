"""Building Block B3: Daily portfolio engine (fill delay fixed at 1 day, NO kill switch).

Implements Decisions D4, D5, D8, D9, and DEC-3:
- D4: Trade at the next open only if the target weight differs from the current
  drifted weight at the open by strictly more than 5 percentage points (> 0.05).
- D5: Two-step daily accounting:
  (1) Overnight (close t to open t+1, each ETF sleeve scales by open_{t+1} / close_t),
  (2) Rebalance check and transaction cost deduction at open t+1,
  (3) Intraday (open t+1 to close t+1, each ETF sleeve scales by close_{t+1} / open_{t+1}).
  Portfolio equity is marked at the close.
- D8: The first signal is computed at the close before the first trading day of 2002-08;
  the first trade executes at that first trading day's open.
- D9: Transaction costs are charged per side on traded notional on both ETFs
  (default 3 bps = 0.0003 per side; tests also use 6 bps = 0.0006 per side).
- DEC-3: Day one is a trade: the initial allocation at the first open starts from
  V0 = 1.0 before cost and pays the transaction cost at that open.

Cost Convention (Assumption 2)
------------------------------
Transaction costs are deducted directly from portfolio equity at the open when a trade
occurs, and the net post-trade open equity is allocated to the target weights:
1. Day 1 Initial Entry (DEC-3):
   The portfolio begins in cash with initial value V0 = 1.0 at the open of Day 1.
   Entering target SPY weight w_1 and target SHY weight (1 - w_1) buys w_1 * V0 of SPY
   (one side) and (1 - w_1) * V0 of SHY (one side). Because w_1 + (1 - w_1) = 1.0, total
   one-sided ETF notional traded across both ETFs is 1.0 * V0. At per-side cost rate c,
   the Day 1 cost is c * V0, leaving post-trade open equity V_1^{open,post} = V0 * (1 - c)
   allocated at weights w_1 in SPY and (1 - w_1) in SHY.
2. Subsequent Rebalances (D4, D9):
   At open t+1 (for trading days after Day 1), let V_{t+1}^{open,pre} be the portfolio
   equity after overnight drift, and let w_{t+1}^{drifted} be the drifted SPY weight at
   open t+1. If delta_w = |w_{target,t} - w_{t+1}^{drifted}| > 0.05 + 1e-12, the engine
   sells delta_w of the overweight ETF (one side, costing c * delta_w) and buys delta_w
   of the underweight ETF (second side, costing c * delta_w). Total traded notional
   across both ETFs is 2 * delta_w * V_{t+1}^{open,pre}, and the cost deducted is
   2 * c * delta_w * V_{t+1}^{open,pre}, leaving post-trade open equity
   V_{t+1}^{open,post} = V_{t+1}^{open,pre} * (1 - 2 * c * delta_w), allocated at exact
   target weights w_{target,t} in SPY and (1 - w_{target,t}) in SHY.

Session 2 Kill Switch & Stress Hooks (Building Block B4)
--------------------------------------------------------
1. Separate `prev_date` and `signal_date` for Fill Delay 1 or 2:
   - Correction to the Session 1 note: supporting `fill_delay` (1 or 2) is NOT a single-line
     change of `prev_date`, because `prev_date = spy_dates[d_idx - 1]` must continue to
     feed the overnight return (`open_d / close_{d-1}`), whereas a separate variable
     `signal_date = spy_dates[d_idx - fill_delay]` looks up the volatility signal from
     `fill_delay` trading days ago (and up-front validation checks all dates back to
     `first_trade_idx - fill_delay`).
2. Kill Switch Entry vs. Resume Buffer Rule (ASSUMPTION 5, D4, Q2):
   - Only the ENTRY into 100% SHY (on Pause Day 1's open) is a forced trade
     (`forced_trade = True`), bypassing the 5 pp rebalance buffer.
   - The resume trade at the open after Pause Day 21 applies the normal 5 pp rebalance
     buffer (`forced_trade = False`).
3. Ledger Columns and Peak Reset Timing (D2, D15, Q1, Q3):
   - When `kill_switch_policy=None`, the returned ledger has the exact 15 columns from
     Session 1.
   - When `kill_switch_policy` is provided, 6 columns are appended:
     `kill_active`, `forced_trade`, `operational_peak`, `operational_drawdown`,
     `headline_peak`, and `days_in_pause`.
   - On Pause Day 21 (`days_in_pause == 21`), `operational_peak` on that row still shows
     the pre-reset operational peak. The operational peak reset takes effect at the
     resume and first appears on the resume day's row as
     `max(V at close of Pause Day 21, resume-day close)`.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

# ASSUMPTION: 1e-12 numerical guard on the strict > 5 pp rebalance boundary so that an
# exact 5 pp decimal difference (e.g., 0.65 - 0.60 = 0.050000000000000044 in IEEE-754
# binary floating point) is not misclassified as > 5 pp.
REBALANCE_EPS = 1e-12


def _normalize_price_df(df: pd.DataFrame, label: str) -> pd.DataFrame:
    """Return a price DataFrame indexed by string date with validated open/close columns."""
    out = df.copy()
    if "date" in out.columns:
        out = out.set_index("date", drop=True)

    for col in ("open", "close"):
        if col not in out.columns:
            raise ValueError(f"{label} is missing required column '{col}'")
        if out[col].isna().any():
            raise ValueError(f"{label} column '{col}' contains NaN values")
        if not (out[col].astype(float) > 0).all():
            raise ValueError(f"{label} column '{col}' must contain strictly positive prices")

    if out.index.duplicated().any():
        raise ValueError(f"{label} index contains duplicate dates")

    return out[["open", "close"]].astype(float)


def run_portfolio_engine(
    spy_prices: pd.DataFrame,
    shy_prices: pd.DataFrame,
    target_spy_weights: pd.Series,
    start_date: str = "2002-08",
    rebalance_buffer: float = 0.05,
    cost_rate: float = 0.0003,
    initial_equity: float = 1.0,
    fill_delay: int = 1,
    kill_switch_policy: Any | None = None,
) -> pd.DataFrame:
    """Run the two-step daily portfolio accounting engine.

    Parameters
    ----------
    spy_prices : pd.DataFrame
        SPY adjusted daily prices with 'open' and 'close' columns (and 'date' column or
        date index). Must include at least `fill_delay` trading days prior to start_date.
    shy_prices : pd.DataFrame
        SHY adjusted daily prices with 'open' and 'close' columns (and 'date' column or
        date index), aligned with spy_prices from `first_trade_idx - fill_delay` onward.
    target_spy_weights : pd.Series
        Target SPY weight series indexed by date (signal computed at close t, bounded in
        [0, 1]). Must contain valid non-NaN values from `first_trade_idx - fill_delay` onward.
    start_date : str
        First trading day (YYYY-MM-DD) or start month prefix (YYYY-MM, default '2002-08').
    rebalance_buffer : float
        Minimum absolute drift required to trigger a rebalance at the open (default 0.05
        for 5 percentage points; trades only when |target - drifted| > rebalance_buffer,
        unless `forced_trade` is True on a kill-switch entry into 100% SHY).
    cost_rate : float
        Transaction cost rate per side as a decimal (default 0.0003 for 3 bps; stress runs
        and tests also use 0.0006 for 6 bps).
    initial_equity : float
        Starting portfolio value V0 before the Day 1 entry cost (default 1.0 per DEC-3).
    fill_delay : int
        Number of trading days between signal close and trade open (default 1 for open t+1;
        2 allowed for late-fill stress runs at open t+2).
    kill_switch_policy : KillSwitchPolicy or PassThroughPolicy or None, optional
        Optional policy controller evaluated at each open and close. When None, the ledger
        contains the exact 15 columns from Session 1. When provided, 6 additional columns
        are appended: ['kill_active', 'forced_trade', 'operational_peak',
        'operational_drawdown', 'headline_peak', 'days_in_pause'], where Pause Day 21
        records the pre-reset operational_peak and the reset first appears on the resume
        day's row as max(V at close of Pause Day 21, resume-day close).

    Returns
    -------
    pd.DataFrame
        Daily accounting ledger indexed by trading date from start_date onward.
    """
    if rebalance_buffer < 0.0:
        raise ValueError(f"rebalance_buffer must be >= 0, got {rebalance_buffer}")
    if cost_rate < 0.0:
        raise ValueError(f"cost_rate must be >= 0, got {cost_rate}")
    if initial_equity <= 0.0:
        raise ValueError(f"initial_equity must be > 0, got {initial_equity}")
    if fill_delay not in (1, 2):
        raise ValueError(f"fill_delay must be 1 or 2, got {fill_delay}")

    spy_df = _normalize_price_df(spy_prices, "spy_prices")
    shy_df = _normalize_price_df(shy_prices, "shy_prices")

    spy_dates = list(spy_df.index.astype(str))
    start_matches = [i for i, d in enumerate(spy_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No SPY trading dates found on or after '{start_date}'")

    first_trade_idx = start_matches[0]
    if first_trade_idx < fill_delay:
        raise ValueError(
            f"spy_prices must include at least {fill_delay} trading day(s) before "
            f"'{spy_dates[first_trade_idx]}' to supply the prior close signal (D8)"
        )

    active_dates_with_prior = spy_dates[first_trade_idx - fill_delay :]
    for d in active_dates_with_prior:
        if d not in shy_df.index:
            raise ValueError(f"Date '{d}' present in SPY but missing from SHY")
        if d not in target_spy_weights.index:
            raise ValueError(f"Date '{d}' missing from target_spy_weights index")
        w_check = float(target_spy_weights.loc[d])
        if np.isnan(w_check):
            raise ValueError(f"target_spy_weights is NaN on date '{d}'")
        if w_check < 0.0 or w_check > 1.0:
            raise ValueError(
                f"target_spy_weights on '{d}' is {w_check}, must be in [0.0, 1.0]"
            )

    # Verify exact date order match between SPY and SHY over the active slice
    shy_slice_dates = list(shy_df.loc[active_dates_with_prior[0] :].index.astype(str))
    if shy_slice_dates[: len(active_dates_with_prior)] != active_dates_with_prior:
        raise ValueError("SPY and SHY dates are not aligned in identical order over the active period")

    records: list[dict[str, float | int | str | bool]] = []
    prev_close_spy_val = 0.0
    prev_close_shy_val = 0.0

    for step_idx, d_idx in enumerate(range(first_trade_idx, len(spy_dates))):
        curr_date = spy_dates[d_idx]
        prev_date = spy_dates[d_idx - 1]
        signal_date = spy_dates[d_idx - fill_delay]

        # Volatility signal computed at close of signal_date (d_idx - fill_delay)
        raw_target_w_spy = float(target_spy_weights.loc[signal_date])

        if kill_switch_policy is not None:
            open_decision = kill_switch_policy.on_open(curr_date, raw_target_w_spy)
            target_w_spy = float(open_decision["target_spy_weight"])
            forced_trade = bool(open_decision["forced_trade"])
            kill_active = bool(open_decision["kill_active"])
            days_in_pause = int(open_decision["days_in_pause"])
        else:
            target_w_spy = raw_target_w_spy
            forced_trade = False
            kill_active = False
            days_in_pause = 0

        target_w_shy = 1.0 - target_w_spy

        spy_open_curr = float(spy_df.loc[curr_date, "open"])
        spy_close_curr = float(spy_df.loc[curr_date, "close"])
        shy_open_curr = float(shy_df.loc[curr_date, "open"])
        shy_close_curr = float(shy_df.loc[curr_date, "close"])

        if step_idx == 0:
            # DEC-3: Day one is a trade from V0 = initial_equity before cost.
            open_pre_equity = float(initial_equity)
            drifted_open_w_spy = float("nan")
            traded = True
            # Buying w_1 of SPY (one side) and (1 - w_1) of SHY (one side) totals 1.0 * V0 notional
            traded_notional = open_pre_equity * (target_w_spy + target_w_shy)
            trade_cost = cost_rate * traded_notional
            open_post_equity = open_pre_equity - trade_cost
            open_post_w_spy = target_w_spy
            open_post_w_shy = target_w_shy
        else:
            # D5 Step 1: Overnight (close t to open t+1, always using prev_date = d_idx - 1)
            spy_close_prev = float(spy_df.loc[prev_date, "close"])
            shy_close_prev = float(shy_df.loc[prev_date, "close"])

            spy_open_pre_val = prev_close_spy_val * (spy_open_curr / spy_close_prev)
            shy_open_pre_val = prev_close_shy_val * (shy_open_curr / shy_close_prev)
            open_pre_equity = spy_open_pre_val + shy_open_pre_val
            drifted_open_w_spy = spy_open_pre_val / open_pre_equity

            # D4 & D5 Step 2: Rebalance at the open if forced_trade is True (kill-switch entry
            # into 100% SHY) or if |target - drifted| > 5 pp
            weight_diff = abs(target_w_spy - drifted_open_w_spy)
            # ASSUMPTION: 1e-12 guard on the strict > 5 pp boundary.
            if forced_trade or (weight_diff > rebalance_buffer + REBALANCE_EPS):
                traded = True
                # D9: Selling weight_diff of one ETF + buying weight_diff of the other ETF = 2 * weight_diff
                traded_notional = 2.0 * weight_diff * open_pre_equity
                trade_cost = cost_rate * traded_notional
                open_post_equity = open_pre_equity - trade_cost
                open_post_w_spy = target_w_spy
                open_post_w_shy = target_w_shy
            else:
                traded = False
                traded_notional = 0.0
                trade_cost = 0.0
                open_post_equity = open_pre_equity
                open_post_w_spy = drifted_open_w_spy
                open_post_w_shy = 1.0 - drifted_open_w_spy

        # D5 Step 3: Intraday (open t+1 to close t+1, each sleeve scales by close_{t+1} / open_{t+1})
        spy_open_post_val = open_post_equity * open_post_w_spy
        shy_open_post_val = open_post_equity * open_post_w_shy

        close_spy_val = spy_open_post_val * (spy_close_curr / spy_open_curr)
        close_shy_val = shy_open_post_val * (shy_close_curr / shy_open_curr)
        close_equity = close_spy_val + close_shy_val
        close_w_spy = close_spy_val / close_equity
        close_w_shy = close_shy_val / close_equity

        prev_close_spy_val = close_spy_val
        prev_close_shy_val = close_shy_val

        row: dict[str, float | int | str | bool] = {
            "date": curr_date,
            "signal_date": signal_date,
            "target_spy_weight": target_w_spy,
            "open_pre_equity": open_pre_equity,
            "drifted_open_spy_weight": drifted_open_w_spy,
            "traded": traded,
            "traded_notional": traded_notional,
            "trade_cost": trade_cost,
            "open_post_equity": open_post_equity,
            "open_post_spy_weight": open_post_w_spy,
            "open_post_shy_weight": open_post_w_shy,
            "close_spy_val": close_spy_val,
            "close_shy_val": close_shy_val,
            "close_equity": close_equity,
            "close_spy_weight": close_w_spy,
            "close_shy_weight": close_w_shy,
        }

        if kill_switch_policy is not None:
            close_decision = kill_switch_policy.on_close(
                curr_date, close_equity, fill_delay=fill_delay
            )
            row["kill_active"] = kill_active
            row["forced_trade"] = forced_trade
            row["operational_peak"] = float(close_decision["operational_peak"])
            row["operational_drawdown"] = float(close_decision["operational_drawdown"])
            row["headline_peak"] = float(close_decision["headline_peak"])
            row["days_in_pause"] = days_in_pause

        records.append(row)

    ledger = pd.DataFrame(records).set_index("date", drop=True)
    return ledger

