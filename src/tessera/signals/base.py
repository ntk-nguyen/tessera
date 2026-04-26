"""Signal ABC + shared types.

Every signal returns a SignalResult with a 0-100 score and an optional
direction hint (+1 bullish, -1 bearish, 0 neutral). The composite scorer
merges them with the configured weights.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import polars as pl


@dataclass(slots=True)
class SignalResult:
    name: str
    score: float  # 0-100
    direction: int = 0  # -1, 0, +1
    components: dict[str, float] = field(default_factory=dict)
    notes: str = ""
    passed_floor: bool = True  # hard floor (e.g. price wrong side of 21EMA)

    def clamped(self) -> "SignalResult":
        self.score = max(0.0, min(100.0, self.score))
        return self


class Signal(ABC):
    name: str = ""

    @abstractmethod
    async def score(
        self,
        ticker: str,
        as_of: date,
        bars: pl.DataFrame,
        ctx: dict[str, Any],
    ) -> SignalResult:
        """Return a SignalResult.

        Args:
            ticker: underlying symbol
            as_of: decision date — must use only bars with ts <= as_of
            bars: daily bars OHLCV; columns ts/open/high/low/close/volume
            ctx: shared context dict (chain, iv_history, flow, calendar, etc.)
        """
        ...
