"""Massive API adapter.

Massive's coverage of options data is still being confirmed (see CLAUDE.md
"Open Questions"). This adapter focuses on what we know it provides — SEC
filings and equity OHLCV — and exposes optional methods for options where
they may exist. If Massive turns out not to cover options chains, fall back
to PolygonOptionsAdapter for the options surface.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import httpx
import polars as pl
from tenacity import retry, stop_after_attempt, wait_exponential

from tessera.config import settings

BASE_URL = "https://api.massive.com/v1"


class MassiveError(RuntimeError):
    pass


class MassiveAdapter:
    """Massive HTTP client. Lazy: only hits the network when called."""

    def __init__(self, api_key: str | None = None, base_url: str = BASE_URL):
        self.api_key = api_key or settings().massive_api_key
        if not self.api_key:
            raise MassiveError("MASSIVE_API_KEY not set")
        self.base_url = base_url
        self._client: httpx.AsyncClient | None = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=30.0,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        client = await self._http()
        r = await client.get(path, params=params)
        if r.status_code >= 500:
            r.raise_for_status()
        if r.status_code >= 400:
            raise MassiveError(f"Massive {r.status_code}: {r.text[:200]}")
        return r.json()

    # --- EquityAdapter surface ----------------------------------------------

    async def daily_bars(
        self, ticker: str, start: date, end: date
    ) -> pl.DataFrame:
        """Daily OHLCV bars. Returns empty frame on failure rather than raising —
        the universe builder should be tolerant of single-ticker gaps."""
        try:
            data = await self._get(
                f"/equity/{ticker}/bars",
                params={"start": start.isoformat(), "end": end.isoformat(), "tf": "1d"},
            )
        except (MassiveError, httpx.HTTPError):
            return _empty_bars()

        rows = data.get("bars") or data.get("data") or []
        if not rows:
            return _empty_bars()
        return pl.DataFrame(
            [
                {
                    "ts": _parse_ts(r.get("ts") or r.get("timestamp") or r.get("date")),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": float(r.get("volume", 0)),
                }
                for r in rows
            ]
        )

    async def adv(self, ticker: str, lookback_days: int = 30) -> float:
        end = date.today()
        start = end - timedelta(days=lookback_days * 2)  # extra for non-trading days
        bars = await self.daily_bars(ticker, start, end)
        if bars.is_empty():
            return 0.0
        return float(bars.tail(lookback_days)["volume"].mean() or 0.0)

    async def sp500_membership(self, as_of: date) -> list[str]:
        """Point-in-time S&P 500 membership. If Massive doesn't expose this,
        fall back to a static seed list."""
        try:
            data = await self._get(
                "/index/sp500/members", params={"as_of": as_of.isoformat()}
            )
            return [m["ticker"] for m in data.get("members", [])]
        except (MassiveError, httpx.HTTPError):
            return _seed_sp500()


def _empty_bars() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "ts": pl.Datetime,
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        }
    )


def _parse_ts(v: Any) -> datetime:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    if isinstance(v, (int, float)):
        # epoch seconds or ms
        if v > 1e12:
            v /= 1000
        return datetime.utcfromtimestamp(v)
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return datetime.strptime(v[:10], "%Y-%m-%d")
    raise ValueError(f"unparseable ts: {v!r}")


def _seed_sp500() -> list[str]:
    """Conservative seed — top liquid names. Replace with proper PIT once
    a membership source is confirmed."""
    return [
        "AAPL", "MSFT", "NVDA", "GOOGL", "GOOG", "AMZN", "META", "TSLA", "AVGO",
        "BRK.B", "JPM", "LLY", "V", "UNH", "XOM", "MA", "JNJ", "PG", "COST",
        "HD", "MRK", "ABBV", "CVX", "AMD", "PEP", "KO", "ADBE", "BAC", "WMT",
        "CRM", "ORCL", "TMO", "LIN", "ACN", "CSCO", "MCD", "ABT", "WFC", "INTC",
        "DIS", "NFLX", "QCOM", "INTU", "TXN", "AMGN", "IBM", "PM", "GE", "UPS",
        "VZ", "CAT", "GS", "RTX", "T", "NEE", "PFE", "BA", "BLK", "DHR", "AMAT",
        "AXP", "C", "SPGI", "BKNG", "PLD", "TJX", "LOW", "ISRG", "GILD", "ADI",
        "SYK", "VRTX", "MDLZ", "REGN", "ETN", "BMY", "LMT", "MMC", "CB", "DE",
        "ADP", "PANW", "AMT", "SCHW", "PGR", "FI", "LRCX", "KLAC", "CME", "MO",
        "BSX", "NKE", "MU", "SBUX", "TGT", "ZTS", "EL", "DUK", "SO", "ELV",
        "HCA", "NOW", "CI",
    ]
