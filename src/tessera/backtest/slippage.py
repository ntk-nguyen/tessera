"""Realistic fill model.

Entry: midpoint + half spread (we cross the spread).
Exit:  midpoint - half spread.
Plus per-contract commission.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class FillModel:
    commission_per_contract: float = 0.65
    half_spread_paid: float = 0.5  # 1.0 = pay full spread; 0.5 = pay half
    max_slippage_pct: float = 0.05  # cap if spread is huge


def realistic_fill(
    *,
    bid: float,
    ask: float,
    side: str,  # "buy" or "sell"
    contracts: int = 1,
    model: FillModel | None = None,
) -> float:
    """Returns net per-contract fill price (excluding commission).
    Use commission separately for cash accounting."""
    m = model or FillModel()
    if bid <= 0 and ask <= 0:
        return 0.0
    mid = (bid + ask) / 2 if (bid > 0 and ask > 0) else (bid or ask)
    spread = max(ask - bid, 0.0)
    half = (spread / 2) * m.half_spread_paid
    cap = mid * m.max_slippage_pct
    half = min(half, cap)
    if side == "buy":
        return mid + half
    return max(mid - half, 0.0)
