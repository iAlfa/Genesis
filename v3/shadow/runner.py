"""Genesis v3 Stage 0 Shadow-Run Runner, Parity Checker & Append-Only Journal (V3-DEC-15).

Implements SPEC_v3.0.md Section 6 Stage 0:
- Runs zero-order shadow decisions for locked centre (SPY / SHY, target_vol=8%, N=40,
  5 pp buffer, 3 bps/side cost, fill_delay=1).
- Passes fresh adjusted prior-day closes from today's consistent price series so monthly
  SHY / quarterly SPY ex-dividend rescaling never causes fake parity halts.
- Enforces contiguous trading-day progression (`signal_date == prior_state.last_date`)
  and journal ticker consistency before writing anything to disk.
- Independently recomputes every shadow day through `v3/vol_signal.py` +
  `v3/portfolio_engine.py` on identical data and enforces `|w_live - w_engine| <= 1e-6`
  (plus close_equity and traded-flag parity).
- Writes strict RFC-8259 JSON (`allow_nan=False`) atomically with `.tmp` cleanup on error.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any

import pandas as pd
import pandas_market_calendars as mcal
import yfinance as yf

from v3.portfolio_engine import run_portfolio_engine
from v3.shadow.decision import (
    LOCKED_COST_RATE,
    LOCKED_REBALANCE_BUFFER,
    LOCKED_TARGET_VOL,
    LOCKED_VOL_WINDOW,
    PARITY_TOL,
    STAGE0_REQUIRED_DAYS,
    ShadowState,
    compute_live_target_weight,
    evaluate_live_day,
)
from v3.shadow.injections import run_all_stage0_injections
from v3.validation import assert_exact_date_alignment, normalize_price_df
from v3.vol_signal import compute_vol_target_weights

DEFAULT_JOURNAL_PATH = Path(__file__).resolve().parent / "shadow_journal.json"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write strict RFC-8259 JSON atomically and clean up `.tmp` on failure (Finding 10)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, allow_nan=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def drop_incomplete_nyse_bar(
    df: pd.DataFrame,
    now_ny: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Drop the final row if it falls on today's uncompleted NYSE session (Finding 5)."""
    if df.empty:
        return df
    current_ny = pd.Timestamp.now(tz="America/New_York") if now_ny is None else now_ny
    if current_ny.tzinfo is None:
        current_ny = current_ny.tz_localize("America/New_York")
    else:
        current_ny = current_ny.tz_convert("America/New_York")

    last_date_str = str(df["date"].iloc[-1])
    nyse = mcal.get_calendar("NYSE")
    sched = nyse.schedule(start_date=last_date_str, end_date=last_date_str)
    if not sched.empty:
        market_close = sched.iloc[0]["market_close"]
        if current_ny < market_close:
            return df.iloc[:-1].reset_index(drop=True)
    elif last_date_str == current_ny.strftime("%Y-%m-%d"):
        return df.iloc[:-1].reset_index(drop=True)
    return df


def _format_nan_summary(df: pd.DataFrame, max_rows: int = 5) -> str:
    """Format up to `max_rows` offending date/column pairs containing NaN values."""
    bad = df[df.isna().any(axis=1)]
    parts: list[str] = []
    for _, row in bad.head(max_rows).iterrows():
        bad_cols = [c for c in df.columns if c != "date" and pd.isna(row[c])]
        parts.append(f"{row['date']}:{bad_cols}")
    suffix = f" (+{len(bad) - max_rows} more)" if len(bad) > max_rows else ""
    return ", ".join(parts) + suffix


def fetch_latest_completed_adj_bars(
    ticker: str,
    lookback_period: str = "1y",
    now_ny: pd.Timestamp | None = None,
    max_retries: int = 3,
    retry_delay_sec: float = 2.0,
) -> pd.DataFrame:
    """Fetch recent total-return adjusted daily OHLCV bars from Yahoo Finance, completed sessions only."""
    if max_retries < 1:
        raise ValueError(f"max_retries must be >= 1, got {max_retries}")

    last_exc: Exception | None = None
    cols = ["date", "open", "high", "low", "close", "volume"]
    for attempt in range(1, max_retries + 1):
        hist = yf.Ticker(ticker).history(period=lookback_period, auto_adjust=True, actions=False)
        if hist is None or hist.empty:
            last_exc = RuntimeError(f"Empty Yahoo Finance adjusted history for {ticker}")
        else:
            out = hist.copy()
            out.index = pd.to_datetime(out.index).tz_localize(None).strftime("%Y-%m-%d")
            out.index.name = "date"
            out = out.reset_index().rename(
                columns={
                    "Open": "open",
                    "High": "high",
                    "Low": "low",
                    "Close": "close",
                    "Volume": "volume",
                }
            )
            missing = [c for c in cols if c not in out.columns]
            if missing:
                raise KeyError(f"{ticker} missing columns: {missing}")
            out = out[cols].sort_values("date").reset_index(drop=True)
            # Drop incomplete intraday bar BEFORE validating NaNs (Finding 5).
            out = drop_incomplete_nyse_bar(out, now_ny=now_ny)
            if out.empty:
                last_exc = RuntimeError(f"No completed NYSE bars available for {ticker}")
            elif out.isna().any().any():
                nan_summary = _format_nan_summary(out)
                last_exc = ValueError(
                    f"{ticker} completed adjusted bars contain NaN values at [{nan_summary}]"
                )
            else:
                return out

        if attempt < max_retries and retry_delay_sec > 0.0:
            time.sleep(retry_delay_sec)

    assert last_exc is not None
    raise last_exc


def verify_parity_against_engine(
    shadow_records: list[dict[str, Any]],
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    target_vol: float = LOCKED_TARGET_VOL,
    window: int = LOCKED_VOL_WINDOW,
    rebalance_buffer: float = LOCKED_REBALANCE_BUFFER,
    cost_rate: float = LOCKED_COST_RATE,
    initial_equity: float = 1.0,
    parity_tol: float = PARITY_TOL,
) -> dict[str, Any]:
    """Independently recompute the active Stage 0 streak via `v3/portfolio_engine.py`."""
    if not shadow_records:
        raise ValueError("shadow_records must be non-empty for parity verification")

    eq_norm = normalize_price_df(eq_df, "eq_df")
    shy_norm = normalize_price_df(shy_df, "shy_df")

    start_date = str(shadow_records[0]["date"])
    end_date = str(shadow_records[-1]["date"])
    eq_slice = eq_norm.loc[:end_date]
    shy_slice = shy_norm.loc[:end_date]

    eng_weights = compute_vol_target_weights(
        eq_slice["close"], target_vol=target_vol, window=window, demean=False
    )["target_eq_weight"]
    eng_ledger = run_portfolio_engine(
        eq_slice,
        shy_slice,
        eng_weights,
        start_date=start_date,
        rebalance_buffer=rebalance_buffer,
        cost_rate=cost_rate,
        initial_equity=initial_equity,
        fill_delay=1,
        rebalance_mode="daily_buffer",
    )

    mismatches: list[dict[str, Any]] = []
    max_w_diff = 0.0
    max_eq_diff = 0.0

    rec_dates = [str(r["date"]) for r in shadow_records]
    eng_dates = list(eng_ledger.index.astype(str))
    if rec_dates != eng_dates:
        mismatches.append(
            {
                "date": end_date,
                "reason": f"Date sequence mismatch: shadow len={len(rec_dates)} vs engine len={len(eng_dates)}",
            }
        )
    else:
        for rec in shadow_records:
            d = str(rec["date"])
            row = eng_ledger.loc[d]
            w_diffs = {
                "target_eq_weight": abs(float(rec["target_eq_weight"]) - float(row["target_eq_weight"])),
                "open_post_eq_weight": abs(float(rec["open_post_eq_weight"]) - float(row["open_post_eq_weight"])),
                "close_eq_weight": abs(float(rec["close_eq_weight"]) - float(row["close_eq_weight"])),
            }
            day_max_w = max(w_diffs.values())
            day_eq_diff = abs(float(rec["close_equity"]) - float(row["close_equity"]))
            max_w_diff = max(max_w_diff, day_max_w)
            max_eq_diff = max(max_eq_diff, day_eq_diff)

            bad_fields: list[str] = []
            if day_max_w > parity_tol:
                bad_fields.append(f"max_weight_diff={day_max_w:.3e} > {parity_tol:.1e}")
            if day_eq_diff > parity_tol:
                bad_fields.append(f"equity_diff={day_eq_diff:.3e} > {parity_tol:.1e}")
            if bool(rec["traded"]) != bool(row["traded"]):
                bad_fields.append(f"traded live={rec['traded']} vs engine={bool(row['traded'])}")
            if str(rec["signal_date"]) != str(row["signal_date"]):
                bad_fields.append(
                    f"signal_date live={rec['signal_date']} vs engine={row['signal_date']}"
                )
            if bad_fields:
                mismatches.append({"date": d, "reason": "; ".join(bad_fields)})

    return {
        "passed": len(mismatches) == 0,
        "days_checked": len(shadow_records),
        "max_weight_diff": float(max_w_diff),
        "max_equity_diff": float(max_eq_diff),
        "parity_tol": float(parity_tol),
        "mismatches": mismatches,
    }


def _new_journal(ticker: str = "SPY", cash_ticker: str = "SHY") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "stage": "STAGE_0_SHADOW_ZERO_ORDERS",
        "policy": "V3-DEC-15 / DEC-19 Stage 0: >= 20 clean trading days with <= 1e-6 parity + synthetic injections.",
        "ticker": ticker.upper(),
        "cash_ticker": cash_ticker.upper(),
        "parameters": {
            "target_vol": LOCKED_TARGET_VOL,
            "vol_window": LOCKED_VOL_WINDOW,
            "rebalance_buffer": LOCKED_REBALANCE_BUFFER,
            "cost_rate": LOCKED_COST_RATE,
            "fill_delay": 1,
            "parity_tol": PARITY_TOL,
            "required_clean_days": STAGE0_REQUIRED_DAYS,
        },
        "status": "NOT_STARTED",
        "clean_day_count": 0,
        "restart_count": 0,
        "state": None,
        "synthetic_injections": None,
        "active_streak_records": [],
        "archived_halted_streaks": [],
        "last_parity_check": None,
        "updated_at_utc": None,
    }


def load_or_init_journal(journal_path: Path, ticker: str = "SPY") -> dict[str, Any]:
    """Load existing journal (enforcing exact ticker match, Finding 3) or create a new one."""
    expected_ticker = str(ticker).upper()
    if journal_path.exists():
        with open(journal_path, "r", encoding="utf-8") as fh:
            journal = json.load(fh)
        stored_ticker = str(journal.get("ticker", "")).upper()
        if stored_ticker != expected_ticker:
            raise ValueError(
                f"Journal '{journal_path}' is locked to ticker '{stored_ticker}', "
                f"refusing to run with mismatched ticker '{expected_ticker}'"
            )
        return journal
    return _new_journal(ticker=expected_ticker)


def reset_stage0_after_fix(journal_path: Path, root_cause_note: str) -> dict[str, Any]:
    """Archive a halted streak, clear stale injections, and reset the 20-day counter (Finding 4)."""
    if not isinstance(root_cause_note, str) or not root_cause_note.strip():
        raise ValueError("root_cause_note must be a non-empty explanation of the fix")
    if not journal_path.exists():
        raise FileNotFoundError(f"Stage 0 journal not found: {journal_path}")

    with open(journal_path, "r", encoding="utf-8") as fh:
        journal = json.load(fh)

    if journal["active_streak_records"]:
        journal["archived_halted_streaks"].append(
            {
                "archived_at_utc": datetime.now(timezone.utc).isoformat(),
                "root_cause_note": root_cause_note.strip(),
                "prior_status": journal["status"],
                "records": journal["active_streak_records"],
                "last_parity_check": journal["last_parity_check"],
            }
        )
    journal["status"] = "NOT_STARTED"
    journal["clean_day_count"] = 0
    journal["restart_count"] = int(journal["restart_count"]) + 1
    journal["state"] = None
    # Clear pre-fix injection results so post-fix code must re-pass synthetic tests.
    journal["synthetic_injections"] = None
    journal["active_streak_records"] = []
    journal["last_parity_check"] = None
    journal["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(journal_path, journal)
    return journal


def record_stage0_injections(journal_path: Path, ticker: str = "SPY") -> dict[str, Any]:
    """Run both mandatory synthetic injection tests and update Stage 0 journal status (Finding 4)."""
    journal = load_or_init_journal(journal_path, ticker=ticker)
    inj = run_all_stage0_injections()
    inj["run_at_utc"] = datetime.now(timezone.utc).isoformat()
    journal["synthetic_injections"] = inj

    if journal["status"] != "HALTED_MISMATCH":
        if int(journal["clean_day_count"]) >= STAGE0_REQUIRED_DAYS and inj["all_passed"]:
            journal["status"] = "PASS_READY_FOR_STAGE1"
        elif not inj["all_passed"] and journal["status"] == "PASS_READY_FOR_STAGE1":
            journal["status"] = "IN_PROGRESS"

    journal["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    _atomic_write_json(journal_path, journal)
    return journal


def run_stage0_step(
    journal_path: Path,
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    trade_date: str | None = None,
    ticker: str = "SPY",
    run_injections_if_missing: bool = False,
    skip_if_already_logged: bool = False,
) -> dict[str, Any]:
    """Execute one Stage 0 shadow trading day and verify <= 1e-6 parity against `v3/portfolio_engine.py`."""
    journal = load_or_init_journal(journal_path, ticker=ticker)
    if journal["status"] == "HALTED_MISMATCH":
        raise RuntimeError(
            "Stage 0 is HALTED_MISMATCH. Investigate the parity failure and call "
            "reset_stage0_after_fix() to restart the 20-day counter."
        )

    eq_norm = normalize_price_df(eq_df, f"{ticker}_df")
    shy_norm = normalize_price_df(shy_df, "shy_df")

    eq_dates = list(eq_norm.index.astype(str))
    target_date = eq_dates[-1] if trade_date is None else str(trade_date)
    if target_date not in eq_norm.index:
        raise ValueError(f"trade_date '{target_date}' not found in {ticker} data")
    if target_date not in shy_norm.index:
        raise ValueError(f"trade_date '{target_date}' not found in SHY data")

    d_idx = eq_dates.index(target_date)
    if d_idx < 1:
        raise ValueError(f"Need at least one prior session before trade_date '{target_date}'")
    signal_date = eq_dates[d_idx - 1]
    if signal_date not in shy_norm.index:
        raise ValueError(f"signal_date '{signal_date}' missing from SHY data")

    prior_state = ShadowState.from_dict(journal["state"]) if journal["state"] is not None else None
    if prior_state is not None:
        if target_date == prior_state.last_date:
            if skip_if_already_logged:
                return journal
            raise ValueError(f"trade_date '{target_date}' was already logged in this Stage 0 streak")
        if target_date < prior_state.last_date:
            raise ValueError(
                f"trade_date '{target_date}' precedes last logged date '{prior_state.last_date}'"
            )
        # Guard against skipped trading days BEFORE writing anything to journal (Finding 2).
        if signal_date != prior_state.last_date:
            expected_next = (
                eq_dates[eq_dates.index(prior_state.last_date) + 1]
                if prior_state.last_date in eq_dates
                and eq_dates.index(prior_state.last_date) + 1 < len(eq_dates)
                else "the next trading session"
            )
            raise ValueError(
                f"Skipped trading day detected: cannot log '{target_date}' (prior session "
                f"'{signal_date}') immediately after '{prior_state.last_date}'. "
                f"Log '{expected_next}' first."
            )

    sig_info = compute_live_target_weight(
        eq_norm["close"],
        signal_date=signal_date,
        target_vol=LOCKED_TARGET_VOL,
        window=LOCKED_VOL_WINDOW,
    )

    rec, next_state = evaluate_live_day(
        state=prior_state,
        curr_date=target_date,
        signal_date=signal_date,
        target_eq_weight=float(sig_info["target_eq_weight"]),
        eq_open=float(eq_norm.loc[target_date, "open"]),
        eq_close=float(eq_norm.loc[target_date, "close"]),
        shy_open=float(shy_norm.loc[target_date, "open"]),
        shy_close=float(shy_norm.loc[target_date, "close"]),
        prev_eq_close=float(eq_norm.loc[signal_date, "close"]),
        prev_shy_close=float(shy_norm.loc[signal_date, "close"]),
        rebalance_buffer=LOCKED_REBALANCE_BUFFER,
        cost_rate=LOCKED_COST_RATE,
    )
    rec["live_realized_vol"] = float(sig_info["realized_vol"])
    rec["logged_at_utc"] = datetime.now(timezone.utc).isoformat()

    candidate_records = list(journal["active_streak_records"]) + [rec]
    parity = verify_parity_against_engine(
        candidate_records,
        eq_df=eq_norm,
        shy_df=shy_norm,
        target_vol=LOCKED_TARGET_VOL,
        window=LOCKED_VOL_WINDOW,
        rebalance_buffer=LOCKED_REBALANCE_BUFFER,
        cost_rate=LOCKED_COST_RATE,
        parity_tol=PARITY_TOL,
    )

    if run_injections_if_missing and journal["synthetic_injections"] is None:
        inj = run_all_stage0_injections()
        inj["run_at_utc"] = datetime.now(timezone.utc).isoformat()
        journal["synthetic_injections"] = inj

    journal["active_streak_records"] = candidate_records
    journal["state"] = next_state.to_dict()
    journal["last_parity_check"] = parity
    journal["updated_at_utc"] = datetime.now(timezone.utc).isoformat()

    if not parity["passed"]:
        journal["status"] = "HALTED_MISMATCH"
        journal["clean_day_count"] = 0
    else:
        journal["clean_day_count"] = len(candidate_records)
        inj_ok = bool(
            journal["synthetic_injections"] is not None
            and journal["synthetic_injections"].get("all_passed") is True
        )
        if journal["clean_day_count"] >= STAGE0_REQUIRED_DAYS and inj_ok:
            journal["status"] = "PASS_READY_FOR_STAGE1"
        else:
            journal["status"] = "IN_PROGRESS"

    _atomic_write_json(journal_path, journal)
    return journal


def run_stage0_catchup(
    journal_path: Path,
    eq_df: pd.DataFrame,
    shy_df: pd.DataFrame,
    ticker: str = "SPY",
    run_injections_if_missing: bool = False,
    skip_if_already_logged: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Log all unlogged completed NYSE sessions chronologically after `last_date`."""
    journal = load_or_init_journal(journal_path, ticker=ticker)
    if journal["status"] == "HALTED_MISMATCH":
        raise RuntimeError(
            "Stage 0 is HALTED_MISMATCH. Investigate the parity failure and call "
            "reset_stage0_after_fix() to restart the 20-day counter."
        )

    eq_norm = normalize_price_df(eq_df, f"{ticker}_df")
    shy_norm = normalize_price_df(shy_df, "shy_df")

    eq_dates = list(eq_norm.index.astype(str))
    shy_dates = list(shy_norm.index.astype(str))
    common_end = min(eq_dates[-1], shy_dates[-1])
    if common_end not in eq_norm.index or common_end not in shy_norm.index:
        raise ValueError(
            f"Latest common date '{common_end}' missing from {ticker}/SHY data"
        )

    eq_trimmed = eq_norm.loc[:common_end]
    shy_trimmed = shy_norm.loc[:common_end]

    prior_state = ShadowState.from_dict(journal["state"]) if journal["state"] is not None else None
    if prior_state is None:
        pending_dates = [common_end]
    else:
        if common_end == prior_state.last_date:
            if skip_if_already_logged:
                return journal, []
            raise ValueError(f"trade_date '{common_end}' was already logged in this Stage 0 streak")
        if common_end < prior_state.last_date:
            raise ValueError(
                f"Latest common date '{common_end}' precedes last logged date '{prior_state.last_date}'"
            )
        if prior_state.last_date not in eq_trimmed.index:
            raise ValueError(
                f"Last logged date '{prior_state.last_date}' not found in {ticker} data"
            )
        eq_tail = list(eq_trimmed.loc[prior_state.last_date:].index.astype(str))
        assert_exact_date_alignment(eq_tail, shy_trimmed, prior_state.last_date)
        pending_dates = eq_tail[1:]

    logged_dates: list[str] = []
    for trade_date in pending_dates:
        journal = run_stage0_step(
            journal_path,
            eq_df=eq_trimmed.loc[:trade_date],
            shy_df=shy_trimmed.loc[:trade_date],
            trade_date=trade_date,
            ticker=ticker,
            run_injections_if_missing=run_injections_if_missing,
            skip_if_already_logged=False,
        )
        logged_dates.append(trade_date)
        if journal["status"] == "HALTED_MISMATCH" or not journal["last_parity_check"]["passed"]:
            break

    return journal, logged_dates


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Genesis v3 Stage 0 Shadow-Run CLI (zero orders)")
    parser.add_argument("--journal", type=Path, default=DEFAULT_JOURNAL_PATH)
    parser.add_argument("--ticker", type=str, default="SPY")
    parser.add_argument(
        "--run-injections", action="store_true", help="Run mandatory V3-DEC-15 synthetic injections"
    )
    parser.add_argument(
        "--step-live", action="store_true", help="Fetch latest completed Yahoo bars and log 1 shadow day"
    )
    parser.add_argument(
        "--catch-up",
        action="store_true",
        help="Log all unlogged completed NYSE sessions chronologically after last_date",
    )
    parser.add_argument(
        "--trade-date", type=str, default=None, help="Optional YYYY-MM-DD completed session to log"
    )
    parser.add_argument(
        "--skip-if-already-logged",
        action="store_true",
        help="Exit 0 cleanly if the latest completed NYSE session is already logged (for holidays/cron)",
    )
    parser.add_argument(
        "--reset-after-fix", type=str, default=None, help="Archive halted streak with root-cause note"
    )
    args = parser.parse_args(argv)

    has_reset = args.reset_after_fix is not None
    if not (has_reset or args.run_injections or args.step_live):
        parser.error("Provide at least one action: --run-injections, --step-live, or --reset-after-fix")
    if args.trade_date is not None and not args.step_live:
        parser.error("--trade-date requires --step-live")
    if args.catch_up and not args.step_live:
        parser.error("--catch-up requires --step-live")
    if args.catch_up and args.trade_date is not None:
        parser.error("--catch-up cannot be combined with --trade-date")
    if args.skip_if_already_logged and not args.step_live:
        parser.error("--skip-if-already-logged requires --step-live")
    if has_reset and (args.run_injections or args.step_live):
        parser.error("--reset-after-fix cannot be combined with --run-injections or --step-live")

    if has_reset:
        j = reset_stage0_after_fix(args.journal, args.reset_after_fix)
        print(f"Stage 0 reset complete: status={j['status']}, restart_count={j['restart_count']}")
        return

    if args.run_injections:
        j = record_stage0_injections(args.journal, ticker=args.ticker)
        inj = j["synthetic_injections"]
        print(f"Stage 0 synthetic injections: all_passed={inj['all_passed']}, status={j['status']}")
        if not inj["all_passed"]:
            raise SystemExit(1)

    if args.step_live:
        prior_days = (
            int(load_or_init_journal(args.journal, ticker=args.ticker)["clean_day_count"])
            if args.journal.exists()
            else 0
        )
        eq_df = fetch_latest_completed_adj_bars(args.ticker)
        shy_df = fetch_latest_completed_adj_bars("SHY")
        if args.catch_up:
            j, logged_dates = run_stage0_catchup(
                args.journal,
                eq_df=eq_df,
                shy_df=shy_df,
                ticker=args.ticker,
                run_injections_if_missing=True,
                skip_if_already_logged=args.skip_if_already_logged,
            )
            if not logged_dates:
                print(
                    f"No new completed NYSE session (latest='{j['state']['last_date']}' already logged; "
                    f"status={j['status']}, clean_days={j['clean_day_count']}/{STAGE0_REQUIRED_DAYS})."
                )
                return
        else:
            j = run_stage0_step(
                args.journal,
                eq_df=eq_df,
                shy_df=shy_df,
                trade_date=args.trade_date,
                ticker=args.ticker,
                run_injections_if_missing=True,
                skip_if_already_logged=args.skip_if_already_logged,
            )
            if (
                args.skip_if_already_logged
                and int(j["clean_day_count"]) == prior_days
                and j["status"] != "HALTED_MISMATCH"
            ):
                print(
                    f"No new completed NYSE session (latest='{j['state']['last_date']}' already logged; "
                    f"status={j['status']}, clean_days={j['clean_day_count']}/{STAGE0_REQUIRED_DAYS})."
                )
                return
            logged_dates = [j["state"]["last_date"]]

        p = j["last_parity_check"]
        inj_passed = bool(
            j["synthetic_injections"] is not None
            and j["synthetic_injections"].get("all_passed") is True
        )
        if len(logged_dates) > 1:
            print(
                f"Stage 0 catch-up logged {len(logged_dates)} days ({logged_dates[0]}..{logged_dates[-1]}): "
                f"status={j['status']}, clean_days={j['clean_day_count']}/{STAGE0_REQUIRED_DAYS}, "
                f"max_weight_diff={p['max_weight_diff']:.3e}, parity_passed={p['passed']}, "
                f"injections_passed={inj_passed}"
            )
        else:
            print(
                f"Stage 0 day logged: date={j['state']['last_date']}, status={j['status']}, "
                f"clean_days={j['clean_day_count']}/{STAGE0_REQUIRED_DAYS}, "
                f"max_weight_diff={p['max_weight_diff']:.3e}, parity_passed={p['passed']}, "
                f"injections_passed={inj_passed}"
            )
        if not p["passed"]:
            raise SystemExit(2)
        if not inj_passed:
            raise SystemExit(3)


if __name__ == "__main__":
    main()
