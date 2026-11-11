"""Building Block B4: Kill-switch policy and pass-through policy for the daily engine.

Implements Decisions D1, D2, D4, D10, CL-1, and D15:
- D1: Kill-switch drawdown is measured on the strategy's own NET close equity (after
  costs) against the operational peak since the last reset, checked at each close.
  On a trigger, the target is 100% SHY (0% SPY) after `fill_delay` trading days
  (open t+1 for fill delay 1; open t+2 for fill delay 2).
- D2: After `pause_days` (default 21) trading days held in 100% SHY, the strategy
  resumes the volatility rule at the next open, and the operational peak resets.
- D4 & Q2: Only the ENTRY into 100% SHY is a forced trade (`forced_trade = True`,
  bypassing the 5 pp rebalance buffer). The resume trade back into the volatility rule
  applies the normal 5 pp buffer (`forced_trade = False`).
- D10 & CL-1: The 21-day pause counts from the first day ACTUALLY held in 100% SHY
  (days t+1..t+21 under fill delay 1; days t+2..t+22 under fill delay 2).
- D15 & Q3: Tracks two peaks:
  (1) `operational_peak` (drives the trigger; shows the pre-reset peak through Pause Day
      21 and resets upon resumption so the reset first appears on the resume day's row
      as max(V at close of Pause Day 21, resume-day close)), and
  (2) `headline_peak` (all-time high of net close equity; never resets).
"""

from __future__ import annotations

from typing import Any

# ASSUMPTION 1: 1e-12 numerical guard on the >= K trigger comparison so that an exact
# decimal K drawdown (e.g., 1.0 - 0.92 = 0.07999999999999996 in IEEE-754 floating point
# for K = 0.08) reliably triggers the kill switch while drawdowns strictly below K do not.
KILL_SWITCH_EPS = 1e-12


class KillSwitchPolicy:
    """Stateful kill-switch controller evaluated strictly on current-day information.

    Parameters
    ----------
    drawdown_threshold : float
        Drawdown fraction K in (0, 1) that triggers the kill switch (e.g., 0.07, 0.08, 0.09).
    pause_days : int, keyword-only
        Number of trading days actually held in 100% SHY before resuming the volatility
        rule (default 21; frozen spec runs always use 21, unit tests may use shorter pauses).
    initial_peak : float, keyword-only
        Initial value for both operational_peak and headline_peak prior to Day 1 close
        (default 1.0, matching V0 = 1.0 per DEC-3 and ASSUMPTION 6).
    """

    def __init__(
        self,
        drawdown_threshold: float,
        *,
        pause_days: int = 21,
        initial_peak: float = 1.0,
    ) -> None:
        if drawdown_threshold <= 0.0 or drawdown_threshold >= 1.0:
            raise ValueError(
                f"drawdown_threshold K must be in (0, 1), got {drawdown_threshold}"
            )
        if pause_days < 1:
            raise ValueError(f"pause_days must be >= 1, got {pause_days}")
        if initial_peak <= 0.0:
            raise ValueError(f"initial_peak must be > 0, got {initial_peak}")

        self.drawdown_threshold = float(drawdown_threshold)
        self.pause_days = int(pause_days)
        self.initial_peak = float(initial_peak)

        self._operational_peak: float = float(initial_peak)
        self._headline_peak: float = float(initial_peak)
        self._opens_until_entry: int = 0
        self._in_pause: bool = False
        self._days_in_pause: int = 0

    def on_open(
        self,
        date: str,
        raw_target_spy_weight: float,
    ) -> dict[str, Any]:
        """Determine open trade instructions for `date` using only state from prior closes.

        Parameters
        ----------
        date : str
            Current trading date (YYYY-MM-DD).
        raw_target_spy_weight : float
            Volatility target SPY weight computed at close of `signal_date`
            (`d_idx - fill_delay`).

        Returns
        -------
        dict
            Dictionary with keys:
            - 'target_spy_weight': effective target SPY weight at today's open (0.0 in pause)
            - 'forced_trade': True only on the Pause Day 1 entry into 100% SHY (D4, Q2)
            - 'kill_active': True on Pause Days 1..pause_days while held in 100% SHY
            - 'days_in_pause': 1..pause_days while held in 100% SHY, else 0
        """
        _ = date
        if self._opens_until_entry > 0:
            self._opens_until_entry -= 1
            if self._opens_until_entry == 0:
                # Pause Day 1: entry into 100% SHY executes at today's open (D10, CL-1)
                self._in_pause = True
                self._days_in_pause = 1
                return {
                    "target_spy_weight": 0.0,
                    "forced_trade": True,
                    "kill_active": True,
                    "days_in_pause": 1,
                }
            # In-flight day under fill_delay = 2: trigger is pending for tomorrow's open,
            # so today's open still follows the pre-trigger volatility rule (CL-1).
            return {
                "target_spy_weight": float(raw_target_spy_weight),
                "forced_trade": False,
                "kill_active": False,
                "days_in_pause": 0,
            }

        if self._in_pause:
            # Pause Days 2..pause_days: continue holding 100% SHY (no forced trade needed)
            self._days_in_pause += 1
            return {
                "target_spy_weight": 0.0,
                "forced_trade": False,
                "kill_active": True,
                "days_in_pause": self._days_in_pause,
            }

        # Normal risk-on day (including the resume day after Pause Day 21; Q2: normal 5 pp buffer)
        return {
            "target_spy_weight": float(raw_target_spy_weight),
            "forced_trade": False,
            "kill_active": False,
            "days_in_pause": 0,
        }

    def on_close(
        self,
        date: str,
        close_equity: float,
        fill_delay: int = 1,
    ) -> dict[str, Any]:
        """Update peaks and evaluate the kill-switch trigger at the close of `date`.

        Receives only scalar close equity from `date` (cannot see future prices).

        Parameters
        ----------
        date : str
            Current trading date (YYYY-MM-DD).
        close_equity : float
            Portfolio net close equity at the close of `date` (after costs).
        fill_delay : int
            Engine fill delay in trading days (1 or 2).

        Returns
        -------
        dict
            Dictionary with keys:
            - 'operational_peak': operational peak recorded on today's ledger row
            - 'operational_drawdown': operational drawdown recorded on today's ledger row
            - 'headline_peak': all-time headline peak recorded on today's ledger row
            - 'triggered_at_close': True if a new kill-switch trigger fired at today's close
        """
        _ = date
        v_close = float(close_equity)
        self._headline_peak = max(self._headline_peak, v_close)
        self._operational_peak = max(self._operational_peak, v_close)
        op_dd = (self._operational_peak - v_close) / self._operational_peak

        # Q3: Pause Day 21 row records the pre-reset operational peak and drawdown;
        # the reset takes effect for the resume day that follows.
        row_op_peak = self._operational_peak
        row_op_dd = op_dd
        row_head_peak = self._headline_peak
        triggered = False

        if self._in_pause:
            if self._days_in_pause >= self.pause_days:
                # End of Pause Day 21: exit pause for tomorrow's resume open and reset
                # operational peak baseline to today's close equity (D2, D15, Q3).
                self._in_pause = False
                self._days_in_pause = 0
                self._operational_peak = v_close
        else:
            # ASSUMPTION 2: Only evaluate trigger when no trigger is already pending or active.
            if self._opens_until_entry == 0:
                # ASSUMPTION 1: Trigger when operational_drawdown >= K - 1e-12.
                if op_dd >= self.drawdown_threshold - KILL_SWITCH_EPS:
                    self._opens_until_entry = int(fill_delay)
                    triggered = True

        return {
            "operational_peak": row_op_peak,
            "operational_drawdown": row_op_dd,
            "headline_peak": row_head_peak,
            "triggered_at_close": triggered,
        }


class PassThroughPolicy:
    """No-op policy that tracks peaks and drawdown without ever triggering or overriding."""

    def __init__(self, *, initial_peak: float = 1.0) -> None:
        if initial_peak <= 0.0:
            raise ValueError(f"initial_peak must be > 0, got {initial_peak}")
        self.initial_peak = float(initial_peak)
        self._operational_peak: float = float(initial_peak)
        self._headline_peak: float = float(initial_peak)

    def on_open(
        self,
        date: str,
        raw_target_spy_weight: float,
    ) -> dict[str, Any]:
        """Return the unmodified volatility target weight with all kill flags False."""
        _ = date
        return {
            "target_spy_weight": float(raw_target_spy_weight),
            "forced_trade": False,
            "kill_active": False,
            "days_in_pause": 0,
        }

    def on_close(
        self,
        date: str,
        close_equity: float,
        fill_delay: int = 1,
    ) -> dict[str, Any]:
        """Update running peaks and drawdown without ever triggering."""
        _ = (date, fill_delay)
        v_close = float(close_equity)
        self._headline_peak = max(self._headline_peak, v_close)
        self._operational_peak = max(self._operational_peak, v_close)
        op_dd = (self._operational_peak - v_close) / self._operational_peak
        return {
            "operational_peak": self._operational_peak,
            "operational_drawdown": op_dd,
            "headline_peak": self._headline_peak,
            "triggered_at_close": False,
        }
