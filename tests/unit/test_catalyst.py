from datetime import date, timedelta

import pytest

from tessera.signals.catalyst import CatalystSignal


@pytest.mark.asyncio
async def test_no_catalysts_returns_baseline(trending_bars):
    sig = CatalystSignal()
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx={})
    assert res.score == 30.0  # baseline


@pytest.mark.asyncio
async def test_close_earnings_lifts_score(trending_bars):
    sig = CatalystSignal()
    today = date(2024, 5, 1)
    ctx = {"next_earnings": today + timedelta(days=5), "last_earnings_surprise": 0.1}
    res = await sig.score("TEST", today, trending_bars, ctx)
    assert res.score > 70
    assert res.direction == 1


@pytest.mark.asyncio
async def test_peer_readthrough_amd_intc_pattern(trending_bars):
    """The literal AMD/INTC pattern from CLAUDE.md."""
    sig = CatalystSignal()
    today = date(2024, 5, 1)
    ctx = {"peer_earnings": [("INTC", today - timedelta(days=1), 0.20)]}
    res = await sig.score("AMD", today, trending_bars, ctx)
    assert res.score > 50
    assert res.direction == 1
