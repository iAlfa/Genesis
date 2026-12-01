"""TDD unit tests for Tiingo vs. Yahoo Finance second-vendor parity auditor."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data_foundation.tiingo_parity import (
    DEFAULT_RETURN_TOL_BPS,
    compare_vendor_frames,
    fetch_tiingo_eod,
    get_tiingo_api_key,
    render_parity_markdown,
    sanitize_secret,
)


def _make_vendor_df(
    dates: list[str],
    adj_close: list[float],
    adj_open: list[float] | None = None,
    dividends: list[float] | None = None,
    split_factor: list[float] | None = None,
) -> pd.DataFrame:
    n = len(dates)
    return pd.DataFrame(
        {
            "date": dates,
            "adj_open": adj_open if adj_open is not None else adj_close,
            "adj_close": adj_close,
            "dividend": dividends if dividends is not None else [0.0] * n,
            "split_factor": split_factor if split_factor is not None else [1.0] * n,
        }
    )


def test_missing_api_key_fails_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TIINGO_API_KEY"):
        get_tiingo_api_key(dotenv_path=tmp_path / ".env")


def test_placeholder_api_key_fails_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TIINGO_API_KEY", "your_tiingo_api_token_here")
    with pytest.raises(RuntimeError, match="placeholder"):
        get_tiingo_api_key(dotenv_path=tmp_path / ".env")


def test_dotenv_loader_reads_local_file_without_overwriting_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nTIINGO_API_KEY="abc123validtoken"\n', encoding="utf-8")

    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    assert get_tiingo_api_key(dotenv_path=env_file) == "abc123validtoken"

    monkeypatch.setenv("TIINGO_API_KEY", "env_wins_token")
    assert get_tiingo_api_key(dotenv_path=env_file) == "env_wins_token"


def test_sanitize_secret_scrubs_token() -> None:
    secret = "super_secret_tiingo_token_999"
    msg = f"HTTP error with header Authorization: Token {secret} on /prices"
    cleaned = sanitize_secret(msg, secret)
    assert secret not in cleaned
    assert "[REDACTED]" in cleaned


def test_token_is_sent_only_in_authorization_header_never_in_url() -> None:
    captured: dict[str, Any] = {}

    class _FakeResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> list[dict[str, Any]]:
            return [
                {
                    "date": "2026-10-01T00:00:00.000Z",
                    "open": 82.0,
                    "close": 82.1,
                    "adjOpen": 82.0,
                    "adjClose": 82.1,
                    "divCash": 0.25,
                    "splitFactor": 1.0,
                }
            ]

    class _FakeSession:
        def get(self, url: str, params: dict[str, Any], headers: dict[str, str], timeout: int) -> _FakeResp:
            captured["url"] = url
            captured["params"] = params
            captured["headers"] = headers
            captured["timeout"] = timeout
            return _FakeResp()

    secret = "tok_test_header_only_12345"
    df = fetch_tiingo_eod(
        ticker="SHY",
        start_date="2026-10-01",
        end_date="2026-10-05",
        api_key=secret,
        session=_FakeSession(),
    )
    assert secret not in captured["url"]
    assert all(secret not in str(v) for v in captured["params"].values())
    assert captured["headers"]["Authorization"] == f"Token {secret}"
    assert captured["headers"]["Content-Type"] == "application/json"
    assert list(df["date"]) == ["2026-10-01"]
    assert float(df["dividend"].iloc[0]) == pytest.approx(0.25)


def test_compare_perfect_match_passes() -> None:
    dates = ["2026-09-29", "2026-09-30", "2026-10-01", "2026-10-02"]
    prices = [100.0, 101.0, 100.5, 102.0]
    divs = [0.0, 0.0, 0.30, 0.0]
    yh = _make_vendor_df(dates, prices, dividends=divs)
    ti = _make_vendor_df(dates, prices, dividends=divs)

    res = compare_vendor_frames("SPY", yh, ti)
    assert res["status"] == "PASS"
    assert res["overlap_days"] == 4
    assert res["max_ret_diff_bps"] == pytest.approx(0.0, abs=1e-12)
    assert res["days_over_return_tol"] == 0
    assert res["tiingo_only_div_dates"] == []
    assert res["yahoo_only_div_dates"] == []
    assert res["split_mismatches"] == []


def test_compare_detects_missing_yahoo_dividend_like_roadmap_a8() -> None:
    """Reproduces ROADMAP.md A8: Yahoo drops 2026-10-01 & 2026-11-02 SHY dividends."""
    dates = ["2026-09-30", "2026-10-01", "2026-10-30", "2026-11-02"]
    # Tiingo properly reflects two $0.30 dividends (~36 bps each) in adjClose
    ti_close = [82.00, 82.30, 82.50, 82.80]
    ti_divs = [0.0, 0.30, 0.0, 0.30]
    # Yahoo misses both dividends -> adjClose drops ~36 bps on both ex-dates
    yh_close = [82.00, 82.00, 82.20, 82.20]
    yh_divs = [0.0, 0.0, 0.0, 0.0]

    res = compare_vendor_frames(
        "SHY",
        _make_vendor_df(dates, yh_close, dividends=yh_divs),
        _make_vendor_df(dates, ti_close, dividends=ti_divs),
    )
    assert res["status"] == "FAIL"
    assert res["tiingo_only_div_dates"] == ["2026-10-01", "2026-11-02"]
    assert res["days_over_return_tol"] == 2
    assert res["max_ret_diff_bps"] > DEFAULT_RETURN_TOL_BPS


def test_compare_detects_adjusted_return_spike_above_tolerance() -> None:
    dates = ["2026-01-02", "2026-01-05", "2026-01-06"]
    ti_close = [100.0, 101.0, 102.0]
    yh_close = [100.0, 101.12, 102.12]  # ~11.88 bps jump on 2026-01-05
    res = compare_vendor_frames(
        "GLD",
        _make_vendor_df(dates, yh_close),
        _make_vendor_df(dates, ti_close),
        return_tol_bps=5.0,
    )
    assert res["status"] == "FAIL"
    assert res["days_over_return_tol"] >= 1
    assert res["worst_return_outliers"][0]["date"] == "2026-01-05"


def test_compare_detects_missing_dates_and_split_mismatch() -> None:
    yh = _make_vendor_df(
        ["2026-01-02", "2026-01-05"],
        [100.0, 101.0],
        split_factor=[1.0, 1.0],
    )
    ti = _make_vendor_df(
        ["2026-01-02", "2026-01-05", "2026-01-06"],
        [100.0, 101.0, 102.0],
        split_factor=[1.0, 2.0, 1.0],
    )
    res = compare_vendor_frames("AGG", yh, ti)
    assert res["status"] == "FAIL"
    assert res["tiingo_only_dates"] == ["2026-01-06"]
    assert len(res["split_mismatches"]) == 1
    assert res["split_mismatches"][0]["date"] == "2026-01-05"


def test_compare_detects_adj_open_ratio_discrepancy() -> None:
    dates = ["2026-01-02", "2026-01-05"]
    ti = _make_vendor_df(dates, [100.0, 101.0], adj_open=[99.5, 100.5])
    yh = _make_vendor_df(dates, [100.0, 101.0], adj_open=[99.5, 102.0])  # distorted open
    res = compare_vendor_frames("IEF", yh, ti, open_ratio_tol=1e-3)
    assert res["status"] == "FAIL"
    assert res["max_adj_open_rel_diff"] > 1e-3


def test_render_markdown_report_contains_summary_and_no_secret() -> None:
    dates = ["2026-01-02", "2026-01-05"]
    res = compare_vendor_frames(
        "SPY",
        _make_vendor_df(dates, [100.0, 101.0]),
        _make_vendor_df(dates, [100.0, 101.0]),
    )
    md = render_parity_markdown([res], start_date="2026-01-02", end_date="2026-01-05")
    assert "| SPY |" in md
    assert "PASS" in md
    assert "TIINGO_API_KEY" not in md
