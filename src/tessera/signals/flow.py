"""Options flow / UOA signal.

Reads a FlowSummary from ctx['flow'] and scores:
- Net premium imbalance (calls - puts) over rolling 5 sessions
- Sweep + block counts
- Repeated UOA in same direction
- Direction-match boost: aligns with momentum direction (ctx['momentum_direction'])

If no FlowSummary is present (no UW key configured), returns a neutral 50.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl

from tessera.data.adapters.base import FlowSummary
from tessera.signals.base import Signal, SignalResult


class FlowSignal(Signal):
    name = "flow"

    async def score(
        self, ticker: str, as_of: date, bars: pl.DataFrame, ctx: dict[str, Any]
    ) -> SignalResult:
        summary: FlowSummary | None = ctx.get("flow")
        if summary is None or summary.total_premium == 0:
            return SignalResult(
                name=self.name,
                score=50.0,
                direction=0,
                notes="no flow data — neutral",
                components={},
            )

        # Imbalance: -1..+1
        imbalance = summary.net_premium / summary.total_premium
        direction = 1 if imbalance > 0.05 else -1 if imbalance < -0.05 else 0

        # Strength score: |imbalance| -> 0-100 with steepening curve at extremes
        imbalance_score = min(100.0, abs(imbalance) * 150.0)

        # Sweep/block weight
        events = summary.sweep_count + 0.5 * summary.block_count
        events_score = min(100.0, events * 8.0)

        # Repeated UOA: 0-5 sessions aligned, 100 if all 5
        repeat_score = min(100.0, summary.repeated_uoa_sessions * 20.0)

        raw = 0.45 * imbalance_score + 0.30 * events_score + 0.25 * repeat_score

        # Direction-match modifier vs momentum (if known)
        mom_dir = ctx.get("momentum_direction", 0)
        if direction != 0 and mom_dir != 0:
            if direction == mom_dir:
                raw = min(100.0, raw * 1.15)
            else:
                raw *= 0.6

        return SignalResult(
            name=self.name,
            score=raw,
            direction=direction,
            components={
                "imbalance": imbalance,
                "imbalance_score": imbalance_score,
                "events_score": events_score,
                "repeat_score": repeat_score,
                "net_premium": summary.net_premium,
                "sweep_count": float(summary.sweep_count),
                "block_count": float(summary.block_count),
            },
        ).clamped()
