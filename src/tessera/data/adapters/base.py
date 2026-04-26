"""Adapter protocols + shared dataclasses.

Concrete adapters (Massive, Polygon, UW, Tradier) implement these protocols.
The signal layer never imports a concrete adapter directly — it only sees
these interfaces, which lets us swap providers without touching strategy code.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

import polars as pl

OptionType = Literal["call", "put"]


@dataclass(frozen=True, slots=True)
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True, slots=True)
class OptionContract:
    symbol: str
    underlying: str
    expiry: date
    strike: float
    option_type: OptionType
    bid: float
    ask: float
    last: float | None
    volume: int
    open_interest: int
    iv: float | None
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2 if (self.bid and self.ask) else (self.last or 0.0)

    @property
    def spread_pct(self) -> float:
        if not self.mid:
            return 1.0
        return abs(self.ask - self.bid) / self.mid


@dataclass(frozen=True, slots=True)
class EarningsEvent:
    ticker: str
    event_date: date
    when: Literal["bmo", "amc", "unknown"] = "unknown"
    eps_est: float | None = None
    eps_actual: float | None = None


@dataclass(frozen=True, slots=True)
class FlowSummary:
    """Rolling options flow summary for a ticker."""

    ticker: str
    as_of: date
    call_premium: float
    put_premium: float
    sweep_count: int
    block_count: int
    repeated_uoa_sessions: int  # how many of last 5 sessions had aligned UOA

    @property
    def net_premium(self) -> float:
        return self.call_premium - self.put_premium

    @property
    def total_premium(self) -> float:
        return self.call_premium + self.put_premium


class EquityAdapter(Protocol):
    """Underlying OHLCV + universe membership."""

    async def daily_bars(
        self, ticker: str, start: date, end: date
    ) -> pl.DataFrame: ...

    async def adv(self, ticker: str, lookback_days: int = 30) -> float: ...

    async def sp500_membership(self, as_of: date) -> list[str]: ...


class OptionsAdapter(Protocol):
    """Options chain + Greeks. Required for live scoring + backtest."""

    async def chain(
        self, ticker: str, as_of: date, expiry: date | None = None
    ) -> list[OptionContract]: ...

    async def expiries(self, ticker: str, as_of: date) -> list[date]: ...

    async def iv_history(
        self, ticker: str, start: date, end: date
    ) -> pl.DataFrame: ...


class FlowAdapter(Protocol):
    """Options flow / UOA."""

    async def flow_summary(
        self, ticker: str, as_of: date, lookback: int = 5
    ) -> FlowSummary: ...


class CalendarAdapter(Protocol):
    """Catalyst calendar: earnings, FOMC, etc."""

    async def earnings(self, ticker: str, start: date, end: date) -> list[EarningsEvent]: ...

    async def macro_events(self, start: date, end: date) -> list[tuple[date, str]]: ...
