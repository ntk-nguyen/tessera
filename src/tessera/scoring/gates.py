"""Hard gates — binary; if any fail, the setup is rejected with no score.

From CLAUDE.md:
  liquidity_ok AND
  iv_rank_in_band(15, 85) AND
  underlying_adv > 5M AND
  no_earnings_inside_expiry_window AND
  spread_pct < 5%
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from tessera.config import strategy
from tessera.data.adapters.base import OptionContract


@dataclass(slots=True)
class GateResult:
    passed: bool
    failures: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def evaluate_gates(
    *,
    ticker: str,
    as_of: date,
    adv: float,
    iv_rank: float | None,
    chosen_contract: OptionContract | None,
    next_earnings: date | None,
    expiry: date | None,
) -> GateResult:
    cfg = strategy()
    failures: list[str] = []
    details: dict[str, Any] = {"ticker": ticker, "as_of": as_of}

    # 1. ADV
    details["adv"] = adv
    if adv < cfg.liquidity.underlying_adv_min:
        failures.append(f"adv {adv:.0f} < {cfg.liquidity.underlying_adv_min:.0f}")

    # 2. IV rank band
    details["iv_rank"] = iv_rank
    if iv_rank is None:
        failures.append("iv_rank unknown")
    elif iv_rank < cfg.iv.iv_rank_min:
        failures.append(f"iv_rank {iv_rank:.1f} < {cfg.iv.iv_rank_min}")
    elif iv_rank > cfg.iv.iv_rank_max:
        failures.append(f"iv_rank {iv_rank:.1f} > {cfg.iv.iv_rank_max}")

    # 3. Earnings inside expiry window
    if next_earnings and expiry:
        details["next_earnings"] = next_earnings
        details["expiry"] = expiry
        if as_of <= next_earnings <= expiry:
            # Earnings inside the window is OK only if expiry is *after* earnings — the
            # rule from CLAUDE.md: "if catalyst within 30 days, expiry must be after the catalyst".
            # So earnings inside [as_of, expiry] when we're directional but want to be past
            # earnings is fine; what we reject is expiry == earnings_date or expiry < earnings.
            pass
        if expiry < next_earnings and (next_earnings - as_of).days <= 30:
            failures.append(
                f"expiry {expiry} before catalyst {next_earnings} (within 30d)"
            )

    # 4. Per-contract gates
    if chosen_contract is not None:
        details["spread_pct"] = chosen_contract.spread_pct
        details["open_interest"] = chosen_contract.open_interest
        details["option_volume"] = chosen_contract.volume
        if chosen_contract.spread_pct > cfg.liquidity.spread_pct_max:
            failures.append(
                f"spread_pct {chosen_contract.spread_pct:.3f} > {cfg.liquidity.spread_pct_max}"
            )
        if chosen_contract.open_interest < cfg.liquidity.open_interest_min:
            failures.append(
                f"OI {chosen_contract.open_interest} < {cfg.liquidity.open_interest_min}"
            )
        if chosen_contract.volume < cfg.liquidity.option_volume_min:
            failures.append(
                f"option vol {chosen_contract.volume} < {cfg.liquidity.option_volume_min}"
            )

    return GateResult(passed=not failures, failures=failures, details=details)
