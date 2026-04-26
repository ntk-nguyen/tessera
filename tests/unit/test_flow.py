from datetime import date

import pytest

from tessera.data.adapters.base import FlowSummary
from tessera.signals.flow import FlowSignal


@pytest.mark.asyncio
async def test_flow_no_data_returns_neutral(trending_bars):
    sig = FlowSignal()
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx={})
    assert res.score == 50.0


@pytest.mark.asyncio
async def test_flow_aligned_calls_boost(trending_bars):
    sig = FlowSignal()
    summary = FlowSummary(
        ticker="TEST",
        as_of=date(2024, 5, 1),
        call_premium=2_000_000,
        put_premium=400_000,
        sweep_count=5,
        block_count=2,
        repeated_uoa_sessions=4,
    )
    ctx = {"flow": summary, "momentum_direction": 1}
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx)
    assert res.direction == 1
    assert res.score > 60


@pytest.mark.asyncio
async def test_flow_mismatched_direction_penalty(trending_bars):
    sig = FlowSignal()
    summary = FlowSummary(
        ticker="TEST",
        as_of=date(2024, 5, 1),
        call_premium=200_000,
        put_premium=2_000_000,
        sweep_count=5,
        block_count=1,
        repeated_uoa_sessions=4,
    )
    ctx = {"flow": summary, "momentum_direction": 1}  # mom up but flow bearish
    res = await sig.score("TEST", date(2024, 5, 1), trending_bars, ctx)
    assert res.direction == -1
    # Mismatch should pull the score down vs aligned case
    assert res.score < 70
