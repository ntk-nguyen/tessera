"""Exit rules.

  - Profit target: 30-50% on premium (default 40%)
  - Hard stop: -40% on premium OR underlying breaks invalidation level
  - Time stop: if no progress by 50% of remaining DTE, close at market
  - Catalyst exit: close 1 trading day before known catalyst (unless thesis IS the catalyst)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from tessera.config import strategy


class ExitReason(str, Enum):
    PROFIT_TARGET = "profit_target"
    HARD_STOP = "hard_stop"
    INVALIDATION = "invalidation"
    TIME_STOP = "time_stop"
    CATALYST_EXIT = "catalyst_exit"
    EXPIRY = "expiry"
    HOLD = "hold"


@dataclass(slots=True)
class ExitDecision:
    exit: bool
    reason: ExitReason
    pnl_pct: float
    notes: str = ""


def evaluate_exit(
    *,
    as_of: date,
    entry_premium: float,
    current_premium: float,
    entry_date: date,
    expiry: date,
    underlying_price: float | None = None,
    invalidation_price: float | None = None,
    direction: int = 0,
    next_catalyst: date | None = None,
    catalyst_is_thesis: bool = False,
    profit_target: float | None = None,
    hard_stop: float | None = None,
) -> ExitDecision:
    cfg = strategy().risk
    target = profit_target if profit_target is not None else cfg.profit_target_pct
    stop = hard_stop if hard_stop is not None else cfg.hard_stop_pct

    if entry_premium <= 0:
        return ExitDecision(True, ExitReason.HARD_STOP, -1.0, "zero entry premium")

    pnl_pct = (current_premium - entry_premium) / entry_premium

    # Expiry today or past
    if as_of >= expiry:
        return ExitDecision(True, ExitReason.EXPIRY, pnl_pct, "at expiry")

    # Profit target
    if pnl_pct >= target:
        return ExitDecision(True, ExitReason.PROFIT_TARGET, pnl_pct)

    # Hard stop on premium
    if pnl_pct <= stop:
        return ExitDecision(True, ExitReason.HARD_STOP, pnl_pct)

    # Invalidation: underlying breaks the level on the wrong side
    if invalidation_price is not None and underlying_price is not None and direction != 0:
        if direction == 1 and underlying_price <= invalidation_price:
            return ExitDecision(
                True, ExitReason.INVALIDATION, pnl_pct,
                f"price {underlying_price:.2f} <= invalidation {invalidation_price:.2f}",
            )
        if direction == -1 and underlying_price >= invalidation_price:
            return ExitDecision(
                True, ExitReason.INVALIDATION, pnl_pct,
                f"price {underlying_price:.2f} >= invalidation {invalidation_price:.2f}",
            )

    # Time stop: 50% of remaining DTE elapsed without crossing the +50%-of-target mark
    total_dte = max((expiry - entry_date).days, 1)
    elapsed = (as_of - entry_date).days
    elapsed_frac = elapsed / total_dte
    if elapsed_frac >= cfg.time_stop_dte_pct and pnl_pct < target * 0.5:
        return ExitDecision(
            True, ExitReason.TIME_STOP, pnl_pct,
            f"{elapsed}/{total_dte} DTE elapsed without progress",
        )

    # Catalyst: close one trading day before, unless catalyst itself is the thesis
    if next_catalyst is not None and not catalyst_is_thesis:
        if (next_catalyst - as_of).days <= 1:
            return ExitDecision(
                True, ExitReason.CATALYST_EXIT, pnl_pct,
                f"catalyst {next_catalyst} within 1 trading day",
            )

    return ExitDecision(False, ExitReason.HOLD, pnl_pct)
