"""/api/universe endpoint."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from tessera.data.cache import Cache
from tessera.data.universe import build_universe

router = APIRouter(tags=["universe"])


@router.get("/universe")
async def universe(as_of: date | None = Query(default=None)) -> dict:
    target = as_of or date.today()
    cache = Cache()
    df = cache.read_universe(target, only_passing=False)
    if df.is_empty():
        return {"as_of": target.isoformat(), "members": []}
    return {"as_of": target.isoformat(), "members": df.to_dicts()}


@router.post("/universe/rebuild")
async def universe_rebuild(as_of: date | None = None) -> dict:
    target = as_of or date.today()
    members = await build_universe(target)
    return {
        "as_of": target.isoformat(),
        "count": len(members),
        "passing": sum(1 for m in members if m.passes_liquidity),
    }
