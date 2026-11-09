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

Session 2 Interface Design (Text Only — No Behaviour Implemented Here)
----------------------------------------------------------------------
To add the Session 2 kill switch, a 6 bps cost rate, and a 2-day fill delay (signal at
close t, trade at open t+2) without rewriting the daily accounting loop:
1. Kill Switch (forced 100% SHY at K% drawdown for 21 trading days):
   - Add an optional `signal_override_policy` callback/object to `run_portfolio_engine`
     (defaulting to None).
   - At the end of each trading day t (immediately after close equity V_t is marked at
     close t), the policy observes `(date_t, close_equity_t, raw_vol_target_weight_t)`
     and returns `(effective_target_spy_weight_t, force_rebalance_t)` to be executed at
     the next open (t+1).
   - When close drawdown reaches K%, the policy sets `effective_target_spy_weight_t = 0.0`
     (100% SHY) and `force_rebalance_t = True` (since by D4 the kill switch always trades,
     bypassing the 5 pp buffer even if drifted SPY weight was already <= 5%) for 21
     trading days, then resumes returning the volatility weight.
2. Cost Rate of 6 bps:
   - Already supported directly via the `cost_rate` parameter (`cost_rate=0.0006` instead
     of `0.0003`) with zero changes to the loop.
3. Fill Delay of Two Days (signal at close t, trade at open t+2):
   - For the pure volatility rule (without kill switch), `run_portfolio_engine` reads the
     target weight for open d from `target_spy_weights.loc[prev_date]` (where `prev_date`
     is trading day d-1). Shifting `target_spy_weights` forward by one trading day along
     the trading calendar before calling `run_portfolio_engine` places close (d-2)'s
     signal into index slot (d-1), so open d trades on close (d-2)'s signal without
     changing a single line of the daily loop (requiring one additional warm-up close at
     d-2).
   - When combined with the path-dependent kill switch (which depends on close equity V_t
     at close t and under a 2-day fill delay executes at open t+2), the
     `signal_override_policy` object holds a 1-day FIFO delay buffer: at close t, it
     computes the decision for close t, pushes it into the buffer for open t+2, and
     returns the buffered decision from close t-1 to be executed at open t+1. Thus the
     daily accounting loop in `run_portfolio_engine` remains completely unchanged.
   - (If instead a caller wanted `run_portfolio_engine` itself to index `dates[d_idx - fill_delay]`
     directly without pre-shifting `target_spy_weights` or buffering in the policy, that
     single index lookup line in the loop would change from `d_idx - 1` to
     `d_idx - fill_delay`.)
"""

from __future__ import annotations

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
) -> pd.DataFrame:
    """Run the two-step daily portfolio accounting engine (fill delay = 1 day, no kill switch).

    Parameters
    ----------
    spy_prices : pd.DataFrame
        SPY adjusted daily prices with 'open' and 'close' columns (and 'date' column or
        date index). Must include at least the trading day immediately prior to start_date.
    shy_prices : pd.DataFrame
        SHY adjusted daily prices with 'open' and 'close' columns (and 'date' column or
        date index), aligned with spy_prices from the trading day prior to start_date onward.
    target_spy_weights : pd.Series
        Target SPY weight series indexed by date (signal computed at close t, bounded in
        [0, 1]). Must contain valid non-NaN values from the close prior to start_date onward.
    start_date : str
        First trading day (YYYY-MM-DD) or start month prefix (YYYY-MM, default '2002-08').
    rebalance_buffer : float
        Minimum absolute drift required to trigger a rebalance at the open (default 0.05
        for 5 percentage points; trades only when |target - drifted| > rebalance_buffer).
    cost_rate : float
        Transaction cost rate per side as a decimal (default 0.0003 for 3 bps; tests also
        use 0.0006 for 6 bps).
    initial_equity : float
        Starting portfolio value V0 before the Day 1 entry cost (default 1.0 per DEC-3).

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

    spy_df = _normalize_price_df(spy_prices, "spy_prices")
    shy_df = _normalize_price_df(shy_prices, "shy_prices")

    spy_dates = list(spy_df.index.astype(str))
    start_matches = [i for i, d in enumerate(spy_dates) if d >= start_date]
    if not start_matches:
        raise ValueError(f"No SPY trading dates found on or after '{start_date}'")

    first_trade_idx = start_matches[0]
    if first_trade_idx < 1:
        raise ValueError(
            f"spy_prices must include at least one trading day before '{spy_dates[first_trade_idx]}' "
            f"to supply the prior close signal (D8)"
        )

    active_dates_with_prior = spy_dates[first_trade_idx - 1 :]
    for d in active_dates_with_prior:
        if d not in shy_df.index:
            raise ValueError(f"Date '{d}' present in SPY but missing from SHY")
        if d not in target_spy_weights.index:
            raise ValueError(f"Date '{d}' missing from target_spy_weights index")

    # Verify exact date order match between SPY and SHY over the active slice
    shy_slice_dates = list(shy_df.loc[active_dates_with_prior[0] :].index.astype(str))
    if shy_slice_dates[: len(active_dates_with_prior)] != active_dates_with_prior:
        raise ValueError("SPY and SHY dates are not aligned in identical order over the active period")

    records: list[dict[str, float | str | bool]] = []
    prev_close_spy_val = 0.0
    prev_close_shy_val = 0.0

    for step_idx, d_idx in enumerate(range(first_trade_idx, len(spy_dates))):
        curr_date = spy_dates[d_idx]
        prev_date = spy_dates[d_idx - 1]

        # Fill delay fixed at 1 day: signal computed at close of prev_date governs open of curr_date
        target_w_spy = float(target_spy_weights.loc[prev_date])
        if np.isnan(target_w_spy):
            raise ValueError(
                f"target_spy_weights is NaN on signal date '{prev_date}' (for trade date '{curr_date}')"
            )
        if target_w_spy < 0.0 or target_w_spy > 1.0:
            raise ValueError(
                f"target_spy_weights on '{prev_date}' is {target_w_spy}, must be in [0.0, 1.0]"
            )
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
            # D5 Step 1: Overnight (close t to open t+1, each sleeve scales by open_{t+1} / close_t)
            spy_close_prev = float(spy_df.loc[prev_date, "close"])
            shy_close_prev = float(shy_df.loc[prev_date, "close"])

            spy_open_pre_val = prev_close_spy_val * (spy_open_curr / spy_close_prev)
            shy_open_pre_val = prev_close_shy_val * (shy_open_curr / shy_close_prev)
            open_pre_equity = spy_open_pre_val + shy_open_pre_val
            drifted_open_w_spy = spy_open_pre_val / open_pre_equity

            # D4 & D5 Step 2: Rebalance at the open only if |target - drifted| > 5 pp
            weight_diff = abs(target_w_spy - drifted_open_w_spy)
            # ASSUMPTION: 1e-12 guard on the strict > 5 pp boundary.
            if weight_diff > rebalance_buffer + REBALANCE_EPS:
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

        records.append(
            {
                "date": curr_date,
                "signal_date": prev_date,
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
        )

    ledger = pd.DataFrame(records).set_index("date", drop=True)
    return ledger
