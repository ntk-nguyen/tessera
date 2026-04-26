"""End-to-end scanner: universe → features → signals → composite → selection.

This is the single function the CLI/API/backtest call to score the whole
universe on a given as_of and return a sorted list of setups.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from datetime import date
from typing import Awaitable, Callable

import polars as pl

from tessera.data.adapters.base import OptionContract
from tessera.scoring.composite import CompositeScore, Conviction, score_setup
from tessera.scoring.gates import evaluate_gates
from tessera.selection.dte import pick_expiry
from tessera.selection.strike import pick_strike
from tessera.signals.base import Signal, SignalResult


@dataclass(slots=True)
class ScanRow:
    ticker: str
    score: float
    tier: str
    direction: int
    expiry: date | None
    strike: float | None
    option_type: str | None
    contract_mid: float | None
    momentum: float
    squeeze: float
    flow: float
    iv_edge: float
    catalyst: float
    notes: dict
    rejected_reason: str | None = None


FeatureProvider = Callable[
    [str, date], Awaitable[tuple[pl.DataFrame, list[OptionContract], dict]]
]


async def scan_universe(
    as_of: date,
    tickers: list[str],
    features: FeatureProvider,
    signals: list[Signal],
    concurrency: int = 8,
) -> list[ScanRow]:
    sem = asyncio.Semaphore(concurrency)

    async def one(t: str) -> ScanRow | None:
        async with sem:
            return await _scan_ticker(t, as_of, features, signals)

    results = await asyncio.gather(*(one(t) for t in tickers))
    rows = [r for r in results if r is not None]
    rows.sort(key=lambda r: r.score, reverse=True)
    return rows


async def _scan_ticker(
    ticker: str,
    as_of: date,
    features: FeatureProvider,
    signals: list[Signal],
) -> ScanRow | None:
    try:
        bars, chain, ctx = await features(ticker, as_of)
    except Exception as e:
        return ScanRow(
            ticker, 0, Conviction.REJECT.value, 0, None, None, None, None,
            0, 0, 0, 0, 0, {}, rejected_reason=f"features error: {e}",
        )
    if bars.is_empty():
        return None

    sigs: dict[str, SignalResult] = {}
    for s in signals:
        try:
            r = await s.score(ticker, as_of, bars, ctx)
            sigs[s.name] = r
            if s.name == "momentum":
                ctx["momentum_direction"] = r.direction
        except Exception:
            sigs[s.name] = SignalResult(s.name, 0.0, notes="signal error")

    composite = score_setup(sigs)
    notes = {name: {"score": r.score, "components": r.components, "notes": r.notes} for name, r in sigs.items()}

    if not composite.actionable:
        return ScanRow(
            ticker=ticker,
            score=composite.score,
            tier=composite.tier.value,
            direction=composite.direction,
            expiry=None,
            strike=None,
            option_type=None,
            contract_mid=None,
            momentum=sigs.get("momentum", SignalResult("momentum", 0)).score,
            squeeze=sigs.get("squeeze", SignalResult("squeeze", 0)).score,
            flow=sigs.get("flow", SignalResult("flow", 0)).score,
            iv_edge=sigs.get("iv_edge", SignalResult("iv_edge", 0)).score,
            catalyst=sigs.get("catalyst", SignalResult("catalyst", 0)).score,
            notes=notes,
            rejected_reason="below tier threshold",
        )

    # Pick expiry + strike
    expiries = sorted({c.expiry for c in chain})
    sq = sigs.get("squeeze")
    squeeze_released = bool(sq and 0 <= sq.components.get("release_age", -1) <= 3)
    expiry = pick_expiry(
        as_of=as_of,
        available_expiries=expiries,
        next_catalyst=ctx.get("next_earnings"),
        squeeze_just_released=squeeze_released,
        tier=composite.tier,
    )
    if expiry is None:
        return ScanRow(
            ticker, composite.score, composite.tier.value, composite.direction,
            None, None, None, None,
            sigs.get("momentum", SignalResult("momentum", 0)).score,
            sigs.get("squeeze", SignalResult("squeeze", 0)).score,
            sigs.get("flow", SignalResult("flow", 0)).score,
            sigs.get("iv_edge", SignalResult("iv_edge", 0)).score,
            sigs.get("catalyst", SignalResult("catalyst", 0)).score,
            notes, rejected_reason="no expiry available",
        )
    chain_for_expiry = [c for c in chain if c.expiry == expiry]
    contract = pick_strike(
        chain=chain_for_expiry, direction=composite.direction,
        tier=composite.tier, as_of=as_of,
    )
    if contract is None:
        return ScanRow(
            ticker, composite.score, composite.tier.value, composite.direction,
            expiry, None, None, None,
            sigs.get("momentum", SignalResult("momentum", 0)).score,
            sigs.get("squeeze", SignalResult("squeeze", 0)).score,
            sigs.get("flow", SignalResult("flow", 0)).score,
            sigs.get("iv_edge", SignalResult("iv_edge", 0)).score,
            sigs.get("catalyst", SignalResult("catalyst", 0)).score,
            notes, rejected_reason="no contract in delta band",
        )

    # Final hard-gate check
    gate = evaluate_gates(
        ticker=ticker,
        as_of=as_of,
        adv=ctx.get("adv", 0.0),
        iv_rank=ctx.get("iv_rank"),
        chosen_contract=contract,
        next_earnings=ctx.get("next_earnings"),
        expiry=expiry,
    )
    if not gate.passed:
        return ScanRow(
            ticker, composite.score, Conviction.REJECT.value, composite.direction,
            expiry, contract.strike, contract.option_type, contract.mid,
            sigs.get("momentum", SignalResult("momentum", 0)).score,
            sigs.get("squeeze", SignalResult("squeeze", 0)).score,
            sigs.get("flow", SignalResult("flow", 0)).score,
            sigs.get("iv_edge", SignalResult("iv_edge", 0)).score,
            sigs.get("catalyst", SignalResult("catalyst", 0)).score,
            notes, rejected_reason="; ".join(gate.failures),
        )

    return ScanRow(
        ticker=ticker,
        score=composite.score,
        tier=composite.tier.value,
        direction=composite.direction,
        expiry=expiry,
        strike=contract.strike,
        option_type=contract.option_type,
        contract_mid=contract.mid,
        momentum=sigs.get("momentum", SignalResult("momentum", 0)).score,
        squeeze=sigs.get("squeeze", SignalResult("squeeze", 0)).score,
        flow=sigs.get("flow", SignalResult("flow", 0)).score,
        iv_edge=sigs.get("iv_edge", SignalResult("iv_edge", 0)).score,
        catalyst=sigs.get("catalyst", SignalResult("catalyst", 0)).score,
        notes=notes,
    )


def scan_row_to_dict(row: ScanRow) -> dict:
    d = asdict(row)
    if row.expiry:
        d["expiry"] = row.expiry.isoformat()
    return d
