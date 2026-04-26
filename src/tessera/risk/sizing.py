"""Position sizing.

  - 1.5% account risk on A-tier
  - 0.75% on B-tier
  - Max 6 concurrent positions
  - Max 30% open risk in any GICS sector
  - Max 2 positions with rolling 60d correlation > 0.7
"""
from __future__ import annotations

from dataclasses import dataclass

from tessera.config import strategy
from tessera.scoring.composite import Conviction


@dataclass(slots=True)
class PositionSize:
    contracts: int
    risk_dollars: float
    rejected: bool = False
    reason: str = ""


def size_position(
    *,
    account_value: float,
    tier: Conviction,
    contract_premium: float,  # premium per contract (mid)
    open_positions_count: int,
    sector: str,
    open_sector_exposure: dict[str, float],  # sector -> $ at risk
    correlated_open: int,  # how many open positions with corr > cap to this one
) -> PositionSize:
    """Risked dollars assume worst case = full premium loss; sizing reflects that."""
    cfg = strategy().risk

    if open_positions_count >= cfg.max_concurrent:
        return PositionSize(0, 0.0, rejected=True, reason="max_concurrent")

    if correlated_open >= cfg.max_correlated_positions:
        return PositionSize(0, 0.0, rejected=True, reason="correlation_cap")

    pct = cfg.a_tier_risk_pct if tier == Conviction.A_TIER else cfg.b_tier_risk_pct if tier == Conviction.B_TIER else 0.0
    if pct == 0:
        return PositionSize(0, 0.0, rejected=True, reason="non-actionable tier")

    risk_budget = account_value * pct

    # Sector cap: if adding this position would push sector exposure past max_sector_pct, scale down
    sector_open = open_sector_exposure.get(sector, 0.0)
    sector_cap = account_value * cfg.max_sector_pct
    sector_remaining = max(0.0, sector_cap - sector_open)
    if sector_remaining <= 0:
        return PositionSize(0, 0.0, rejected=True, reason="sector_concentration")

    risk_budget = min(risk_budget, sector_remaining)

    # Premium per contract is per-share; option contracts are 100 shares.
    cost_per_contract = contract_premium * 100.0
    if cost_per_contract <= 0:
        return PositionSize(0, 0.0, rejected=True, reason="zero_premium")

    contracts = int(risk_budget // cost_per_contract)
    if contracts == 0:
        return PositionSize(0, 0.0, rejected=True, reason="under_one_contract")

    return PositionSize(
        contracts=contracts,
        risk_dollars=contracts * cost_per_contract,
    )
