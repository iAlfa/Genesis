"""100% synthetic unit tests for Genesis v3 Stage 0 Shadow-Run Harness (V3-DEC-15)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from v3.shadow.decision import PARITY_TOL, STAGE0_REQUIRED_DAYS, compute_live_target_weight
from v3.shadow.injections import run_all_stage0_injections
from v3.shadow.runner import (
    drop_incomplete_nyse_bar,
    fetch_latest_completed_adj_bars,
    main as shadow_cli_main,
    record_stage0_injections,
    reset_stage0_after_fix,
    run_stage0_catchup,
    run_stage0_step,
)
from v3.tests.conftest import make_synthetic_ohlc


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Invalid RFC-8259 JSON constant: {token}")


def test_stage0_mandatory_synthetic_injections_pass() -> None:
    res = run_all_stage0_injections()
    assert res["all_passed"] is True

    vol = res["tests"]["vol_spike_next_open_derisking"]
    assert vol["passed"] is True
    assert vol["derisk_traded"] is True
    assert vol["actual_derisk_weight"] < 0.50
    assert vol["max_weight_parity_diff"] <= PARITY_TOL

    buf = res["tests"]["rebalance_buffer_5pp_bracket"]
    assert buf["passed"] is True
    assert buf["hold_0499_ok"] is True
    assert buf["hold_0500_ok"] is True
    assert buf["trade_0501_ok"] is True
    assert buf["max_weight_parity_diff"] <= PARITY_TOL


def test_stage0_full_20_day_shadow_streak_reaches_pass_ready_for_stage1(tmp_path: Path) -> None:
    rng = np.random.default_rng(2026)
    eq_rets = np.concatenate(
        [rng.normal(0.0005, 0.006, 50), rng.normal(-0.002, 0.018, 12), rng.normal(0.001, 0.007, 13)]
    )
    shy_rets = np.full(len(eq_rets), 0.00015)

    eq_df = make_synthetic_ohlc(eq_rets, start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(shy_rets, start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    record_stage0_injections(journal_path)

    start_idx = 45
    last_j = None
    for step in range(STAGE0_REQUIRED_DAYS):
        d = dates[start_idx + step]
        last_j = run_stage0_step(
            journal_path,
            eq_df=eq_df.iloc[: start_idx + step + 1],
            shy_df=shy_df.iloc[: start_idx + step + 1],
            trade_date=d,
        )
        assert last_j["last_parity_check"]["passed"] is True
        assert last_j["last_parity_check"]["max_weight_diff"] <= 1e-12
        if step < STAGE0_REQUIRED_DAYS - 1:
            assert last_j["status"] == "IN_PROGRESS"

    assert last_j is not None
    assert last_j["clean_day_count"] == STAGE0_REQUIRED_DAYS
    assert last_j["status"] == "PASS_READY_FOR_STAGE1"

    parsed = json.loads(
        journal_path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant
    )
    assert parsed["status"] == "PASS_READY_FOR_STAGE1"

    with pytest.raises(ValueError, match="already logged"):
        run_stage0_step(
            journal_path,
            eq_df=eq_df.iloc[: start_idx + STAGE0_REQUIRED_DAYS],
            shy_df=shy_df.iloc[: start_idx + STAGE0_REQUIRED_DAYS],
            trade_date=dates[start_idx + STAGE0_REQUIRED_DAYS - 1],
        )


def test_finding1_ex_dividend_retroactive_rescaling_maintains_exact_parity(tmp_path: Path) -> None:
    """Finding 1: Monthly SHY & quarterly SPY ex-div downward rescaling between Day t and Day t+1."""
    rng = np.random.default_rng(11)
    eq_df = make_synthetic_ohlc(rng.normal(0.0005, 0.011, 55), start_date="2026-01-02", initial_close=500.0)
    shy_df = make_synthetic_ohlc(np.full(55, 0.00015), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    # Day 1 logged BEFORE ex-dividend rescaling occurs
    j1 = run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45])
    assert j1["last_parity_check"]["passed"] is True

    # On Day 2 (ex-dividend date), Yahoo retroactively scales ALL prior rows (0..45) down by
    # dividend factor (~0.9970 for SHY $0.244/82, ~0.9965 for SPY) while Day 2 bar is unscaled!
    eq_day2 = eq_df.iloc[:47].copy()
    shy_day2 = shy_df.iloc[:47].copy()
    for col in ("open", "high", "low", "close"):
        eq_day2.loc[eq_day2.index[:46], col] = eq_day2.loc[eq_day2.index[:46], col] * 0.9965
        shy_day2.loc[shy_day2.index[:46], col] = shy_day2.loc[shy_day2.index[:46], col] * 0.9970

    j2 = run_stage0_step(journal_path, eq_day2, shy_day2, trade_date=dates[46])
    assert j2["last_parity_check"]["passed"] is True
    assert j2["last_parity_check"]["max_weight_diff"] <= 1e-12
    assert j2["last_parity_check"]["max_equity_diff"] <= 1e-12
    assert j2["clean_day_count"] == 2


def test_finding2_and_3_skipped_day_out_of_order_and_ticker_mismatch_leave_journal_untouched(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(19)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 55), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(55, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45], ticker="SPY")
    snapshot_before = journal_path.read_text(encoding="utf-8")

    # Skipping dates[46] and trying to log dates[47] must fail without touching disk
    with pytest.raises(ValueError, match="Skipped trading day"):
        run_stage0_step(journal_path, eq_df.iloc[:48], shy_df.iloc[:48], trade_date=dates[47], ticker="SPY")
    assert journal_path.read_text(encoding="utf-8") == snapshot_before

    # Earlier out-of-order date must fail without touching disk
    with pytest.raises(ValueError, match="precedes last logged date"):
        run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[44], ticker="SPY")
    assert journal_path.read_text(encoding="utf-8") == snapshot_before

    # Mismatched ticker against existing SPY journal must fail without touching disk
    with pytest.raises(ValueError, match="locked to ticker 'SPY'"):
        run_stage0_step(journal_path, eq_df.iloc[:47], shy_df.iloc[:47], trade_date=dates[46], ticker="EFA")
    assert journal_path.read_text(encoding="utf-8") == snapshot_before


def test_finding4_and_9_mismatch_halt_reset_clears_injections_and_demotes_on_failed_injection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(7)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 60), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(60, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    record_stage0_injections(journal_path)
    j1 = run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45])
    assert j1["clean_day_count"] == 1
    assert j1["synthetic_injections"]["all_passed"] is True

    # Finding 9: Force mismatch cleanly via monkeypatch (no production test hook)
    monkeypatch.setattr(
        "v3.shadow.runner.compute_live_target_weight",
        lambda *a, **kw: {
            "signal_date": dates[45],
            "realized_vol": 0.16,
            "target_eq_weight": 0.123456,
            "target_shy_weight": 1.0 - 0.123456,
        },
    )
    j2 = run_stage0_step(journal_path, eq_df.iloc[:47], shy_df.iloc[:47], trade_date=dates[46])
    assert j2["status"] == "HALTED_MISMATCH"
    assert j2["clean_day_count"] == 0
    assert j2["last_parity_check"]["passed"] is False

    # Re-running injections while halted must NOT promote out of HALTED_MISMATCH
    j_inj_halted = record_stage0_injections(journal_path)
    assert j_inj_halted["status"] == "HALTED_MISMATCH"

    with pytest.raises(RuntimeError, match="HALTED_MISMATCH"):
        run_stage0_step(journal_path, eq_df.iloc[:48], shy_df.iloc[:48], trade_date=dates[47])

    # Finding 4: Reset rejects missing path & blank note, and clears stale synthetic_injections
    with pytest.raises(FileNotFoundError):
        reset_stage0_after_fix(tmp_path / "nonexistent.json", "fix note")
    with pytest.raises(ValueError, match="non-empty"):
        reset_stage0_after_fix(journal_path, "   ")

    jr = reset_stage0_after_fix(journal_path, "Fixed simulated weight bug")
    assert jr["status"] == "NOT_STARTED"
    assert jr["restart_count"] == 1
    assert jr["synthetic_injections"] is None
    assert len(jr["archived_halted_streaks"]) == 1

    # Finding 4: Failed injection re-run demotes PASS_READY_FOR_STAGE1 back to IN_PROGRESS
    jr["status"] = "PASS_READY_FOR_STAGE1"
    jr["clean_day_count"] = STAGE0_REQUIRED_DAYS
    journal_path.write_text(json.dumps(jr), encoding="utf-8")
    monkeypatch.setattr(
        "v3.shadow.runner.run_all_stage0_injections",
        lambda: {"all_passed": False, "tests": {}},
    )
    j_demoted = record_stage0_injections(journal_path)
    assert j_demoted["status"] == "IN_PROGRESS"


def test_finding5_and_6_intraday_nan_bar_utc_holiday_and_cli_validation(tmp_path: Path) -> None:
    # Finding 5: UTC timestamp (2026-11-27 01:00 UTC == Thanksgiving 2026-11-26 20:00 NY)
    # drops stray Thanksgiving holiday bar "2026-11-26"
    holiday_df = pd.DataFrame(
        {
            "date": ["2026-11-25", "2026-11-26"],
            "open": [100.0, 101.0],
            "high": [101.0, 102.0],
            "low": [99.0, 100.0],
            "close": [100.5, 101.5],
            "volume": [1000, 0],
        }
    )
    utc_ts = pd.Timestamp("2026-11-27 01:00:00", tz="UTC")
    assert drop_incomplete_nyse_bar(holiday_df, now_ny=utc_ts)["date"].tolist() == ["2026-11-25"]

    # Finding 5: Intraday bar with NaN is dropped BEFORE NaN validation inside fetch_latest_completed_adj_bars
    raw_hist = pd.DataFrame(
        {
            "Open": [100.0, float("nan")],
            "High": [101.0, float("nan")],
            "Low": [99.0, float("nan")],
            "Close": [100.5, float("nan")],
            "Volume": [1000, 0],
        },
        index=pd.to_datetime(["2026-11-19", "2026-11-20"]),
    )

    class _MockTk:
        def history(self, **kwargs):
            return raw_hist

    before_close = pd.Timestamp("2026-11-20 14:00:00", tz="America/New_York")
    with patch("v3.shadow.runner.yf.Ticker", return_value=_MockTk()):
        fetched = fetch_latest_completed_adj_bars("SPY", now_ny=before_close)
    assert fetched["date"].tolist() == ["2026-11-19"]

    # Post-close (16:30 NY after 16:00 close) retains the completed bar
    completed_df = pd.DataFrame(
        {
            "date": ["2026-11-19", "2026-11-20"],
            "open": [100.0, 101.0],
            "high": [101.0, 102.0],
            "low": [99.0, 100.0],
            "close": [100.5, 101.5],
            "volume": [1000, 1200],
        }
    )
    after_close = pd.Timestamp("2026-11-20 16:30:00", tz="America/New_York")
    assert drop_incomplete_nyse_bar(completed_df, now_ny=after_close)["date"].tolist() == [
        "2026-11-19",
        "2026-11-20",
    ]

    # Finding 6: CLI strict error handling
    with pytest.raises(SystemExit):
        shadow_cli_main(["--journal", str(tmp_path / "j.json")])
    with pytest.raises(SystemExit):
        shadow_cli_main(["--journal", str(tmp_path / "j.json"), "--trade-date", "2026-11-20"])
    with pytest.raises(SystemExit):
        shadow_cli_main(["--journal", str(tmp_path / "j.json"), "--reset-after-fix", "note", "--step-live"])
    with pytest.raises(SystemExit):
        shadow_cli_main(["--journal", str(tmp_path / "j.json"), "--skip-if-already-logged"])
    with pytest.raises(ValueError, match="non-empty"):
        shadow_cli_main(["--journal", str(tmp_path / "j.json"), "--reset-after-fix", ""])


def test_skip_if_already_logged_is_holiday_safe_noop(tmp_path: Path) -> None:
    rng = np.random.default_rng(31)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 50), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(50, 0.0001), start_date="2026-01-02", initial_close=82.0)
    d = str(eq_df["date"].iloc[45])

    journal_path = tmp_path / "shadow_journal.json"
    j1 = run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=d)
    before_text = journal_path.read_text(encoding="utf-8")

    # Holiday / duplicate cron run with skip_if_already_logged=True returns cleanly without writing
    j2 = run_stage0_step(
        journal_path,
        eq_df.iloc[:46],
        shy_df.iloc[:46],
        trade_date=d,
        skip_if_already_logged=True,
    )
    assert j2["clean_day_count"] == j1["clean_day_count"] == 1
    assert journal_path.read_text(encoding="utf-8") == before_text


def test_catchup_logs_multiple_missed_sessions_chronologically_with_exact_parity(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(42)
    eq_df = make_synthetic_ohlc(
        rng.normal(0.0005, 0.012, 55), start_date="2026-01-02", initial_close=500.0
    )
    shy_df = make_synthetic_ohlc(
        np.full(55, 0.00015), start_date="2026-01-02", initial_close=82.0
    )
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    j1 = run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45])
    assert j1["clean_day_count"] == 1

    # Retroactive ex-dividend rescaling across rows 0..45 + 4 unlogged completed sessions (46..49)
    eq_day5 = eq_df.iloc[:50].copy()
    shy_day5 = shy_df.iloc[:50].copy()
    for col in ("open", "high", "low", "close"):
        eq_day5.loc[eq_day5.index[:46], col] = eq_day5.loc[eq_day5.index[:46], col] * 0.9965
        shy_day5.loc[shy_day5.index[:46], col] = shy_day5.loc[shy_day5.index[:46], col] * 0.9970

    j, logged = run_stage0_catchup(
        journal_path,
        eq_df=eq_day5,
        shy_df=shy_day5,
        skip_if_already_logged=True,
    )
    assert logged == dates[46:50]
    assert j["clean_day_count"] == 5
    assert j["state"]["last_date"] == dates[49]
    assert j["last_parity_check"]["passed"] is True
    assert j["last_parity_check"]["max_weight_diff"] <= 1e-12
    assert j["last_parity_check"]["max_equity_diff"] <= 1e-12

    records = j["active_streak_records"]
    assert len(records) == 5
    for k in range(1, len(records)):
        assert records[k]["signal_date"] == records[k - 1]["date"]

    # Re-calling with no new sessions is a clean no-op when skip_if_already_logged=True
    snapshot = journal_path.read_text(encoding="utf-8")
    j_noop, logged_noop = run_stage0_catchup(
        journal_path,
        eq_df=eq_day5,
        shy_df=shy_day5,
        skip_if_already_logged=True,
    )
    assert logged_noop == []
    assert j_noop["clean_day_count"] == 5
    assert journal_path.read_text(encoding="utf-8") == snapshot

    # Re-calling with skip_if_already_logged=False rejects duplicate logging
    with pytest.raises(ValueError, match="already logged"):
        run_stage0_catchup(
            journal_path,
            eq_df=eq_day5,
            shy_df=shy_day5,
            skip_if_already_logged=False,
        )
    assert journal_path.read_text(encoding="utf-8") == snapshot


def test_catchup_caps_at_latest_common_date_and_rejects_stale_or_interior_gap(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(99)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 55), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(55, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45])

    # SPY ahead of SHY by 1 bar -> cap at dates[47]
    j_cap, logged_cap = run_stage0_catchup(
        journal_path,
        eq_df=eq_df.iloc[:49],
        shy_df=shy_df.iloc[:48],
        skip_if_already_logged=True,
    )
    assert logged_cap == [dates[46], dates[47]]
    assert j_cap["clean_day_count"] == 3
    assert j_cap["state"]["last_date"] == dates[47]

    # SHY ahead of SPY by 1 bar while SPY is still at dates[47] -> no-op
    snapshot_at_47 = journal_path.read_text(encoding="utf-8")
    j_shy_ahead, logged_shy_ahead = run_stage0_catchup(
        journal_path,
        eq_df=eq_df.iloc[:48],
        shy_df=shy_df.iloc[:49],
        skip_if_already_logged=True,
    )
    assert logged_shy_ahead == []
    assert j_shy_ahead["clean_day_count"] == 3
    assert journal_path.read_text(encoding="utf-8") == snapshot_at_47

    # Stale data (common_end < last_date) -> raises ValueError without modifying journal
    with pytest.raises(ValueError, match="precedes last logged date"):
        run_stage0_catchup(
            journal_path,
            eq_df=eq_df.iloc[:47],
            shy_df=shy_df.iloc[:47],
            skip_if_already_logged=True,
        )
    assert journal_path.read_text(encoding="utf-8") == snapshot_at_47

    # Interior missing bar in SHY (drop dates[48] while keeping dates[49]) -> fails before any write
    shy_with_gap = shy_df.iloc[:50].drop(index=48).reset_index(drop=True)
    with pytest.raises(ValueError, match="misalignment"):
        run_stage0_catchup(
            journal_path,
            eq_df=eq_df.iloc[:50],
            shy_df=shy_with_gap,
            skip_if_already_logged=True,
        )
    assert journal_path.read_text(encoding="utf-8") == snapshot_at_47


def test_catchup_first_day_on_new_journal_logs_only_latest_common_session(
    tmp_path: Path,
) -> None:
    rng = np.random.default_rng(17)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 54), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(54, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()
    assert len(dates) == 55

    journal_path = tmp_path / "fresh_shadow_journal.json"
    j, logged = run_stage0_catchup(journal_path, eq_df=eq_df, shy_df=shy_df)
    assert logged == [dates[54]]
    assert j["clean_day_count"] == 1
    assert j["state"]["last_date"] == dates[54]
    assert j["status"] == "IN_PROGRESS"


def test_catchup_halts_immediately_on_mid_streak_parity_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(77)
    eq_df = make_synthetic_ohlc(rng.normal(0.0004, 0.01, 55), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(55, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "shadow_journal.json"
    run_stage0_step(journal_path, eq_df.iloc[:46], shy_df.iloc[:46], trade_date=dates[45])

    def _corrupt_on_signal_46(
        eq_closes: pd.Series,
        signal_date: str,
        **kwargs: object,
    ) -> dict[str, float | str]:
        if str(signal_date) == dates[46]:
            return {
                "signal_date": str(signal_date),
                "realized_vol": 0.16,
                "target_eq_weight": 0.123456,
                "target_shy_weight": 1.0 - 0.123456,
            }
        return compute_live_target_weight(eq_closes, signal_date=signal_date, **kwargs)

    monkeypatch.setattr("v3.shadow.runner.compute_live_target_weight", _corrupt_on_signal_46)

    j, logged = run_stage0_catchup(journal_path, eq_df=eq_df.iloc[:49], shy_df=shy_df.iloc[:49])
    assert logged == [dates[46], dates[47]]
    assert j["status"] == "HALTED_MISMATCH"
    assert j["clean_day_count"] == 0
    assert j["last_parity_check"]["passed"] is False
    assert j["state"]["last_date"] == dates[47]

    with pytest.raises(RuntimeError, match="HALTED_MISMATCH"):
        run_stage0_catchup(journal_path, eq_df=eq_df.iloc[:49], shy_df=shy_df.iloc[:49])


def test_catchup_cli_flags_and_workflow_invocation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(SystemExit):
        shadow_cli_main(["--journal", str(tmp_path / "j.json"), "--catch-up"])
    with pytest.raises(SystemExit):
        shadow_cli_main(
            ["--journal", str(tmp_path / "j.json"), "--step-live", "--catch-up", "--trade-date", "2026-11-20"]
        )

    rng = np.random.default_rng(123)
    eq_df = make_synthetic_ohlc(rng.normal(0.0005, 0.01, 55), start_date="2026-01-02")
    shy_df = make_synthetic_ohlc(np.full(55, 0.0001), start_date="2026-01-02", initial_close=82.0)
    dates = eq_df["date"].tolist()

    journal_path = tmp_path / "cli_shadow_journal.json"
    run_stage0_step(
        journal_path,
        eq_df.iloc[:46],
        shy_df.iloc[:46],
        trade_date=dates[45],
        run_injections_if_missing=True,
    )

    def _mock_fetch(ticker: str, **kwargs: object) -> pd.DataFrame:
        return eq_df.iloc[:49].copy() if ticker == "SPY" else shy_df.iloc[:49].copy()

    monkeypatch.setattr("v3.shadow.runner.fetch_latest_completed_adj_bars", _mock_fetch)

    shadow_cli_main(
        ["--journal", str(journal_path), "--step-live", "--catch-up", "--skip-if-already-logged"]
    )
    after_catchup = json.loads(journal_path.read_text(encoding="utf-8"))
    assert after_catchup["clean_day_count"] == 4
    assert after_catchup["state"]["last_date"] == dates[48]
    assert after_catchup["last_parity_check"]["passed"] is True

    # Duplicate CLI invocation with --skip-if-already-logged is a clean no-op
    snapshot = journal_path.read_text(encoding="utf-8")
    shadow_cli_main(
        ["--journal", str(journal_path), "--step-live", "--catch-up", "--skip-if-already-logged"]
    )
    assert journal_path.read_text(encoding="utf-8") == snapshot

    # Mid-catch-up parity failure via CLI exits with code 2
    def _mock_fetch_more(ticker: str, **kwargs: object) -> pd.DataFrame:
        return eq_df.iloc[:51].copy() if ticker == "SPY" else shy_df.iloc[:51].copy()

    def _corrupt_on_signal_49(
        eq_closes: pd.Series,
        signal_date: str,
        **kwargs: object,
    ) -> dict[str, float | str]:
        if str(signal_date) == dates[49]:
            return {
                "signal_date": str(signal_date),
                "realized_vol": 0.16,
                "target_eq_weight": 0.234567,
                "target_shy_weight": 1.0 - 0.234567,
            }
        return compute_live_target_weight(eq_closes, signal_date=signal_date, **kwargs)

    monkeypatch.setattr("v3.shadow.runner.fetch_latest_completed_adj_bars", _mock_fetch_more)
    monkeypatch.setattr("v3.shadow.runner.compute_live_target_weight", _corrupt_on_signal_49)

    with pytest.raises(SystemExit) as exc_info:
        shadow_cli_main(["--journal", str(journal_path), "--step-live", "--catch-up"])
    assert exc_info.value.code == 2
    halted = json.loads(journal_path.read_text(encoding="utf-8"))
    assert halted["status"] == "HALTED_MISMATCH"
    assert halted["state"]["last_date"] == dates[50]


def test_fetch_retries_transient_nan_and_empty_history() -> None:
    nan_hist = pd.DataFrame(
        {
            "Open": [100.0, float("nan")],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, float("nan")],
            "Volume": [1000, 1200],
        },
        index=pd.to_datetime(["2026-12-17", "2026-12-18"]),
    )
    clean_hist = pd.DataFrame(
        {
            "Open": [100.0, 101.0],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, 101.5],
            "Volume": [1000, 1200],
        },
        index=pd.to_datetime(["2026-12-17", "2026-12-18"]),
    )
    after_close = pd.Timestamp("2026-12-19 01:00:00", tz="America/New_York")

    responses = [pd.DataFrame(), nan_hist, clean_hist]
    calls = {"count": 0}

    class _FlakyTk:
        def history(self, **kwargs):
            idx = calls["count"]
            calls["count"] += 1
            return responses[idx]

    with patch("v3.shadow.runner.yf.Ticker", return_value=_FlakyTk()):
        fetched = fetch_latest_completed_adj_bars(
            "SPY",
            now_ny=after_close,
            max_retries=3,
            retry_delay_sec=0.0,
        )
    assert calls["count"] == 3
    assert fetched["date"].tolist() == ["2026-12-17", "2026-12-18"]
    assert not fetched.isna().any().any()


def test_fetch_reports_exact_nan_dates_and_columns_after_retries_exhausted() -> None:
    nan_hist = pd.DataFrame(
        {
            "Open": [100.0, float("nan")],
            "High": [101.0, 102.0],
            "Low": [99.0, 100.0],
            "Close": [100.5, float("nan")],
            "Volume": [1000, 1200],
        },
        index=pd.to_datetime(["2026-12-17", "2026-12-18"]),
    )
    after_close = pd.Timestamp("2026-12-19 01:00:00", tz="America/New_York")
    calls = {"count": 0}

    class _BrokenTk:
        def history(self, **kwargs):
            calls["count"] += 1
            return nan_hist

    with patch("v3.shadow.runner.yf.Ticker", return_value=_BrokenTk()):
        with pytest.raises(ValueError, match=r"2026-12-18.*open.*close"):
            fetch_latest_completed_adj_bars(
                "SPY",
                now_ny=after_close,
                max_retries=2,
                retry_delay_sec=0.0,
            )
    assert calls["count"] == 2
