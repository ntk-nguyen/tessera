"""Catalyst calendar signal.

Inputs (via ctx):
  - 'next_earnings': date or None
  - 'last_earnings_surprise': float in [-1, 1] or None
  - 'peer_earnings': list[(ticker, date, surprise)] for read-through (e.g. INTC -> AMD)
  - 'macro_events': list[(date, label)] within window
  - 'company_events': list[(date, label, magnitude_hint)]

Critical rule (from CLAUDE.md): if catalyst within 30 days, expiry must be
*after* catalyst date. The DTE selector enforces that — the catalyst signal
just surfaces proximity + expected magnitude.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl

from tessera.signals.base import Signal, SignalResult


class CatalystSignal(Signal):
    name = "catalyst"

    def __init__(
        self,
        max_lookout_days: int = 45,
        peer_lookback_days: int = 5,
    ):
        self.max_lookout_days = max_lookout_days
        self.peer_lookback_days = peer_lookback_days

    async def score(
        self, ticker: str, as_of: date, bars: pl.DataFrame, ctx: dict[str, Any]
    ) -> SignalResult:
        components: dict[str, float] = {}
        direction = 0
        score = 30.0  # baseline if nothing on the calendar

        next_earn: date | None = ctx.get("next_earnings")
        last_surprise: float | None = ctx.get("last_earnings_surprise")
        peers = ctx.get("peer_earnings") or []
        macro = ctx.get("macro_events") or []
        co_events = ctx.get("company_events") or []

        if next_earn is not None:
            days = (next_earn - as_of).days
            components["earnings_days"] = float(days)
            if 0 <= days <= self.max_lookout_days:
                # Closer earnings = bigger expected magnitude, but we want expiry past it.
                proximity_score = 100.0 * (1 - days / self.max_lookout_days)
                surprise_lift = 20.0 * (last_surprise or 0.0)
                score = max(score, proximity_score + surprise_lift)
                if last_surprise is not None and abs(last_surprise) > 0.05:
                    direction = 1 if last_surprise > 0 else -1

        # Peer read-through: AMD reads off INTC, etc.
        peer_score = 0.0
        for peer_ticker, peer_date, peer_surprise in peers:
            days_since = (as_of - peer_date).days
            if 0 <= days_since <= self.peer_lookback_days and abs(peer_surprise) > 0.03:
                lift = 70.0 * (1 - days_since / self.peer_lookback_days) * min(abs(peer_surprise) * 5, 1.0)
                peer_score = max(peer_score, lift)
                # Peer good news = inferred bullish read-through (often, but not always — left to direction-match later)
                if direction == 0:
                    direction = 1 if peer_surprise > 0 else -1
        if peer_score > 0:
            components["peer_score"] = peer_score
            score = max(score, peer_score)

        # Macro proximity: small bump
        for mdate, _label in macro:
            md = (mdate - as_of).days
            if 0 <= md <= 14:
                score = max(score, 60.0)
                components["macro_days"] = float(md)
                break

        for cdate, _label, mag in co_events:
            cd = (cdate - as_of).days
            if 0 <= cd <= 30:
                co_score = float(mag) * 100 * (1 - cd / 30)
                score = max(score, co_score)
                components["company_event_days"] = float(cd)

        return SignalResult(
            name=self.name,
            score=score,
            direction=direction,
            components=components,
        ).clamped()
