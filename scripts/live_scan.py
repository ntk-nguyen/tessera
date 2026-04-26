"""Run a daily scan, print the ranked setups, and persist to the cache.

Usage: python scripts/live_scan.py [--date 2026-04-25] [--limit 20]
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date

from rich.console import Console
from rich.table import Table

from tessera.data.cache import Cache
from tessera.features import FeatureProvider
from tessera.scan import scan_universe
from tessera.signals import (
    CatalystSignal,
    FlowSignal,
    IVEdgeSignal,
    MomentumSignal,
    SqueezeSignal,
)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    cache = Cache()
    universe = cache.read_universe(args.date, only_passing=True)
    if universe.is_empty():
        print("Universe empty — run scripts/seed_universe.py first.")
        return

    tickers = universe["ticker"].to_list()
    features = FeatureProvider()
    signals = [
        MomentumSignal(),
        SqueezeSignal(),
        FlowSignal(),
        IVEdgeSignal(),
        CatalystSignal(),
    ]

    rows = await scan_universe(args.date, tickers, features, signals)
    actionable = [r for r in rows if r.tier in ("A", "B")]

    cache.write_scan(args.date, [
        {
            "ticker": r.ticker,
            "score": r.score,
            "tier": r.tier,
            "direction": "long" if r.direction == 1 else "short" if r.direction == -1 else "neutral",
            "expiry": r.expiry,
            "strike": r.strike,
            "type": r.option_type,
            "momentum": r.momentum,
            "squeeze": r.squeeze,
            "flow": r.flow,
            "iv_edge": r.iv_edge,
            "catalyst": r.catalyst,
            "thesis": "",
        }
        for r in actionable
    ])

    console = Console()
    t = Table(title=f"Tessera setups · {args.date}")
    for col in ["#", "ticker", "tier", "score", "dir", "strike", "type", "expiry",
                "mom", "sqz", "flw", "iv", "cat"]:
        t.add_column(col, justify="right" if col in ("score", "mom", "sqz", "flw", "iv", "cat") else "left")

    for i, r in enumerate(rows[: args.limit], 1):
        t.add_row(
            str(i),
            r.ticker,
            r.tier,
            f"{r.score:.1f}",
            "↑" if r.direction == 1 else "↓" if r.direction == -1 else "·",
            f"{r.strike:.2f}" if r.strike else "—",
            r.option_type or "—",
            r.expiry.isoformat() if r.expiry else "—",
            f"{r.momentum:.0f}",
            f"{r.squeeze:.0f}",
            f"{r.flow:.0f}",
            f"{r.iv_edge:.0f}",
            f"{r.catalyst:.0f}",
        )
    console.print(t)


if __name__ == "__main__":
    asyncio.run(main())
