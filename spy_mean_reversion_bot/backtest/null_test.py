"""Null-hypothesis Monte Carlo test across 30 synthetic random-walk seeds with frozen parameters."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List

import numpy as np

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backtest.walk_forward import WalkForwardBacktester, generate_synthetic_spy_data
from core.indicators import compute_all_indicators


def run_null_test(
    n_seeds: int = 30,
    n_bars: int = 3500,
    initial_capital: float = 100_000.0,
    stop_mode: str = "bar_close_market",
) -> Dict[str, Dict[str, float]]:
    """Run backtester across `n_seeds` synthetic datasets with frozen strategy parameters."""
    total_returns: List[float] = []
    profit_factors: List[float] = []
    trade_counts: List[float] = []

    backtester = WalkForwardBacktester(initial_capital=initial_capital, stop_mode=stop_mode)

    for seed in range(1, n_seeds + 1):
        raw_df = generate_synthetic_spy_data(n_bars=n_bars, seed=seed)
        df = compute_all_indicators(raw_df)
        trades, equity_curve = backtester.run_simulation(df)
        metrics = backtester.calculate_metrics(trades, equity_curve)

        total_returns.append(metrics.total_return_pct)
        profit_factors.append(metrics.profit_factor)
        trade_counts.append(float(metrics.total_trades))

    def _summarize(values: List[float]) -> Dict[str, float]:
        arr = np.array(values, dtype=float)
        return {
            "mean": float(np.mean(arr)),
            "median": float(np.median(arr)),
            "p5": float(np.percentile(arr, 5)),
            "p95": float(np.percentile(arr, 95)),
        }

    summary = {
        "total_return_pct": _summarize(total_returns),
        "profit_factor": _summarize(profit_factors),
        "trade_count": _summarize(trade_counts),
    }
    return summary


def print_null_test_report(summary: Dict[str, Dict[str, float]], n_seeds: int, stop_mode: str) -> None:
    """Print formatted distribution table for the 30-seed null test."""
    print("\n" + "=" * 86)
    print(f"       SPY MEAN-REVERSION BOT — {n_seeds}-SEED NULL TEST DISTRIBUTION ({stop_mode})       ")
    print("=" * 86)
    print(f"{'Metric':<25} | {'Mean':<12} | {'Median':<12} | {'5th Pct':<12} | {'95th Pct':<12}")
    print("-" * 86)

    ret = summary["total_return_pct"]
    pf = summary["profit_factor"]
    tc = summary["trade_count"]

    print(
        f"{'Total Return (%)':<25} | {ret['mean']:<11.2f}% | {ret['median']:<11.2f}% | "
        f"{ret['p5']:<11.2f}% | {ret['p95']:<11.2f}%"
    )
    print(
        f"{'Profit Factor':<25} | {pf['mean']:<12.2f} | {pf['median']:<12.2f} | "
        f"{pf['p5']:<12.2f} | {pf['p95']:<12.2f}"
    )
    print(
        f"{'Trade Count':<25} | {tc['mean']:<12.1f} | {tc['median']:<12.1f} | "
        f"{tc['p5']:<12.1f} | {tc['p95']:<12.1f}"
    )
    print("=" * 86 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="30-Seed Null Test for SPY Mean Reversion Backtester")
    parser.add_argument("--seeds", type=int, default=30, help="Number of random seeds to evaluate")
    parser.add_argument("--bars", type=int, default=3500, help="Number of hourly bars per seed")
    parser.add_argument(
        "--stop-mode",
        type=str,
        default="bar_close_market",
        choices=["bar_close_market", "resting_stop"],
        help="Stop loss execution mode",
    )
    args = parser.parse_args()

    summary = run_null_test(n_seeds=args.seeds, n_bars=args.bars, stop_mode=args.stop_mode)
    print_null_test_report(summary, n_seeds=args.seeds, stop_mode=args.stop_mode)


if __name__ == "__main__":
    main()
