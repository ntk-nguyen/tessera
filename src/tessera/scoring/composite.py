"""Composite score: weighted blend of the five signals → conviction tier."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

from tessera.config import strategy
from tessera.signals.base import SignalResult


class Conviction(str, Enum):
    A_TIER = "A"
    B_TIER = "B"
    WATCHLIST = "watchlist"
    REJECT = "reject"


@dataclass(slots=True)
class CompositeScore:
    score: float
    tier: Conviction
    direction: int  # consensus direction (-1, 0, +1)
    signals: dict[str, SignalResult] = field(default_factory=dict)

    @property
    def actionable(self) -> bool:
        return self.tier in (Conviction.A_TIER, Conviction.B_TIER)


def score_setup(signals: Mapping[str, SignalResult]) -> CompositeScore:
    cfg = strategy()
    w = cfg.weights.normalized()

    # Hard floor enforcement: if momentum failed its floor, the setup dies
    mom = signals.get("momentum")
    if mom is not None and not mom.passed_floor:
        return CompositeScore(
            score=0.0,
            tier=Conviction.REJECT,
            direction=mom.direction,
            signals=dict(signals),
        )

    score = (
        w.momentum * _safe(signals.get("momentum"))
        + w.squeeze * _safe(signals.get("squeeze"))
        + w.flow * _safe(signals.get("flow"))
        + w.iv_edge * _safe(signals.get("iv_edge"))
        + w.catalyst * _safe(signals.get("catalyst"))
    )

    tier = (
        Conviction.A_TIER if score >= cfg.tiers.a_tier_min
        else Conviction.B_TIER if score >= cfg.tiers.b_tier_min
        else Conviction.WATCHLIST if score >= cfg.tiers.watchlist_min
        else Conviction.REJECT
    )

    direction = _consensus_direction(signals)

    return CompositeScore(
        score=round(score, 2),
        tier=tier,
        direction=direction,
        signals=dict(signals),
    )


def _safe(s: SignalResult | None) -> float:
    if s is None:
        return 0.0
    return float(s.score)


def _consensus_direction(signals: Mapping[str, SignalResult]) -> int:
    """Direction inferred from momentum first; flow + catalyst can confirm/veto."""
    mom = signals.get("momentum")
    if mom and mom.direction != 0:
        return mom.direction
    flow = signals.get("flow")
    if flow and flow.direction != 0:
        return flow.direction
    cat = signals.get("catalyst")
    if cat and cat.direction != 0:
        return cat.direction
    return 0
