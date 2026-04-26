"""/api/scan endpoint — daily setup ranking."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from tessera.data.cache import Cache
from tessera.features import FeatureProvider
from tessera.scan import scan_row_to_dict, scan_universe
from tessera.signals import (
    CatalystSignal,
    FlowSignal,
    IVEdgeSignal,
    MomentumSignal,
    SqueezeSignal,
)

router = APIRouter(tags=["scan"])


def default_signals():
    return [
        MomentumSignal(),
        SqueezeSignal(),
        FlowSignal(),
        IVEdgeSignal(),
        CatalystSignal(),
    ]


@router.get("/scan")
async def scan(
    as_of: date | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    use_cache: bool = Query(default=True),
) -> dict:
    target = as_of or date.today()
    cache = Cache()

    if use_cache:
        cached = cache.read_scan(target)
        if not cached.is_empty():
            return {
                "as_of": target.isoformat(),
                "source": "cache",
                "rows": cached.head(limit).to_dicts(),
            }

    universe_df = cache.read_universe(target, only_passing=True)
    if universe_df.is_empty():
        return {"as_of": target.isoformat(), "rows": [], "warning": "universe empty — run scripts/seed_universe.py"}

    tickers = universe_df["ticker"].to_list()
    features = FeatureProvider()
    rows = await scan_universe(target, tickers, features, default_signals())

    payload_rows = [scan_row_to_dict(r) for r in rows]
    return {
        "as_of": target.isoformat(),
        "source": "live",
        "rows": payload_rows[:limit],
    }


@router.get("/setup/{ticker}")
async def setup(ticker: str, as_of: date | None = Query(default=None)) -> dict:
    target = as_of or date.today()
    features = FeatureProvider()
    rows = await scan_universe(target, [ticker.upper()], features, default_signals())
    if not rows:
        return {"ticker": ticker, "as_of": target.isoformat(), "row": None}
    return {"ticker": ticker, "as_of": target.isoformat(), "row": scan_row_to_dict(rows[0])}
