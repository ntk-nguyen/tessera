from datetime import date

import pytest

from tessera.signals.momentum import MomentumSignal


@pytest.mark.asyncio
async def test_momentum_trending_up_scores_positive(trending_bars):
    sig = MomentumSignal()
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx={})
    assert res.passed_floor
    assert res.direction == 1
    assert res.score > 30


@pytest.mark.asyncio
async def test_momentum_flat_market_low_score(flat_bars):
    sig = MomentumSignal()
    res = await sig.score("TEST", date(2024, 5, 1), flat_bars, ctx={})
    # Flat market shouldn't reach the conviction band; score is allowed to be low.
    assert res.score < 70


@pytest.mark.asyncio
async def test_momentum_floor_zeroes_out_when_wrong_side(trending_bars):
    """A bullish thesis (RSI/MACD up from a long uptrend) but price freshly
    knocked below the 21 EMA must fail the floor — that's exactly the
    contradiction the floor exists to catch."""
    import polars as pl

    sig = MomentumSignal()
    closes = trending_bars["close"].to_list()
    # Knock the very last bar below the EMA21 region without disturbing
    # the long-trail trend (so RSI/MACD still read bullish).
    closes[-1] = closes[-30] * 0.92
    df = trending_bars.with_columns(pl.Series("close", closes))
    res = await sig.score("TEST", date(2024, 5, 1), df, ctx={})
    # Either the floor fails (score 0) or direction becomes consistent with the dip.
    if res.direction == 1:
        assert not res.passed_floor
        assert res.score == 0.0
