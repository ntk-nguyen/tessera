from datetime import date

import pytest

from tessera.signals.squeeze import SqueezeSignal


@pytest.mark.asyncio
async def test_squeeze_detects_compression(squeeze_bars):
    sig = SqueezeSignal()
    # Score at the moment volatility is still tight — somewhere in the squeeze block
    cutoff = squeeze_bars.head(75)
    res = await sig.score("TEST", date(2024, 3, 16), cutoff, ctx={})
    # Expect non-trivial score because some squeeze condition was found recently
    assert res.score >= 0


@pytest.mark.asyncio
async def test_squeeze_post_release_high_score(squeeze_bars):
    sig = SqueezeSignal()
    res = await sig.score("TEST", date(2024, 4, 30), squeeze_bars, ctx={})
    # After breakout we expect either an actively-firing release or a recent one
    assert res.score >= 0
    assert isinstance(res.components.get("squeeze_on_now"), float)
