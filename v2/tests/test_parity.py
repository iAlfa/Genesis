"""Synthetic unit and integration tests for v2/parity_check.py."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import types
import numpy as np
import pandas as pd
import pytest

from v2.parity_check import (
    compute_parity_for_ticker,
    convert_to_ny_date,
    evaluate_close_diffs,
    evaluate_sma_signals,
    fetch_alpaca_bars,
    main,
    sanitize_message,
)


def make_synthetic_dates(n: int, start_date: str = "2020-01-01") -> list[str]:
    dt_index = pd.bdate_range(start=start_date, periods=n)
    return [d.strftime("%Y-%m-%d") for d in dt_index]


def test_p1_parity_flip():
    """Verify known-difference cases that must flip P1 between PASS and FAIL."""
    dates = make_synthetic_dates(200)
    base_prices = np.linspace(100.0, 200.0, 200)

    # Case 1: Pass condition (differences <= 0.05%, within 0.1% threshold on 100% of days)
    df_y_adj = pd.DataFrame({"date": dates, "close": base_prices})
    df_a_adj_pass = pd.DataFrame({"date": dates, "close": base_prices * 1.0005})
    df_raw = pd.DataFrame({"date": dates, "close": base_prices})

    metrics_pass = compute_parity_for_ticker(
        ticker="SPY",
        feed="iex",
        df_yahoo_raw=df_raw,
        df_yahoo_adj=df_y_adj,
        df_alpaca_raw=df_raw,
        df_alpaca_adj=df_a_adj_pass,
    )
    assert metrics_pass["P1"] is True
    assert metrics_pass["p1"] is True
    assert metrics_pass["adjusted_close"]["pct_days_differing_gt_0_1"] == 0.0

    # Case 2: Fail condition (differences > 0.1% on 5 days out of 200 = 2.5% > 1.0%)
    prices_fail = base_prices.copy()
    prices_fail[:5] = prices_fail[:5] * 1.02  # 2.0% difference on 5 days
    df_a_adj_fail = pd.DataFrame({"date": dates, "close": prices_fail})

    metrics_fail = compute_parity_for_ticker(
        ticker="SPY",
        feed="iex",
        df_yahoo_raw=df_raw,
        df_yahoo_adj=df_y_adj,
        df_alpaca_raw=df_raw,
        df_alpaca_adj=df_a_adj_fail,
    )
    assert metrics_fail["P1"] is False
    assert metrics_fail["p1"] is False
    assert metrics_fail["adjusted_close"]["pct_days_differing_gt_0_1"] == 2.5


def test_p2_parity_flip_mismatch():
    """Verify known-difference cases that flip P2 between PASS and FAIL."""
    dates = make_synthetic_dates(300)
    # Monotonic linear sequence
    y_prices = np.linspace(100.0, 400.0, 300)

    df_y = pd.DataFrame({"date": dates, "close": y_prices})
    df_raw = pd.DataFrame({"date": dates, "close": y_prices})

    # Case 1: Pass condition (identical price trajectory -> 0% SMA signal mismatch)
    df_a_pass = pd.DataFrame({"date": dates, "close": y_prices * 1.0001})

    res_pass = compute_parity_for_ticker(
        ticker="SPY",
        feed="sip",
        df_yahoo_raw=df_raw,
        df_yahoo_adj=df_y,
        df_alpaca_raw=df_raw,
        df_alpaca_adj=df_a_pass,
    )
    assert res_pass["P2"] is True
    assert res_pass["p2"] is True
    assert res_pass["sma_signals"]["SMA150"]["pass"] is True
    assert res_pass["sma_signals"]["SMA200"]["pass"] is True
    assert res_pass["sma_signals"]["SMA250"]["pass"] is True

    # Case 2: Fail condition (engineer SMA250 signal inversion on > 1% of days)
    # For SMA250, days compared = 300 - 250 + 1 = 51 days.
    # We construct a series oscillating closely around SMA to cause mismatches on 5 days (5 / 51 = 9.8% > 1%)
    a_prices_fail = y_prices.copy()
    # At indices 260..265, force Yahoo > Yahoo_SMA but Alpaca < Alpaca_SMA
    y_sma250 = pd.Series(y_prices).rolling(250).mean().values
    for idx in range(260, 266):
        # Force alpaca below its SMA
        a_prices_fail[idx] = y_sma250[idx] - 5.0

    df_a_fail = pd.DataFrame({"date": dates, "close": a_prices_fail})
    res_fail = compute_parity_for_ticker(
        ticker="SPY",
        feed="sip",
        df_yahoo_raw=df_raw,
        df_yahoo_adj=df_y,
        df_alpaca_raw=df_raw,
        df_alpaca_adj=df_a_fail,
    )
    assert res_fail["P2"] is False
    assert res_fail["p2"] is False
    assert res_fail["sma_signals"]["SMA250"]["pass"] is False
    assert res_fail["sma_signals"]["SMA250"]["mismatch_count"] > 0


def test_p2_short_overlap_not_computable_fails():
    """Verify that overlap < SMA window sets days_compared='not computable' and P2 to FAIL."""
    dates = make_synthetic_dates(100)  # 100 days < 150 days
    prices = np.linspace(100.0, 150.0, 100)

    df = pd.DataFrame({"date": dates, "close": prices})
    res = compute_parity_for_ticker(
        ticker="SHY",
        feed="iex",
        df_yahoo_raw=df,
        df_yahoo_adj=df,
        df_alpaca_raw=df,
        df_alpaca_adj=df,
    )

    # Closes match perfectly, so P1 passes
    assert res["P1"] is True
    # But overlap is too short for SMA150, 200, 250 -> P2 must fail, never pass by default
    assert res["P2"] is False
    assert res["p2"] is False

    for sma_key in ["SMA150", "SMA200", "SMA250"]:
        assert res["sma_signals"][sma_key]["days_compared"] == "not computable"
        assert res["sma_signals"][sma_key]["mismatch_count"] == "not computable"
        assert res["sma_signals"][sma_key]["pass"] is False


def test_dates_differing_gt_0_5_capped_at_200():
    """Verify that dates differing > 0.5% are capped at 200 while preserving total count."""
    dates = make_synthetic_dates(250)
    y_prices = np.full(250, 100.0)
    # All 250 days differ by 1.0% (> 0.5%)
    a_prices = np.full(250, 101.0)

    df_y = pd.DataFrame({"date": dates, "close": y_prices})
    df_a = pd.DataFrame({"date": dates, "close": a_prices})

    metrics, _ = evaluate_close_diffs(df_y, df_a)
    assert metrics["dates_differing_gt_0_5_count"] == 250
    assert len(metrics["dates_differing_gt_0_5"]) == 200


def test_timezone_conversion():
    """Verify timestamps correctly convert to America/New_York calendar dates."""
    # UTC timestamp in evening corresponds to same day in New York
    dt1 = datetime(2024, 6, 15, 20, 0, 0, tzinfo=timezone.utc)
    assert convert_to_ny_date(dt1) == "2024-06-15"

    # UTC timestamp at 02:00:00 UTC corresponds to previous day in New York (22:00 EDT)
    dt2 = datetime(2024, 6, 16, 2, 0, 0, tzinfo=timezone.utc)
    assert convert_to_ny_date(dt2) == "2024-06-15"

    # ISO format string
    assert convert_to_ny_date("2024-06-16T02:00:00Z") == "2024-06-15"
    assert convert_to_ny_date("2024-06-15") == "2024-06-15"


def test_sanitize_message():
    """Verify sensitive tokens and credentialed patterns are thoroughly scrubbed."""
    keys = ["MY_FAKE_KEY_123", "MY_FAKE_SECRET_456"]
    raw = (
        "Error accessing https://user:pass@api.alpaca.markets/v2/bars?key=MY_FAKE_KEY_123 "
        "with APCA-API-KEY-ID: MY_FAKE_KEY_123 and secret MY_FAKE_SECRET_456"
    )
    clean = sanitize_message(raw, keys)
    assert "MY_FAKE_KEY_123" not in clean
    assert "MY_FAKE_SECRET_456" not in clean
    assert "://user:pass@" not in clean
    assert "[REDACTED]" in clean


def test_missing_env_vars_exit(monkeypatch, capsys):
    """Verify missing environment variables trigger exit naming variable without printing values."""
    monkeypatch.delenv("APCA_API_KEY_ID", raising=False)
    monkeypatch.delenv("APCA_API_SECRET_KEY", raising=False)

    with pytest.raises(SystemExit):
        main(["--feed", "iex"])

    captured = capsys.readouterr()
    assert "APCA_API_KEY_ID" in captured.err


def test_cli_argument_feed_validation():
    """Verify --feed argument is required and validated."""
    with pytest.raises(SystemExit):
        main([])

    with pytest.raises(SystemExit):
        main(["--feed", "unsupported_feed"])


def _setup_synthetic_repo(tmp_path: Path, n: int = 300) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    dates = make_synthetic_dates(n)
    base_prices = np.linspace(100.0, 200.0, n)

    raw_df = pd.DataFrame(
        {
            "date": dates,
            "open": base_prices,
            "high": base_prices,
            "low": base_prices,
            "close": base_prices,
            "adj_close": base_prices,
            "volume": 1000000,
            "dividends": 0.0,
            "stock_splits": 0.0,
        }
    )
    adj_df = pd.DataFrame(
        {
            "date": dates,
            "open": base_prices,
            "high": base_prices,
            "low": base_prices,
            "close": base_prices,
            "volume": 1000000,
        }
    )

    raw_df.to_csv(data_dir / "spy_daily_raw.csv", index=False)
    adj_df.to_csv(data_dir / "spy_daily_adj.csv", index=False)
    raw_df.to_csv(data_dir / "shy_daily_raw.csv", index=False)
    adj_df.to_csv(data_dir / "shy_daily_adj.csv", index=False)

    manifest_data = {
        "source_name": "Yahoo via yfinance",
        "fetch_timestamp_utc": "2026-11-06T18:54:00.684977+00:00",
        "yfinance_version": "1.8.0",
        "tickers": {
            "SPY": {
                "first_date": dates[0],
                "last_date": dates[-1],
                "row_count": len(dates),
                "raw_file": "spy_daily_raw.csv",
                "raw_sha256": "fake_sha_spy_raw",
                "adj_file": "spy_daily_adj.csv",
                "adj_sha256": "fake_sha_spy_adj",
            },
            "SHY": {
                "first_date": dates[0],
                "last_date": dates[-1],
                "row_count": len(dates),
                "raw_file": "shy_daily_raw.csv",
                "raw_sha256": "fake_sha_shy_raw",
                "adj_file": "shy_daily_adj.csv",
                "adj_sha256": "fake_sha_shy_adj",
            },
        },
        "files": {
            "spy_daily_raw.csv": {
                "ticker": "SPY",
                "series_type": "raw_unadjusted_with_actions",
                "row_count": len(dates),
                "first_date": dates[0],
                "last_date": dates[-1],
                "sha256": "fake_sha_spy_raw",
                "dividends_sum": 0.0,
                "stock_splits_sum": 0.0,
            },
            "spy_daily_adj.csv": {
                "ticker": "SPY",
                "series_type": "total_return_adjusted",
                "row_count": len(dates),
                "first_date": dates[0],
                "last_date": dates[-1],
                "sha256": "fake_sha_spy_adj",
            },
            "shy_daily_raw.csv": {
                "ticker": "SHY",
                "series_type": "raw_unadjusted_with_actions",
                "row_count": len(dates),
                "first_date": dates[0],
                "last_date": dates[-1],
                "sha256": "fake_sha_shy_raw",
                "dividends_sum": 0.0,
                "stock_splits_sum": 0.0,
            },
            "shy_daily_adj.csv": {
                "ticker": "SHY",
                "series_type": "total_return_adjusted",
                "row_count": len(dates),
                "first_date": dates[0],
                "last_date": dates[-1],
                "sha256": "fake_sha_shy_adj",
            },
        },
    }
    with open(data_dir / "MANIFEST.json", "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2)


def test_fake_keys_never_appear_in_stdout_stderr_or_json_normal_run(monkeypatch, capsys, tmp_path):
    """Test (b): Set fake keys, run main() with mocked client, assert fake values never appear."""
    fake_key = "FAKE_KEY_ID_ALPHA_77777777"
    fake_secret = "FAKE_SECRET_KEY_BETA_88888888"

    monkeypatch.setenv("APCA_API_KEY_ID", fake_key)
    monkeypatch.setenv("APCA_API_SECRET_KEY", fake_secret)

    monkeypatch.setattr("v2.parity_check.__file__", str(tmp_path / "parity_check.py"))
    _setup_synthetic_repo(tmp_path, n=300)

    dates = make_synthetic_dates(300)
    prices = np.linspace(100.0, 200.0, 300)
    mock_df = pd.DataFrame({"date": dates, "close": prices})

    # Mock fetch_alpaca_bars to avoid external calls and return synthetic data
    monkeypatch.setattr(
        "v2.parity_check.fetch_alpaca_bars",
        lambda *args, **kwargs: mock_df.copy(),
    )

    exit_code = 0
    try:
        main(["--feed", "iex"])
    except SystemExit as exc:
        exit_code = exc.code

    assert exit_code == 0

    metrics_file = tmp_path / "parity_metrics.json"
    assert metrics_file.exists()
    content = metrics_file.read_text(encoding="utf-8")
    parsed_json = json.loads(content)
    assert isinstance(parsed_json, dict)

    captured = capsys.readouterr()
    assert "P1=" in captured.out

    assert fake_key not in captured.out
    assert fake_key not in captured.err
    assert fake_key not in content
    assert fake_secret not in captured.out
    assert fake_secret not in captured.err
    assert fake_secret not in content


def test_fake_keys_never_appear_when_client_raises_exception_with_key(monkeypatch, capsys, tmp_path):
    """Test (c): Mocked client raises exception containing fake key; assert fake key never leaks."""
    fake_key = "FAKE_KEY_LEAK_TEST_999999"
    fake_secret = "FAKE_SECRET_LEAK_TEST_000000"

    monkeypatch.setenv("APCA_API_KEY_ID", fake_key)
    monkeypatch.setenv("APCA_API_SECRET_KEY", fake_secret)

    monkeypatch.setattr("v2.parity_check.__file__", str(tmp_path / "parity_check.py"))
    _setup_synthetic_repo(tmp_path, n=300)

    def mock_fetch_leak(*args, **kwargs):
        raise RuntimeError(
            f"Alpaca API error: Auth failed with key {fake_key} and secret {fake_secret} at https://api.alpaca.markets"
        )

    monkeypatch.setattr("v2.parity_check.fetch_alpaca_bars", mock_fetch_leak)

    with pytest.raises(SystemExit) as exc_info:
        main(["--feed", "sip"])

    assert exc_info.value.code == 1

    captured = capsys.readouterr()
    assert "[REDACTED]" in captured.err
    assert fake_key not in captured.out
    assert fake_key not in captured.err
    assert fake_secret not in captured.out
    assert fake_secret not in captured.err
    assert not (tmp_path / "parity_metrics.json").exists()


def test_fetch_alpaca_bars_sanitizes_exception_and_clears_cause(monkeypatch):
    """Test unit isolation of fetch_alpaca_bars: raises RuntimeError with scrubbed keys, no cause, and suppressed context."""
    fake_key = "FAKE_KEY_UNIT_111111"
    fake_secret = "FAKE_SECRET_UNIT_222222"

    class FakeClient:
        def __init__(self, api_key: str, secret_key: str):
            self.api_key = api_key
            self.secret_key = secret_key

        def get_stock_bars(self, request):
            raise Exception(f"Connection failed for key {self.api_key} and secret {self.secret_key}")

    class FakeStockBarsRequest:
        def __init__(
            self,
            symbol_or_symbols,
            timeframe,
            start,
            end,
            adjustment,
            feed,
        ):
            self.symbol_or_symbols = symbol_or_symbols
            self.timeframe = timeframe
            self.start = start
            self.end = end
            self.adjustment = adjustment
            self.feed = feed

    class FakeTimeFrame:
        Day = "day"

    class FakeAdjustment:
        RAW = "raw"
        ALL = "all"

    class FakeDataFeed:
        IEX = "iex"
        SIP = "sip"

    alpaca_mod = types.ModuleType("alpaca")
    data_mod = types.ModuleType("alpaca.data")
    historical_mod = types.ModuleType("alpaca.data.historical")
    requests_mod = types.ModuleType("alpaca.data.requests")
    timeframe_mod = types.ModuleType("alpaca.data.timeframe")
    enums_mod = types.ModuleType("alpaca.data.enums")

    historical_mod.StockHistoricalDataClient = FakeClient
    requests_mod.StockBarsRequest = FakeStockBarsRequest
    timeframe_mod.TimeFrame = FakeTimeFrame
    enums_mod.Adjustment = FakeAdjustment
    enums_mod.DataFeed = FakeDataFeed

    data_mod.historical = historical_mod
    data_mod.requests = requests_mod
    data_mod.timeframe = timeframe_mod
    data_mod.enums = enums_mod
    alpaca_mod.data = data_mod

    monkeypatch.setitem(sys.modules, "alpaca", alpaca_mod)
    monkeypatch.setitem(sys.modules, "alpaca.data", data_mod)
    monkeypatch.setitem(sys.modules, "alpaca.data.historical", historical_mod)
    monkeypatch.setitem(sys.modules, "alpaca.data.requests", requests_mod)
    monkeypatch.setitem(sys.modules, "alpaca.data.timeframe", timeframe_mod)
    monkeypatch.setitem(sys.modules, "alpaca.data.enums", enums_mod)

    with pytest.raises(RuntimeError) as exc_info:
        fetch_alpaca_bars(
            ticker="SPY",
            feed="iex",
            start_date="2024-01-01",
            end_date="2024-01-02",
            adjustment="raw",
            key_id=fake_key,
            secret_key=fake_secret,
        )

    err_str = str(exc_info.value)
    assert fake_key not in err_str
    assert fake_secret not in err_str
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__ is True
