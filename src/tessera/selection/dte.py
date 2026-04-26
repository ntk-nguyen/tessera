"""Expiry picker.

From CLAUDE.md:

if catalyst within 30 days:
    expiry = first monthly >= catalyst_date + 7
elif squeeze just released:
    expiry = 30-45 DTE
elif pure momentum, no immediate catalyst:
    expiry = 45-60 DTE
elif lower conviction (B-tier):
    expiry = 60-90 DTE
"""
from __future__ import annotations

from datetime import date, timedelta

from tessera.scoring.composite import Conviction


def pick_expiry(
    *,
    as_of: date,
    available_expiries: list[date],
    next_catalyst: date | None,
    squeeze_just_released: bool,
    tier: Conviction,
) -> date | None:
    if not available_expiries:
        return None
    expiries = sorted(d for d in available_expiries if d > as_of)
    if not expiries:
        return None

    if next_catalyst is not None and (next_catalyst - as_of).days <= 30:
        target_after = next_catalyst + timedelta(days=7)
        for e in expiries:
            if e >= target_after:
                return e
        return expiries[-1]

    if squeeze_just_released:
        return _closest(expiries, as_of, lo=30, hi=45)

    if tier == Conviction.A_TIER:
        return _closest(expiries, as_of, lo=45, hi=60)

    if tier == Conviction.B_TIER:
        return _closest(expiries, as_of, lo=60, hi=90)

    return _closest(expiries, as_of, lo=45, hi=60)


def _closest(expiries: list[date], as_of: date, lo: int, hi: int) -> date:
    """Pick expiry whose DTE falls inside [lo, hi]; if none, the closest to mid."""
    in_band = [e for e in expiries if lo <= (e - as_of).days <= hi]
    if in_band:
        return in_band[0]
    mid = (lo + hi) // 2
    return min(expiries, key=lambda e: abs((e - as_of).days - mid))
