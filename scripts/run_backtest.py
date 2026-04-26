"""Run a walk-forward backtest.

Usage:
  python scripts/run_backtest.py --start 2022-01-01 --end 2024-12-31 --tickers AAPL,MSFT,NVDA

The script wires the FeatureProvider to the Massive equity adapter + synthetic
options chain — replace with real adapters when configured.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date

from rich import print
from rich.console import Console
from rich.table import Table

from tessera.backtest.engine import BacktestConfig, run_backtest
from tessera.features import FeatureProvider
from tessera.signals import (
    CatalystSignal,
    FlowSignal,
    IVEdgeSignal,
    MomentumSignal,
    SqueezeSignal,
)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--tickers", default="AAPL,MSFT,NVDA,AMD,GOOGL,META,TSLA,AMZN,AVGO,CRM",
    )
    parser.add_argument("--capital", type=float, default=100_000.0)
    args = parser.parse_args()

    tickers = [t.strip().upper() for t in args.tickers.split(",")]
    features = FeatureProvider()

    cfg = BacktestConfig(start=args.start, end=args.end, initial_capital=args.capital)

    signals = [
        MomentumSignal(),
        SqueezeSignal(),
        FlowSignal(),
        IVEdgeSignal(),
        CatalystSignal(),
    ]

    print(f"[cyan]Running backtest {args.start} → {args.end} on {len(tickers)} names…")

    result = await run_backtest(
        cfg=cfg,
        universe=lambda d: tickers,  # static for the script; PIT for production
        features=features,
        signals=signals,
    )

    m = result.metrics
    console = Console()
    t = Table(title="Distribution")
    t.add_column("metric"); t.add_column("value", justify="right")
    rows = [
        ("trades", m.n_trades),
        ("win rate", f"{m.win_rate * 100:.1f}%"),
        ("win-rate 95% CI", f"[{m.win_rate_ci_low * 100:.1f}, {m.win_rate_ci_high * 100:.1f}]"),
        ("avg winner", f"{m.avg_winner * 100:+.1f}%"),
        ("avg loser", f"{m.avg_loser * 100:+.1f}%"),
        ("median trade", f"{m.median_trade * 100:+.1f}%"),
        ("expectancy", f"{m.expectancy * 100:+.1f}%"),
        ("p05", f"{m.p05 * 100:+.1f}%"),
        ("p95", f"{m.p95 * 100:+.1f}%"),
        ("max drawdown", f"{m.max_drawdown_pct * 100:.1f}%"),
        ("max consec losses", m.max_consecutive_losses),
        ("sharpe", f"{m.sharpe:.2f}"),
        ("sortino", f"{m.sortino:.2f}"),
        ("catastrophic losers (≤ -90%)", f"{m.pct_catastrophic_losers * 100:.1f}%"),
        ("final equity", f"${result.final_equity:,.2f}"),
    ]
    for k, v in rows:
        t.add_row(str(k), str(v))
    console.print(t)

    if result.by_year:
        ty = Table(title="By year")
        ty.add_column("year"); ty.add_column("n", justify="right"); ty.add_column("win%", justify="right"); ty.add_column("expectancy", justify="right")
        for y, my in sorted(result.by_year.items()):
            ty.add_row(str(y), str(my.n_trades), f"{my.win_rate * 100:.1f}%", f"{my.expectancy * 100:+.1f}%")
        console.print(ty)

    # Failure conditions from CLAUDE.md
    print("\n[bold]Validation checks (CLAUDE.md):")
    checks = [
        ("OOS win rate ≥ 70%", m.win_rate >= 0.70),
        ("OOS expectancy ≥ +10%", m.expectancy >= 0.10),
        ("Catastrophic losers ≤ 8%", m.pct_catastrophic_losers <= 0.08),
    ]
    for label, ok in checks:
        print(f"  {'✓' if ok else '✗'} {label}")


if __name__ == "__main__":
    asyncio.run(main())
