"""Adjusted OPEN must equal raw open x (adj close / raw close)."""
import csv
from pathlib import Path
import pytest

DATA = Path(__file__).resolve().parents[1] / "data"
REL_TOL = 1e-4  # relative tolerance, set before any result was seen


def _rows(name):
    with open(DATA / name, newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("ticker", ["SPY", "SHY"])
def test_adjusted_open_matches_raw_open_times_close_ratio(ticker):
    raw = _rows(f"{ticker.lower()}_daily_raw.csv")
    adj = _rows(f"{ticker.lower()}_daily_adj.csv")
    assert len(raw) == len(adj)
    worst = 0.0
    for r, a in zip(raw, adj):
        assert r["date"] == a["date"]
        expected = float(r["open"]) * float(r["adj_close"]) / float(r["close"])
        rel = abs(float(a["open"]) - expected) / expected
        worst = max(worst, rel)
    print(f"{ticker} worst relative diff {worst:.3e}")
    assert worst <= REL_TOL, f"{ticker}: {worst:.3e} > {REL_TOL}"
