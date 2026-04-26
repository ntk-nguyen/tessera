"""IV Edge signal.

Are we paying a fair price for the option relative to expected realized vol?

Hard gates (handled in scoring/gates.py):
  - skip if iv_rank < 15 (no juice)
  - skip if iv_rank > 85 (vol crush risk)

Sweet spot: iv_rank in [25, 65] AND iv/rv ratio < 1.3.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import polars as pl

from tessera.config import strategy
from tessera.signals.base import Signal, SignalResult


class IVEdgeSignal(Signal):
    name = "iv_edge"

    async def score(
        self, ticker: str, as_of: date, bars: pl.DataFrame, ctx: dict[str, Any]
    ) -> SignalResult:
        iv30 = ctx.get("iv30")
        iv_rank = ctx.get("iv_rank")

        if iv30 is None or iv_rank is None:
            return SignalResult(
                self.name, 30.0, notes="no IV data — penalized neutral"
            ).clamped()

        # Realized vol (20-day, annualized)
        if bars.height < 21:
            rv = float(iv30)  # neutral assumption
        else:
            close = bars["close"].to_numpy()[-21:]
            log_ret = np.diff(np.log(close))
            rv = float(np.std(log_ret) * np.sqrt(252))

        iv_rv_ratio = float(iv30) / rv if rv > 0 else 999.0

        gates = strategy().iv

        # Rank score: bell shape peaking in sweet spot
        rank_score = _bell(
            iv_rank, gates.iv_rank_sweet_low, gates.iv_rank_sweet_high,
            lo_floor=gates.iv_rank_min, hi_floor=gates.iv_rank_max,
        )

        # IV/RV score: lower ratio is better; max score at <= 1.0, ramp to 0 at gates.iv_rv_max + 0.4
        if iv_rv_ratio <= 1.0:
            ratio_score = 100.0
        elif iv_rv_ratio >= gates.iv_rv_max + 0.4:
            ratio_score = 0.0
        else:
            span = (gates.iv_rv_max + 0.4) - 1.0
            ratio_score = 100.0 * (1.0 - (iv_rv_ratio - 1.0) / span)

        # Term-structure: contango bonus if known
        term_bonus = 0.0
        front_iv = ctx.get("front_iv")
        back_iv = ctx.get("back_iv")
        if front_iv and back_iv:
            if back_iv > front_iv:  # contango
                term_bonus = 10.0
            elif front_iv > back_iv * 1.05:  # backwardation = avoid for directional buys
                term_bonus = -10.0

        score = 0.55 * rank_score + 0.45 * ratio_score + term_bonus
        return SignalResult(
            name=self.name,
            score=score,
            direction=0,
            components={
                "iv30": float(iv30),
                "iv_rank": float(iv_rank),
                "rv": rv,
                "iv_rv_ratio": iv_rv_ratio,
                "rank_score": rank_score,
                "ratio_score": ratio_score,
                "term_bonus": term_bonus,
            },
        ).clamped()


def _bell(x: float, lo: float, hi: float, lo_floor: float, hi_floor: float) -> float:
    if lo <= x <= hi:
        return 100.0
    if x < lo:
        if x <= lo_floor:
            return 0.0
        return 100.0 * (x - lo_floor) / (lo - lo_floor)
    if x >= hi_floor:
        return 0.0
    return 100.0 * (hi_floor - x) / (hi_floor - hi)
