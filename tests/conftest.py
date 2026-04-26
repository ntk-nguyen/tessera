"""Shared fixtures.

Generates synthetic OHLCV bars for signal testing — deterministic, repeatable.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import polars as pl
import pytest


def make_bars(
    n: int = 120,
    start_price: float = 100.0,
    drift: float = 0.0005,
    vol: float = 0.015,
    seed: int = 42,
) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    rets = rng.normal(drift, vol, size=n)
    closes = start_price * np.exp(np.cumsum(rets))
    highs = closes * (1 + np.abs(rng.normal(0, 0.005, n)))
    lows = closes * (1 - np.abs(rng.normal(0, 0.005, n)))
    opens = np.concatenate([[start_price], closes[:-1]])
    volumes = rng.uniform(8e6, 12e6, n)
    base = datetime(2024, 1, 2)
    return pl.DataFrame(
        {
            "ts": [base + timedelta(days=i) for i in range(n)],
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


def make_squeeze_bars(n: int = 120) -> pl.DataFrame:
    """Bars with an explicit volatility squeeze in the middle, then release.

    First 40 bars: regular vol. Next 30 bars: tight vol (squeeze). Last bars: breakout.
    """
    rng = np.random.default_rng(7)
    parts = [
        rng.normal(0.0, 0.014, 40),
        rng.normal(0.0, 0.003, 30),  # squeeze
        rng.normal(0.003, 0.018, n - 70),  # breakout up
    ]
    rets = np.concatenate(parts)
    closes = 100 * np.exp(np.cumsum(rets))
    highs = closes * (1 + np.abs(rng.normal(0, 0.004, n)))
    lows = closes * (1 - np.abs(rng.normal(0, 0.004, n)))
    opens = np.concatenate([[100.0], closes[:-1]])
    volumes = rng.uniform(8e6, 12e6, n)
    base = datetime(2024, 1, 2)
    return pl.DataFrame(
        {
            "ts": [base + timedelta(days=i) for i in range(n)],
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }
    )


@pytest.fixture
def trending_bars():
    return make_bars(drift=0.002, vol=0.012)


@pytest.fixture
def flat_bars():
    return make_bars(drift=0.0, vol=0.005)


@pytest.fixture
def squeeze_bars():
    return make_squeeze_bars()
