"""Universe construction.

Pulls point-in-time S&P 500 membership, computes ADV, then applies the
liquidity gates from CLAUDE.md. Spread/OI/option-volume gates are applied
later (per-strike), since they require the chain — see scoring/gates.py.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date

from tessera.config import strategy
from tessera.data.adapters.massive import MassiveAdapter
from tessera.data.cache import Cache


@dataclass(slots=True)
class UniverseMember:
    ticker: str
    sector: str
    in_sp500: bool
    passes_liquidity: bool
    adv: float


# Static sector map fallback (GICS). For production, swap with adapter call.
_SECTOR_HINT: dict[str, str] = {
    "AAPL": "Information Technology", "MSFT": "Information Technology",
    "NVDA": "Information Technology", "AMD": "Information Technology",
    "AVGO": "Information Technology", "INTC": "Information Technology",
    "QCOM": "Information Technology", "ORCL": "Information Technology",
    "CRM": "Information Technology", "ADBE": "Information Technology",
    "AMAT": "Information Technology", "LRCX": "Information Technology",
    "KLAC": "Information Technology", "MU": "Information Technology",
    "CSCO": "Information Technology", "TXN": "Information Technology",
    "INTU": "Information Technology", "NOW": "Information Technology",
    "PANW": "Information Technology", "ACN": "Information Technology",
    "IBM": "Information Technology", "ADP": "Information Technology",
    "ADI": "Information Technology", "FI": "Financials",
    "GOOGL": "Communication Services", "GOOG": "Communication Services",
    "META": "Communication Services", "NFLX": "Communication Services",
    "DIS": "Communication Services", "VZ": "Communication Services",
    "T": "Communication Services",
    "AMZN": "Consumer Discretionary", "TSLA": "Consumer Discretionary",
    "HD": "Consumer Discretionary", "MCD": "Consumer Discretionary",
    "NKE": "Consumer Discretionary", "LOW": "Consumer Discretionary",
    "TJX": "Consumer Discretionary", "BKNG": "Consumer Discretionary",
    "SBUX": "Consumer Discretionary",
    "JPM": "Financials", "V": "Financials", "MA": "Financials",
    "BAC": "Financials", "WFC": "Financials", "C": "Financials",
    "GS": "Financials", "MS": "Financials", "AXP": "Financials",
    "BLK": "Financials", "BRK.B": "Financials", "SPGI": "Financials",
    "SCHW": "Financials", "PGR": "Financials", "CME": "Financials",
    "CB": "Financials", "MMC": "Financials",
    "LLY": "Health Care", "UNH": "Health Care", "JNJ": "Health Care",
    "MRK": "Health Care", "ABBV": "Health Care", "TMO": "Health Care",
    "ABT": "Health Care", "PFE": "Health Care", "AMGN": "Health Care",
    "DHR": "Health Care", "BMY": "Health Care", "GILD": "Health Care",
    "ISRG": "Health Care", "VRTX": "Health Care", "REGN": "Health Care",
    "SYK": "Health Care", "BSX": "Health Care", "ZTS": "Health Care",
    "ELV": "Health Care", "HCA": "Health Care", "CI": "Health Care",
    "XOM": "Energy", "CVX": "Energy",
    "PG": "Consumer Staples", "COST": "Consumer Staples",
    "WMT": "Consumer Staples", "PEP": "Consumer Staples",
    "KO": "Consumer Staples", "MDLZ": "Consumer Staples",
    "PM": "Consumer Staples", "MO": "Consumer Staples",
    "TGT": "Consumer Staples", "EL": "Consumer Staples",
    "LIN": "Materials",
    "CAT": "Industrials", "GE": "Industrials", "RTX": "Industrials",
    "BA": "Industrials", "DE": "Industrials", "ETN": "Industrials",
    "UPS": "Industrials", "LMT": "Industrials",
    "AMT": "Real Estate", "PLD": "Real Estate",
    "NEE": "Utilities", "DUK": "Utilities", "SO": "Utilities",
}


def sector_for(ticker: str) -> str:
    return _SECTOR_HINT.get(ticker, "Unknown")


async def build_universe(
    as_of: date,
    adapter: MassiveAdapter | None = None,
    cache: Cache | None = None,
    write: bool = True,
) -> list[UniverseMember]:
    adapter = adapter or MassiveAdapter()
    cache = cache or Cache()
    gates = strategy().liquidity

    tickers = await adapter.sp500_membership(as_of)

    sem = asyncio.Semaphore(8)

    async def measure(t: str) -> UniverseMember:
        async with sem:
            adv = await adapter.adv(t, lookback_days=30)
        return UniverseMember(
            ticker=t,
            sector=sector_for(t),
            in_sp500=True,
            passes_liquidity=adv >= gates.underlying_adv_min,
            adv=adv,
        )

    members = await asyncio.gather(*(measure(t) for t in tickers))

    if write:
        cache.write_universe(
            as_of,
            [
                {
                    "ticker": m.ticker,
                    "sector": m.sector,
                    "in_sp500": m.in_sp500,
                    "passes_liquidity": m.passes_liquidity,
                    "adv": m.adv,
                }
                for m in members
            ],
        )
    return members
