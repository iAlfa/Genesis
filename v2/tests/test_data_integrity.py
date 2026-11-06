"""Pytest suite for daily data integrity and forensic audit validation.

Direct data tests (no circular assertions):
- Validates disk file existence and cryptographic SHA256 checksums from MANIFEST.json.
- Validates row counts, column schemas, dividends, and stock splits.
- Validates monotonic date ordering and absence of duplicates.
- Validates strictly positive prices (> 0) and non-negative volume (>= 0).
- Validates zero missing scheduled NYSE trading sessions via pandas_market_calendars.
- Validates extreme return volatility anomalies directly from saved adjusted close series.
- Validates independent mathematical reconstruction of adjusted close from raw close,
  dividends, and stock splits (asserting max diff <= $0.001).
"""

import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pandas_market_calendars as mcal
import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MANIFEST_PATH = DATA_DIR / "MANIFEST.json"
METRICS_PATH = BASE_DIR / "integrity_metrics.json"


@pytest.fixture(scope="module")
def manifest():
    assert MANIFEST_PATH.exists(), f"Missing manifest file: {MANIFEST_PATH}"
    with open(MANIFEST_PATH, "r") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def datasets():
    data = {}
    for ticker in ["spy", "shy"]:
        raw_p = DATA_DIR / f"{ticker}_daily_raw.csv"
        adj_p = DATA_DIR / f"{ticker}_daily_adj.csv"
        assert raw_p.exists(), f"Missing file: {raw_p}"
        assert adj_p.exists(), f"Missing file: {adj_p}"
        data[f"{ticker}_raw"] = pd.read_csv(raw_p)
        data[f"{ticker}_adj"] = pd.read_csv(adj_p)
    return data


def test_file_manifest_exists(manifest):
    """Verify that all manifest deliverables exist on disk with positive byte size."""
    assert manifest.get("source_name") == "Yahoo via yfinance"
    for filename in manifest["files"]:
        p = DATA_DIR / filename
        assert p.exists(), f"File in manifest missing from disk: {p}"
        assert p.stat().st_size > 0, f"File in manifest is empty: {p}"


def test_manifest_sha256_checksums(manifest):
    """Cryptographic verification: ensure SHA256 of each CSV matches MANIFEST.json."""
    for filename, meta in manifest["files"].items():
        file_path = DATA_DIR / filename
        sha = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(65536):
                sha.update(chunk)
        actual_hash = sha.hexdigest()
        expected_hash = meta["sha256"]
        assert actual_hash == expected_hash, (
            f"SHA256 mismatch for {filename}!\nExpected: {expected_hash}\nActual:   {actual_hash}"
        )


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_row_count_and_columns(ticker, manifest, datasets):
    """Verify row counts match across raw/adj and match MANIFEST.json."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    df_adj = datasets[f"{t_lower}_adj"]

    raw_meta = manifest["files"][f"{t_lower}_daily_raw.csv"]
    adj_meta = manifest["files"][f"{t_lower}_daily_adj.csv"]

    assert len(df_raw) == raw_meta["row_count"], f"{ticker} raw row count mismatch with manifest"
    assert len(df_adj) == adj_meta["row_count"], f"{ticker} adj row count mismatch with manifest"
    assert len(df_raw) == len(df_adj), f"{ticker} raw and adj row counts do not match"

    expected_raw_cols = ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "stock_splits"]
    expected_adj_cols = ["date", "open", "high", "low", "close", "volume"]

    assert list(df_raw.columns) == expected_raw_cols
    assert list(df_adj.columns) == expected_adj_cols


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_dividends_and_splits_columns(ticker, datasets, manifest):
    """Verify dividends and stock splits columns exist and have non-negative values."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]

    assert (df_raw["dividends"] >= 0).all(), f"Found negative dividend in {ticker}"
    assert (df_raw["stock_splits"] >= 0).all(), f"Found negative stock split in {ticker}"

    div_sum = float(df_raw["dividends"].sum())
    split_sum = float(df_raw["stock_splits"].sum())

    raw_meta = manifest["files"][f"{t_lower}_daily_raw.csv"]
    assert pytest.approx(div_sum, abs=1e-4) == raw_meta["dividends_sum"]
    assert pytest.approx(split_sum, abs=1e-4) == raw_meta["stock_splits_sum"]

    assert div_sum > 0.0, f"Expected positive cumulative dividends for {ticker}"


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_date_ordering_and_no_duplicates(ticker, datasets):
    """Verify monotonic date sorting and 0 duplicate dates."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    df_adj = datasets[f"{t_lower}_adj"]

    assert df_raw["date"].duplicated().sum() == 0, f"{ticker} raw contains duplicate dates"
    assert df_adj["date"].duplicated().sum() == 0, f"{ticker} adj contains duplicate dates"

    dates_raw = pd.to_datetime(df_raw["date"])
    assert dates_raw.is_monotonic_increasing, f"{ticker} dates are not strictly ascending"


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_price_positivity_and_volume(ticker, datasets):
    """Verify that all OHLC prices are strictly > 0 and volume >= 0."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    df_adj = datasets[f"{t_lower}_adj"]

    raw_price_cols = ["open", "high", "low", "close", "adj_close"]
    for col in raw_price_cols:
        assert (df_raw[col] > 0).all(), f"Found non-positive value in {ticker} raw {col}"

    adj_price_cols = ["open", "high", "low", "close"]
    for col in adj_price_cols:
        assert (df_adj[col] > 0).all(), f"Found non-positive value in {ticker} adj {col}"

    assert (df_raw["volume"] >= 0).all(), f"Found negative volume in {ticker} raw"
    assert (df_adj["volume"] >= 0).all(), f"Found negative volume in {ticker} adj"


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_no_missing_nyse_scheduled_trading_days(ticker, datasets):
    """Verify 0 missing scheduled NYSE trading sessions against official calendar."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    first_date = df_raw["date"].iloc[0]
    last_date = df_raw["date"].iloc[-1]

    nyse = mcal.get_calendar("NYSE")
    sched = nyse.schedule(start_date=first_date, end_date=last_date)
    nyse_days = set(sched.index.strftime("%Y-%m-%d").tolist())
    dataset_days = set(df_raw["date"].tolist())

    missing_nyse = nyse_days - dataset_days
    assert len(missing_nyse) == 0, f"Found missing scheduled NYSE days for {ticker}: {missing_nyse}"


def test_daily_moves_over_10pct_on_adjusted_close(datasets):
    """Verify daily moves > 10% calculated directly on saved adjusted close series."""
    # SPY check on adjusted close
    spy_adj = datasets["spy_adj"]
    spy_ret = spy_adj["close"].pct_change()
    spy_moves = spy_adj[spy_ret.abs() > 0.10]
    assert len(spy_moves) == 4, f"Expected 4 extreme moves for SPY on adj close, found {len(spy_moves)}"

    expected_spy_dates = ["2008-10-13", "2008-10-28", "2020-03-16", "2025-04-09"]
    assert spy_moves["date"].tolist() == expected_spy_dates

    # SHY check on adjusted close
    shy_adj = datasets["shy_adj"]
    shy_ret = shy_adj["close"].pct_change()
    shy_moves = shy_adj[shy_ret.abs() > 0.10]
    assert len(shy_moves) == 0, f"Expected 0 extreme moves for SHY on adj close, found {len(shy_moves)}"


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_independent_adjustment_reconstruction(ticker, datasets):
    """Direct data test: independently rebuild adjusted close from raw close, dividends,

    and stock splits, then verify difference versus downloaded adjusted close <= $0.001.
    """
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    df_adj = datasets[f"{t_lower}_adj"]

    closes = df_raw["close"].values
    divs = df_raw["dividends"].values
    splits = df_raw["stock_splits"].values

    n = len(df_raw)
    single_day_factors = np.ones(n)
    for i in range(1, n):
        f = 1.0
        if splits[i] > 0:
            f /= splits[i]
        if divs[i] > 0 and closes[i - 1] > 0:
            f *= (1.0 - divs[i] / closes[i - 1])
        single_day_factors[i] = f

    cum_factors = np.ones(n)
    running = 1.0
    for i in range(n - 1, 0, -1):
        running *= single_day_factors[i]
        cum_factors[i - 1] = running

    reconstructed_adj = closes * cum_factors
    downloaded_adj_from_raw = df_raw["adj_close"].values
    downloaded_adj_from_adj = df_adj["close"].values

    # Check against raw CSV adj_close
    diff1 = np.abs(reconstructed_adj - downloaded_adj_from_raw)
    max_diff1 = float(np.max(diff1))
    assert max_diff1 <= 0.001, f"{ticker} reconstructed adj vs raw.adj_close max diff {max_diff1} > $0.001"

    # Check against adj CSV close
    diff2 = np.abs(reconstructed_adj - downloaded_adj_from_adj)
    max_diff2 = float(np.max(diff2))
    assert max_diff2 <= 0.001, f"{ticker} reconstructed adj vs adj.close max diff {max_diff2} > $0.001"


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_adjusted_vs_raw_mechanics(ticker, datasets):
    """Verify that adjusted close accurately reflects dividend reinvestment."""
    t_lower = ticker.lower()
    df_raw = datasets[f"{t_lower}_raw"]
    df_adj = datasets[f"{t_lower}_adj"]

    raw_c = df_raw["close"]
    adj_c = df_adj["close"]

    # Adjusted differs from raw
    assert (raw_c != adj_c).any()

    # At latest date, raw close equals adjusted close (no future dividends)
    assert abs(raw_c.iloc[-1] - adj_c.iloc[-1]) < 1e-4

    # At inception date, adjusted close is lower than raw close due to cumulative dividends
    assert adj_c.iloc[0] < raw_c.iloc[0]
