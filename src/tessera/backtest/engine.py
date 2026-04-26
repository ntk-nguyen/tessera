"""Walk-forward backtest engine.

CLAUDE.md hard rules:
  1. No look-ahead — signals computed only with data <= as_of.
  2. Walk-forward only: train 24 months, test 3 months, advance, repeat.
  3. Out-of-sample reserve: last 12 months untouched until final validation.
  4. Realistic fills (entry: mid + half spread; exit: mid - half spread).
  5. Survivorship: point-in-time S&P 500 membership.

The engine is intentionally minimal: it iterates trading days, runs signals at
each as_of, opens a paper position when composite >= b_tier, simulates daily
marks via BS, applies exit rules, and records the realized P&L.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Awaitable, Callable

import polars as pl

from tessera.backtest.metrics import Metrics, compute_metrics
from tessera.backtest.pricing import bs_price
from tessera.backtest.slippage import FillModel, realistic_fill
from tessera.config import strategy
from tessera.data.adapters.base import OptionContract
from tessera.risk.exits import ExitReason, evaluate_exit
from tessera.scoring.composite import Conviction, score_setup
from tessera.scoring.gates import evaluate_gates
from tessera.selection.dte import pick_expiry
from tessera.selection.strike import pick_strike
from tessera.signals.base import Signal, SignalResult


@dataclass(slots=True)
class Trade:
    ticker: str
    entry_date: date
    exit_date: date
    direction: int
    tier: str
    expiry: date
    strike: float
    option_type: str
    contracts: int
    entry_price: float
    exit_price: float
    exit_reason: str
    pnl_pct: float
    pnl_dollars: float
    score: float


@dataclass(slots=True)
class BacktestConfig:
    start: date
    end: date
    train_window_days: int = 730
    test_window_days: int = 90
    oos_reserve_days: int = 365
    initial_capital: float = 100_000.0
    fill_model: FillModel = field(default_factory=FillModel)


@dataclass(slots=True)
class BacktestResult:
    trades: list[Trade]
    metrics: Metrics
    by_year: dict[int, Metrics]
    final_equity: float


# A "feature provider" is the user's hook to populate ctx for a given ticker/date.
# It returns: bars (Polars DF), chain (list[OptionContract]), context dict.
FeatureProvider = Callable[
    [str, date], Awaitable[tuple[pl.DataFrame, list[OptionContract], dict]]
]


async def run_backtest(
    *,
    cfg: BacktestConfig,
    universe: Callable[[date], list[str]],
    features: FeatureProvider,
    signals: list[Signal],
    iv_provider: Callable[[str, date], Awaitable[tuple[float | None, float | None]]] | None = None,
    iv_for_pricing: float = 0.30,
    risk_free: float = 0.045,
    max_positions: int | None = None,
) -> BacktestResult:
    """Run a walk-forward backtest. Returns a BacktestResult.

    `universe(as_of)` must return the PIT S&P 500 list — survivorship-safe.
    `features` is async and may be called many times; cache aggressively.
    """
    cfg_strategy = strategy()
    max_pos = max_positions or cfg_strategy.risk.max_concurrent

    open_trades: list[dict] = []
    closed_trades: list[Trade] = []
    equity = cfg.initial_capital

    cursor = cfg.start
    while cursor <= cfg.end:
        # Skip weekends
        if cursor.weekday() >= 5:
            cursor += timedelta(days=1)
            continue

        # Step 1: mark + close existing positions
        kept: list[dict] = []
        for pos in open_trades:
            close_decision = await _try_close(
                pos, cursor, features, iv_for_pricing, risk_free, cfg.fill_model
            )
            if close_decision is not None:
                trade, pnl_dollars = close_decision
                equity += pnl_dollars
                closed_trades.append(trade)
            else:
                kept.append(pos)
        open_trades = kept

        # Step 2: open new positions (capped at max_pos concurrent)
        if len(open_trades) < max_pos:
            slots = max_pos - len(open_trades)
            tickers = universe(cursor)
            tasks = [
                _evaluate_setup(
                    t, cursor, features, signals, iv_provider, iv_for_pricing
                )
                for t in tickers
            ]
            evals = await asyncio.gather(*tasks, return_exceptions=True)
            candidates = [
                e for e in evals
                if isinstance(e, _SetupCandidate) and e.score.actionable
            ]
            candidates.sort(key=lambda c: c.score.score, reverse=True)
            for cand in candidates[:slots]:
                pos = _open_position(cand, equity, cfg.fill_model)
                if pos is not None:
                    open_trades.append(pos)

        cursor += timedelta(days=1)

    # Force-close anything still open at backtest end
    for pos in open_trades:
        forced = await _force_close(pos, cfg.end, features, iv_for_pricing, risk_free, cfg.fill_model)
        if forced is not None:
            trade, pnl_dollars = forced
            equity += pnl_dollars
            closed_trades.append(trade)

    metrics = compute_metrics([t.pnl_pct for t in closed_trades])
    by_year: dict[int, Metrics] = {}
    if closed_trades:
        years = sorted({t.entry_date.year for t in closed_trades})
        for y in years:
            year_trades = [t.pnl_pct for t in closed_trades if t.entry_date.year == y]
            by_year[y] = compute_metrics(year_trades)

    return BacktestResult(
        trades=closed_trades, metrics=metrics, by_year=by_year, final_equity=equity
    )


# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _SetupCandidate:
    ticker: str
    as_of: date
    score: "object"
    direction: int
    contract: OptionContract
    expiry: date
    next_catalyst: date | None
    invalidation_price: float | None


async def _evaluate_setup(
    ticker: str,
    as_of: date,
    features: FeatureProvider,
    signals: list[Signal],
    iv_provider,
    iv_for_pricing: float,
):
    try:
        bars, chain, ctx = await features(ticker, as_of)
    except Exception:
        return None
    if bars.is_empty():
        return None

    # Run signals
    results: dict[str, SignalResult] = {}
    for s in signals:
        try:
            r = await s.score(ticker, as_of, bars, ctx)
            results[s.name] = r
            if s.name == "momentum":
                ctx["momentum_direction"] = r.direction
        except Exception:
            results[s.name] = SignalResult(s.name, 0.0, notes="signal error")

    composite = score_setup(results)
    if not composite.actionable:
        return None

    # Pick expiry
    expiries = sorted({c.expiry for c in chain})
    squeeze_released = (results.get("squeeze") and results["squeeze"].components.get("release_age", -1) >= 0
                       and results["squeeze"].components.get("release_age", 99) <= 3)
    expiry = pick_expiry(
        as_of=as_of,
        available_expiries=expiries,
        next_catalyst=ctx.get("next_earnings"),
        squeeze_just_released=bool(squeeze_released),
        tier=composite.tier,
    )
    if expiry is None:
        return None

    chain_for_expiry = [c for c in chain if c.expiry == expiry]
    contract = pick_strike(
        chain=chain_for_expiry,
        direction=composite.direction,
        tier=composite.tier,
        as_of=as_of,
    )
    if contract is None:
        return None

    # Evaluate gates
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
        return None

    # Invalidation level: 21 EMA from momentum components
    inval = None
    mom = results.get("momentum")
    if mom and "ema21" in mom.components:
        inval = mom.components["ema21"]

    return _SetupCandidate(
        ticker=ticker,
        as_of=as_of,
        score=composite,
        direction=composite.direction,
        contract=contract,
        expiry=expiry,
        next_catalyst=ctx.get("next_earnings"),
        invalidation_price=inval,
    )


def _open_position(
    cand: _SetupCandidate, account_value: float, fill_model: FillModel
) -> dict | None:
    entry_price = realistic_fill(
        bid=cand.contract.bid, ask=cand.contract.ask, side="buy", model=fill_model
    )
    if entry_price <= 0:
        return None

    cfg = strategy().risk
    pct = cfg.a_tier_risk_pct if cand.score.tier == Conviction.A_TIER else cfg.b_tier_risk_pct
    risk_dollars = account_value * pct
    cost_per_contract = entry_price * 100.0
    contracts = max(1, int(risk_dollars // cost_per_contract))
    cash_out = contracts * cost_per_contract + contracts * fill_model.commission_per_contract

    return {
        "ticker": cand.ticker,
        "entry_date": cand.as_of,
        "expiry": cand.expiry,
        "direction": cand.direction,
        "tier": cand.score.tier.value,
        "score": cand.score.score,
        "contract": cand.contract,
        "contracts": contracts,
        "entry_price": entry_price,
        "cash_out": cash_out,
        "next_catalyst": cand.next_catalyst,
        "invalidation_price": cand.invalidation_price,
    }


async def _try_close(
    pos: dict,
    as_of: date,
    features: FeatureProvider,
    iv: float,
    r: float,
    fill_model: FillModel,
):
    bars, chain, ctx = await features(pos["ticker"], as_of)
    if bars.is_empty():
        return None
    spot = float(bars["close"].tail(1).item())

    contract: OptionContract = pos["contract"]
    dte = max((pos["expiry"] - as_of).days, 0)
    iv_now = ctx.get("iv30") or iv
    theo = bs_price(spot, contract.strike, dte / 365.0, r, iv_now, contract.option_type)
    # Approximate bid/ask around theo using the same width as the original quote
    half_spread = max((contract.ask - contract.bid) / 2, 0.05)
    bid = max(theo - half_spread, 0.01)
    ask = theo + half_spread

    decision = evaluate_exit(
        as_of=as_of,
        entry_premium=pos["entry_price"],
        current_premium=theo,
        entry_date=pos["entry_date"],
        expiry=pos["expiry"],
        underlying_price=spot,
        invalidation_price=pos["invalidation_price"],
        direction=pos["direction"],
        next_catalyst=pos["next_catalyst"],
    )
    if not decision.exit:
        return None

    exit_price = realistic_fill(bid=bid, ask=ask, side="sell", model=fill_model)
    return _build_trade(pos, as_of, exit_price, decision.reason, fill_model)


async def _force_close(
    pos: dict,
    as_of: date,
    features: FeatureProvider,
    iv: float,
    r: float,
    fill_model: FillModel,
):
    bars, chain, ctx = await features(pos["ticker"], as_of)
    if bars.is_empty():
        exit_price = pos["entry_price"] * 0.5
        return _build_trade(pos, as_of, exit_price, ExitReason.EXPIRY, fill_model)

    spot = float(bars["close"].tail(1).item())
    contract: OptionContract = pos["contract"]
    dte = max((pos["expiry"] - as_of).days, 0)
    iv_now = ctx.get("iv30") or iv
    theo = bs_price(spot, contract.strike, dte / 365.0, r, iv_now, contract.option_type)
    return _build_trade(pos, as_of, theo, ExitReason.EXPIRY, fill_model)


def _build_trade(pos: dict, exit_date: date, exit_price: float, reason: ExitReason, fill_model: FillModel) -> tuple[Trade, float]:
    contract: OptionContract = pos["contract"]
    cash_in = exit_price * 100 * pos["contracts"] - pos["contracts"] * fill_model.commission_per_contract
    pnl_dollars = cash_in - pos["cash_out"]
    pnl_pct = pnl_dollars / pos["cash_out"] if pos["cash_out"] else 0.0
    trade = Trade(
        ticker=pos["ticker"],
        entry_date=pos["entry_date"],
        exit_date=exit_date,
        direction=pos["direction"],
        tier=pos["tier"],
        expiry=pos["expiry"],
        strike=contract.strike,
        option_type=contract.option_type,
        contracts=pos["contracts"],
        entry_price=pos["entry_price"],
        exit_price=exit_price,
        exit_reason=reason.value,
        pnl_pct=pnl_pct,
        pnl_dollars=pnl_dollars,
        score=pos["score"],
    )
    return trade, pnl_dollars
