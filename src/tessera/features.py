"""Default feature provider — wires bars (Massive) + synthetic chains.

This is the function the scanner calls per (ticker, as_of). It pulls daily
bars from the cache (filling from upstream as needed), generates a synthetic
options chain from spot, and assembles the ctx dict that signals consume.

Once Polygon/UW are wired, swap the chain + flow + iv_history sources here.
The signal layer doesn't change.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import polars as pl

from tessera.data.adapters.base import OptionContract
from tessera.data.adapters.massive import MassiveAdapter
from tessera.data.adapters.synthetic import SyntheticFlowAdapter, SyntheticOptionsAdapter
from tessera.data.cache import Cache


class FeatureProvider:
    """Configurable provider — inject real adapters as they become available."""

    def __init__(
        self,
        equity_adapter: Any | None = None,
        options_adapter: Any | None = None,
        flow_adapter: Any | None = None,
        cache: Cache | None = None,
        warmup_days: int = 200,
    ):
        self.cache = cache or Cache()
        self.equity = equity_adapter or MassiveAdapter()
        self.options = options_adapter or SyntheticOptionsAdapter(
            spot_provider=self._spot_at
        )
        self.flow = flow_adapter or SyntheticFlowAdapter()
        self.warmup_days = warmup_days

    async def __call__(
        self, ticker: str, as_of: date
    ) -> tuple[pl.DataFrame, list[OptionContract], dict]:
        bars = await self._bars(ticker, as_of)
        chain = await self.options.chain(ticker, as_of)
        ctx = await self._ctx(ticker, as_of, bars)
        return bars, chain, ctx

    async def _spot_at(self, ticker: str, as_of: date) -> float:
        bars = await self._bars(ticker, as_of)
        if bars.is_empty():
            return 0.0
        return float(bars["close"].tail(1).item())

    async def _bars(self, ticker: str, as_of: date) -> pl.DataFrame:
        start = as_of - timedelta(days=self.warmup_days * 2)  # extra padding for non-trading days
        cached = self.cache.get_bars("massive", ticker, start, as_of)
        if cached.height >= self.warmup_days:
            return cached.filter(pl.col("ts").dt.date() <= as_of)

        # Fetch + persist
        df = await self.equity.daily_bars(ticker, start, as_of)
        if not df.is_empty():
            self.cache.upsert_bars("massive", ticker, df)
        return df.filter(pl.col("ts").dt.date() <= as_of) if not df.is_empty() else df

    async def _ctx(self, ticker: str, as_of: date, bars: pl.DataFrame) -> dict:
        ctx: dict[str, Any] = {}
        # ADV from last 30 bars
        if bars.height >= 30:
            ctx["adv"] = float(bars["volume"].tail(30).mean() or 0.0)
        else:
            ctx["adv"] = float(bars["volume"].mean() or 0.0) if bars.height else 0.0

        # Realized vol → IV proxy if we don't have a real source
        if bars.height >= 21:
            close = bars["close"].to_numpy()[-21:]
            log_ret = np.diff(np.log(close))
            rv = float(np.std(log_ret) * np.sqrt(252))
        else:
            rv = 0.30

        # IV history → IV rank
        try:
            iv_hist = await self.options.iv_history(
                ticker, as_of - timedelta(days=365), as_of
            )
        except Exception:
            iv_hist = pl.DataFrame()

        if not iv_hist.is_empty() and "iv30" in iv_hist.columns:
            iv30 = float(iv_hist["iv30"].tail(1).item())
            iv_min = float(iv_hist["iv30"].min() or iv30)
            iv_max = float(iv_hist["iv30"].max() or iv30)
            if iv_max > iv_min:
                iv_rank = (iv30 - iv_min) / (iv_max - iv_min) * 100
            else:
                iv_rank = 50.0
            ctx["iv30"] = iv30
            ctx["iv_rank"] = iv_rank
        else:
            ctx["iv30"] = max(rv, 0.15)
            ctx["iv_rank"] = 50.0

        # Flow
        try:
            ctx["flow"] = await self.flow.flow_summary(ticker, as_of)
        except Exception:
            ctx["flow"] = None

        # Catalyst placeholders — wire to real calendar adapter when available
        ctx["next_earnings"] = None
        ctx["last_earnings_surprise"] = None
        ctx["peer_earnings"] = []
        ctx["macro_events"] = []
        ctx["company_events"] = []

        return ctx
