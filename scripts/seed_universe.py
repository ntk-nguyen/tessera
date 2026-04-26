"""Seed the Tessera universe for a given date.

Pulls PIT S&P 500 membership, computes ADV, applies liquidity gates, persists
to DuckDB.

Usage: python scripts/seed_universe.py [--date 2026-04-25]
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date

from tessera.data.universe import build_universe


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    print(f"Building universe as_of={args.date}…")
    members = await build_universe(args.date)
    passing = sum(1 for m in members if m.passes_liquidity)
    print(f"  total: {len(members)}    passing liquidity: {passing}")
    print("  top 10 by ADV:")
    for m in sorted(members, key=lambda x: x.adv, reverse=True)[:10]:
        flag = "✓" if m.passes_liquidity else "✗"
        print(f"    {flag} {m.ticker:<6} {m.sector:<25} adv={m.adv:>14,.0f}")


if __name__ == "__main__":
    asyncio.run(main())
