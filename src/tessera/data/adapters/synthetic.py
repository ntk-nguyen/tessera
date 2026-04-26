"""Synthetic options adapter — deterministic Black-Scholes pricing.

Used when no upstream options provider is configured (the common bootstrap
state). Lets the signal layer + backtest run end-to-end against synthetic
chains so the framework stays testable while real adapters are being wired.

Once Polygon / ORATS / UW are configured, this adapter is replaced — the
signal code does not change.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import polars as pl

from tessera.backtest.pricing import bs_greeks, bs_price
from tessera.data.adapters.base import FlowSummary, OptionContract


class SyntheticOptionsAdapter:
    """Generates deterministic option chains via Black-Scholes.

    Inputs assumed:
      - spot price (from bars)
      - implied vol (rough estimate from realized vol)
    Outputs Greeks consistent with the model.
    """

    def __init__(
        self,
        spot_provider,
        risk_free: float = 0.045,
        default_iv: float = 0.30,
    ):
        self._spot = spot_provider
        self.r = risk_free
        self.default_iv = default_iv

    async def expiries(self, ticker: str, as_of: date) -> list[date]:
        # Standard monthly expiries for the next 6 months — third Friday of each.
        out: list[date] = []
        cursor = as_of.replace(day=1)
        for _ in range(7):
            third_friday = _third_friday(cursor.year, cursor.month)
            if third_friday > as_of:
                out.append(third_friday)
            if cursor.month == 12:
                cursor = cursor.replace(year=cursor.year + 1, month=1)
            else:
                cursor = cursor.replace(month=cursor.month + 1)
        return out

    async def chain(
        self, ticker: str, as_of: date, expiry: date | None = None
    ) -> list[OptionContract]:
        spot = await self._spot(ticker, as_of)
        if not spot:
            return []
        iv = self.default_iv

        if expiry is None:
            expiries = await self.expiries(ticker, as_of)
            if not expiries:
                return []
            expiry = expiries[0]

        dte = max((expiry - as_of).days, 1)
        t = dte / 365.0

        # Strikes spaced ~1 wide for cheap names, wider for expensive ones.
        step = max(round(spot * 0.025), 1)
        strikes = [round(spot - step * i) for i in range(8, 0, -1)]
        strikes += [round(spot)]
        strikes += [round(spot + step * i) for i in range(1, 9)]
        strikes = sorted(set(s for s in strikes if s > 0))

        contracts: list[OptionContract] = []
        for k in strikes:
            for opt_type in ("call", "put"):
                price = bs_price(spot, k, t, self.r, iv, opt_type)
                greeks = bs_greeks(spot, k, t, self.r, iv, opt_type)
                bid = max(price - 0.05, 0.01)
                ask = price + 0.05
                contracts.append(
                    OptionContract(
                        symbol=f"{ticker}{expiry:%y%m%d}{opt_type[0].upper()}{int(k * 1000):08d}",
                        underlying=ticker,
                        expiry=expiry,
                        strike=float(k),
                        option_type=opt_type,  # type: ignore[arg-type]
                        bid=round(bid, 2),
                        ask=round(ask, 2),
                        last=round(price, 2),
                        volume=2000,
                        open_interest=5000,
                        iv=iv,
                        delta=greeks["delta"],
                        gamma=greeks["gamma"],
                        theta=greeks["theta"],
                        vega=greeks["vega"],
                    )
                )
        return contracts

    async def iv_history(
        self, ticker: str, start: date, end: date
    ) -> pl.DataFrame:
        # Synthetic flat IV history with mild noise. Real adapter overrides this.
        days = (end - start).days
        rows = []
        cursor = start
        for i in range(days + 1):
            rows.append(
                {
                    "date": cursor,
                    "iv30": self.default_iv + 0.02 * math.sin(i / 7),
                    "iv_rank": 50.0,
                }
            )
            cursor += timedelta(days=1)
        return pl.DataFrame(rows)


class SyntheticFlowAdapter:
    """No-op flow adapter that returns a neutral FlowSummary.

    Replace with UWFlowAdapter once UW_API_KEY is configured. The signal scorer
    treats neutral flow as a 50, so this lets the rest of the mosaic run
    without crashing.
    """

    async def flow_summary(
        self, ticker: str, as_of: date, lookback: int = 5
    ) -> FlowSummary:
        return FlowSummary(
            ticker=ticker,
            as_of=as_of,
            call_premium=0.0,
            put_premium=0.0,
            sweep_count=0,
            block_count=0,
            repeated_uoa_sessions=0,
        )


def _third_friday(year: int, month: int) -> date:
    d = date(year, month, 1)
    # weekday(): Mon=0..Sun=6; Friday=4
    offset = (4 - d.weekday()) % 7
    first_friday = d + timedelta(days=offset)
    return first_friday + timedelta(days=14)
