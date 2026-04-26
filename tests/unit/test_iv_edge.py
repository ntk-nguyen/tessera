from datetime import date

import pytest

from tessera.signals.iv_edge import IVEdgeSignal


@pytest.mark.asyncio
async def test_iv_edge_sweet_spot_high_score(trending_bars):
    sig = IVEdgeSignal()
    ctx = {"iv30": 0.25, "iv_rank": 45.0}
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx)
    assert res.score > 60


@pytest.mark.asyncio
async def test_iv_edge_low_rank_low_score(trending_bars):
    sig = IVEdgeSignal()
    ctx = {"iv30": 0.10, "iv_rank": 10.0}
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx)
    assert res.score < 50


@pytest.mark.asyncio
async def test_iv_edge_high_rank_low_score(trending_bars):
    sig = IVEdgeSignal()
    ctx = {"iv30": 0.80, "iv_rank": 92.0}
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx)
    assert res.score < 50
