"""Strike picker.

A-tier: 0.40-0.50 delta (closer to ATM, max gamma).
B-tier: 0.30-0.40 delta (more time, less premium at risk).
Skip strikes with OI < 1000.
Prefer strikes near psychological round numbers.
"""
from __future__ import annotations

from datetime import date

from tessera.config import strategy
from tessera.data.adapters.base import OptionContract
from tessera.scoring.composite import Conviction


def pick_strike(
    *,
    chain: list[OptionContract],
    direction: int,
    tier: Conviction,
    as_of: date,
) -> OptionContract | None:
    if not chain or direction == 0:
        return None
    opt_type = "call" if direction == 1 else "put"
    candidates = [c for c in chain if c.option_type == opt_type]
    if not candidates:
        return None

    if tier == Conviction.A_TIER:
        delta_lo, delta_hi = 0.40, 0.50
    elif tier == Conviction.B_TIER:
        delta_lo, delta_hi = 0.30, 0.40
    else:
        delta_lo, delta_hi = 0.30, 0.50

    gates = strategy().liquidity

    def in_band(c: OptionContract) -> bool:
        if c.delta is None or c.open_interest < gates.open_interest_min:
            return False
        d = abs(c.delta)
        return delta_lo <= d <= delta_hi

    band = [c for c in candidates if in_band(c)]
    if not band:
        # Relax: pick closest to band midpoint, still respecting OI
        target = (delta_lo + delta_hi) / 2
        ranked = [
            c for c in candidates
            if c.delta is not None and c.open_interest >= gates.open_interest_min
        ]
        if not ranked:
            return None
        return min(ranked, key=lambda c: abs(abs(c.delta or 0) - target))

    # Round-number preference: tiebreaker among in-band
    return min(
        band,
        key=lambda c: (
            -_round_score(c.strike),
            abs(abs(c.delta or 0) - (delta_lo + delta_hi) / 2),
        ),
    )


def _round_score(strike: float) -> float:
    """Higher = rounder. $100 > $50 > $25 > $5 > $1 > random."""
    s = abs(strike)
    if s == 0:
        return 0
    for unit, val in [(100, 4), (50, 3), (25, 2), (10, 2), (5, 1), (1, 0.5)]:
        if s % unit == 0:
            return val
    return 0
