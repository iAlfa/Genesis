"""Unit tests for v2/episodes.py (Section E and Amendments 3-4).

Every expected constant is hand-derived in comments without calling code under test.
"""

from __future__ import annotations

import pandas as pd
import pytest

from v2.episodes import compute_episode_drawdowns, find_spy_episodes


def _make_synthetic_adj_df(
    dates: list[str],
    opens: list[float],
    closes: list[float],
) -> pd.DataFrame:
    """Create a valid adjusted OHLCV DataFrame from synthetic open and close lists."""
    highs = [max(o, c) * 1.005 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.995 for o, c in zip(opens, closes)]
    volumes = [1000000 for _ in dates]
    return pd.DataFrame(
        {
            "date": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


def test_e2_true_presample_peak_marked_truncated_and_presample_completed_dropped():
    """Verify DEC-2/DEC-6 and Amendment 4:
    1. A pre-sample episode that completed before start_date (2002-07-01 peak 100 ->
       2002-07-02 trough 50 -> 2002-07-03 recovery 100, depth 0.50) is DROPPED.
    2. The episode in progress at start_date='2002-08-01' begins at the true pre-sample
       peak (2002-07-10 close 200.0), reaches trough 150.0 on 2002-08-01, recovers at
       205.0 (>= 200.0) on 2002-08-05, has depth = (200.0 - 150.0) / 200.0 = 0.25,
       status = 'RECOVERED', and truncated = True.
    """
    dates = [
        "2002-07-01",
        "2002-07-02",
        "2002-07-03",
        "2002-07-10",
        "2002-07-31",
        "2002-08-01",
        "2002-08-02",
        "2002-08-05",
    ]
    closes = [100.0, 50.0, 100.0, 200.0, 180.0, 150.0, 170.0, 205.0]
    spy_df = _make_synthetic_adj_df(dates, closes, closes)

    episodes = find_spy_episodes(spy_df, start_date="2002-08-01", top_k=3)

    # Only 1 episode remains after dropping the completed pre-sample episode
    assert len(episodes) == 1
    ep = episodes[0]
    assert ep["start_date"] == "2002-07-10"
    assert ep["trough_date"] == "2002-08-01"
    assert ep["end_date"] == "2002-08-05"
    assert pytest.approx(ep["peak_close"], rel=1e-12) == 200.0
    assert pytest.approx(ep["trough_close"], rel=1e-12) == 150.0
    assert pytest.approx(ep["end_close"], rel=1e-12) == 205.0
    # Hand-derived depth = (200.0 - 150.0) / 200.0 = 50.0 / 200.0 = 0.25
    assert pytest.approx(ep["depth"], rel=1e-12) == 0.25
    assert ep["status"] == "RECOVERED"
    assert ep["truncated"] is True


def test_unrecovered_final_episode_labelled_open():
    """Verify an episode with no recovery by the end of data is labelled status='OPEN'.

    Hand derivation:
    - Peak at 2002-08-01: close = 100.0.
    - Trough at 2002-08-02: close = 85.0 -> depth = (100.0 - 85.0) / 100.0 = 0.15.
    - Final date 2002-08-05: close = 90.0 (< 100.0, unrecovered) -> status = 'OPEN',
      truncated = False.
    """
    dates = ["2002-07-31", "2002-08-01", "2002-08-02", "2002-08-05"]
    closes = [100.0, 100.0, 85.0, 90.0]
    spy_df = _make_synthetic_adj_df(dates, closes, closes)

    episodes = find_spy_episodes(spy_df, start_date="2002-08-01", top_k=3)

    assert len(episodes) == 1
    ep = episodes[0]
    assert ep["start_date"] == "2002-08-01"
    assert ep["trough_date"] == "2002-08-02"
    assert ep["end_date"] == "2002-08-05"
    assert pytest.approx(ep["depth"], rel=1e-12) == 0.15
    assert ep["status"] == "OPEN"
    assert ep["truncated"] is False


def test_tie_broken_by_earlier_start_and_top_three_ranking():
    """Verify top-3 ranking by depth descending and tie-breaking by earlier start date.

    Hand derivation of 4 sample episodes (start_date='2002-08-01'):
    - Episode A: 2002-08-01 (100.0) -> 2002-08-02 (80.0) -> 2002-08-05 (100.0),
      depth = (100.0 - 80.0) / 100.0 = 0.20.
    - Episode B: 2002-08-05 (100.0) -> 2002-08-06 (70.0) -> 2002-08-07 (100.0),
      depth = (100.0 - 70.0) / 100.0 = 0.30.
    - Episode C: 2002-08-07 (100.0) -> 2002-08-08 (80.0) -> 2002-08-09 (100.0),
      depth = (100.0 - 80.0) / 100.0 = 0.20 (ties Episode A; A wins tie via 2002-08-01 < 2002-08-07).
    - Episode D: 2002-08-09 (100.0) -> 2002-08-12 (90.0) -> 2002-08-13 (100.0),
      depth = (100.0 - 90.0) / 100.0 = 0.10 (4th deepest, excluded from top 3).
    """
    dates = [
        "2002-07-31",
        "2002-08-01",
        "2002-08-02",
        "2002-08-05",
        "2002-08-06",
        "2002-08-07",
        "2002-08-08",
        "2002-08-09",
        "2002-08-12",
        "2002-08-13",
    ]
    closes = [100.0, 100.0, 80.0, 100.0, 70.0, 100.0, 80.0, 100.0, 90.0, 100.0]
    spy_df = _make_synthetic_adj_df(dates, closes, closes)

    top3 = find_spy_episodes(spy_df, start_date="2002-08-01", top_k=3)

    assert len(top3) == 3
    assert [ep["start_date"] for ep in top3] == ["2002-08-05", "2002-08-01", "2002-08-07"]
    assert pytest.approx(top3[0]["depth"], rel=1e-12) == 0.30
    assert pytest.approx(top3[1]["depth"], rel=1e-12) == 0.20
    assert pytest.approx(top3[2]["depth"], rel=1e-12) == 0.20


def test_strategy_window_local_never_exceeds_global_dd():
    """Verify window-local DD and global DD on truncated and mid-sample episodes,
    confirming window_local_dd <= global_dd.

    Hand derivation (initial_peak = 1.0, ledger starts 2002-08-01):
    - Episode 1 (truncated: SPY start 2002-07-25, end 2002-08-02; strategy window
      [2002-08-01, 2002-08-02]):
      - 2002-08-01: close_equity = 0.95 -> global_peak = 1.0, global_dd = 0.05;
        local_peak = 0.95, local_dd = 0.0.
      - 2002-08-02: close_equity = 0.855 -> global_peak = 1.0,
        global_dd = (1.0 - 0.855) / 1.0 = 0.145;
        local_peak = 0.95, local_dd = (0.95 - 0.855) / 0.95 = 0.095 / 0.95 = 0.10.
      - Episode 1 window_local_dd = 0.10 <= global_dd = 0.145.
    - Episode 2 (SPY start 2002-08-05, end 2002-08-07; strategy window
      [2002-08-05, 2002-08-07]):
      - 2002-08-05: close_equity = 0.90 -> global_peak = 1.0, global_dd = 0.10;
        local_peak = 0.90, local_dd = 0.0.
      - 2002-08-06: close_equity = 0.81 -> global_peak = 1.0,
        global_dd = (1.0 - 0.81) / 1.0 = 0.19;
        local_peak = 0.90, local_dd = (0.90 - 0.81) / 0.90 = 0.09 / 0.90 = 0.10.
      - 2002-08-07: close_equity = 0.85 -> global_dd = 0.15, local_dd = 0.05555555555555555.
      - Episode 2 window_local_dd = 0.10 <= global_dd = 0.19.
    """
    ledger = pd.DataFrame(
        {"close_equity": [0.95, 0.855, 0.90, 0.81, 0.85]},
        index=pd.Index(
            ["2002-08-01", "2002-08-02", "2002-08-05", "2002-08-06", "2002-08-07"],
            name="date",
        ),
    )
    episodes = [
        {
            "start_date": "2002-07-25",
            "trough_date": "2002-08-01",
            "end_date": "2002-08-02",
            "peak_close": 120.0,
            "trough_close": 90.0,
            "end_close": 120.0,
            "depth": 0.25,
            "status": "RECOVERED",
            "truncated": True,
        },
        {
            "start_date": "2002-08-05",
            "trough_date": "2002-08-06",
            "end_date": "2002-08-07",
            "peak_close": 120.0,
            "trough_close": 96.0,
            "end_close": 120.0,
            "depth": 0.20,
            "status": "RECOVERED",
            "truncated": False,
        },
    ]

    res = compute_episode_drawdowns(ledger, episodes)

    assert len(res) == 2
    assert res[0]["strategy_window_start"] == "2002-08-01"
    assert res[0]["strategy_window_end"] == "2002-08-02"
    assert pytest.approx(res[0]["window_local_dd"], rel=1e-12) == 0.10
    assert pytest.approx(res[0]["global_dd"], rel=1e-12) == 0.145
    assert res[0]["window_local_dd"] <= res[0]["global_dd"]

    assert res[1]["strategy_window_start"] == "2002-08-05"
    assert res[1]["strategy_window_end"] == "2002-08-07"
    assert pytest.approx(res[1]["window_local_dd"], rel=1e-12) == 0.10
    assert pytest.approx(res[1]["global_dd"], rel=1e-12) == 0.19
    assert res[1]["window_local_dd"] <= res[1]["global_dd"]


def test_find_spy_episodes_rejects_unsorted_dates():
    """Verify find_spy_episodes raises ValueError when spy_df dates are not strictly increasing."""
    dates_unsorted = ["2002-08-05", "2002-08-01", "2002-08-02"]
    spy_df = _make_synthetic_adj_df(dates_unsorted, [100.0, 100.0, 90.0], [90.0, 100.0, 95.0])

    with pytest.raises(ValueError, match="strictly increasing"):
        find_spy_episodes(spy_df, start_date="2002-08-01")


def test_compute_episode_drawdowns_rejects_unsorted_ledger():
    """Verify compute_episode_drawdowns raises ValueError when ledger dates are not strictly increasing."""
    ledger_unsorted = pd.DataFrame(
        {"close_equity": [0.95, 0.90, 0.85]},
        index=pd.Index(["2002-08-05", "2002-08-01", "2002-08-02"], name="date"),
    )
    episodes = [
        {
            "start_date": "2002-08-01",
            "trough_date": "2002-08-02",
            "end_date": "2002-08-05",
            "peak_close": 100.0,
            "trough_close": 85.0,
            "end_close": 100.0,
            "depth": 0.15,
            "status": "RECOVERED",
            "truncated": False,
        }
    ]

    with pytest.raises(ValueError, match="strictly increasing"):
        compute_episode_drawdowns(ledger_unsorted, episodes)

