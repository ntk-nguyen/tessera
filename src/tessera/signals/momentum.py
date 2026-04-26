"""Momentum signal: RSI(14) + ADX(14) + MA stack + MACD histogram trend.

Hard floor: price must be on the right side of 21 EMA. If not, score = 0
regardless of the rest, and direction is flipped to whichever side dominates.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import polars as pl

from tessera.signals.base import Signal, SignalResult


class MomentumSignal(Signal):
    name = "momentum"

    def __init__(
        self,
        rsi_target: tuple[float, float] = (55.0, 72.0),
        adx_min: float = 22.0,
        macd_rising_min: int = 3,
    ):
        self.rsi_target = rsi_target
        self.adx_min = adx_min
        self.macd_rising_min = macd_rising_min

    async def score(
        self, ticker: str, as_of: date, bars: pl.DataFrame, ctx: dict[str, Any]
    ) -> SignalResult:
        if bars.height < 60:
            return SignalResult(self.name, 0.0, notes="insufficient bars").clamped()

        close = bars["close"].to_numpy()
        high = bars["high"].to_numpy()
        low = bars["low"].to_numpy()

        rsi = _rsi(close, 14)[-1]
        adx = _adx(high, low, close, 14)[-1]
        ema8 = _ema(close, 8)[-1]
        ema21 = _ema(close, 21)[-1]
        sma50 = float(np.mean(close[-50:]))
        macd_hist = _macd_hist(close)
        last_price = float(close[-1])

        # Direction: strict MA stack first; otherwise from RSI + MACD thesis.
        # We deliberately do NOT use price-vs-EMA21 to set direction here —
        # that would make the EMA21 floor below trivially true.
        bullish_stack = last_price > ema8 > ema21 > sma50
        bearish_stack = last_price < ema8 < ema21 < sma50
        if bullish_stack:
            direction = 1
        elif bearish_stack:
            direction = -1
        elif rsi > 55 or macd_hist[-1] > 0:
            direction = 1
        elif rsi < 45 or macd_hist[-1] < 0:
            direction = -1
        else:
            direction = 0

        # Hard floor: wrong side of 21 EMA = no trade
        on_right_side = (
            (direction == 1 and last_price > ema21)
            or (direction == -1 and last_price < ema21)
        )
        if not on_right_side:
            return SignalResult(
                self.name,
                0.0,
                direction=direction,
                passed_floor=False,
                notes=f"price {last_price:.2f} on wrong side of EMA21 {ema21:.2f}",
                components={"rsi": rsi, "adx": adx, "ema21": ema21},
            ).clamped()

        # RSI score: peak inside band, decays linearly to 0 at 30/85
        rsi_score = _band_score(rsi, self.rsi_target, lo_floor=30.0, hi_floor=85.0)
        adx_score = _ramp_score(adx, low=self.adx_min, high=40.0)
        stack_score = 100.0 if (bullish_stack or bearish_stack) else 40.0

        rising = _count_rising(macd_hist[-5:])
        macd_score = min(100.0, 25.0 * rising) if direction == 1 else (
            min(100.0, 25.0 * _count_rising(-macd_hist[-5:])) if direction == -1 else 0.0
        )

        score = (
            0.30 * rsi_score
            + 0.25 * adx_score
            + 0.25 * stack_score
            + 0.20 * macd_score
        )

        return SignalResult(
            name=self.name,
            score=score,
            direction=direction,
            components={
                "rsi": float(rsi),
                "adx": float(adx),
                "ema8": float(ema8),
                "ema21": float(ema21),
                "sma50": float(sma50),
                "macd_hist": float(macd_hist[-1]),
                "rsi_score": rsi_score,
                "adx_score": adx_score,
                "stack_score": stack_score,
                "macd_score": macd_score,
            },
        ).clamped()


# --- Indicator math (vectorized; no pandas-ta runtime dep for the core) ----


def _ema(x: np.ndarray, period: int) -> np.ndarray:
    alpha = 2.0 / (period + 1.0)
    out = np.empty_like(x, dtype=np.float64)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = alpha * x[i] + (1 - alpha) * out[i - 1]
    return out


def _rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    diff = np.diff(close, prepend=close[0])
    up = np.where(diff > 0, diff, 0.0)
    down = np.where(diff < 0, -diff, 0.0)
    roll_up = _wilder(up, period)
    roll_dn = _wilder(down, period)
    rs = np.where(roll_dn == 0, 100.0, roll_up / np.where(roll_dn == 0, 1e-9, roll_dn))
    return 100.0 - (100.0 / (1.0 + rs))


def _wilder(x: np.ndarray, period: int) -> np.ndarray:
    out = np.zeros_like(x, dtype=np.float64)
    if len(x) < period:
        return out
    out[period - 1] = float(np.mean(x[:period]))
    for i in range(period, len(x)):
        out[i] = (out[i - 1] * (period - 1) + x[i]) / period
    return out


def _adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    if n < period + 1:
        return np.zeros(n)
    up_move = high[1:] - high[:-1]
    down_move = low[:-1] - low[1:]
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = np.maximum.reduce(
        [
            high[1:] - low[1:],
            np.abs(high[1:] - close[:-1]),
            np.abs(low[1:] - close[:-1]),
        ]
    )
    atr = _wilder(tr, period)
    plus_di = 100 * _wilder(plus_dm, period) / np.where(atr == 0, 1e-9, atr)
    minus_di = 100 * _wilder(minus_dm, period) / np.where(atr == 0, 1e-9, atr)
    dx = 100 * np.abs(plus_di - minus_di) / np.where((plus_di + minus_di) == 0, 1e-9, plus_di + minus_di)
    adx = _wilder(dx, period)
    # Pad to original length
    return np.concatenate([[0.0], adx])


def _macd_hist(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9) -> np.ndarray:
    macd = _ema(close, fast) - _ema(close, slow)
    sig = _ema(macd, signal)
    return macd - sig


def _band_score(x: float, band: tuple[float, float], lo_floor: float, hi_floor: float) -> float:
    lo, hi = band
    if lo <= x <= hi:
        return 100.0
    if x < lo:
        if x <= lo_floor:
            return 0.0
        return 100.0 * (x - lo_floor) / (lo - lo_floor)
    if x >= hi_floor:
        return 0.0
    return 100.0 * (hi_floor - x) / (hi_floor - hi)


def _ramp_score(x: float, low: float, high: float) -> float:
    if x <= low:
        return 0.0
    if x >= high:
        return 100.0
    return 100.0 * (x - low) / (high - low)


def _count_rising(arr: np.ndarray) -> int:
    return int(np.sum(np.diff(arr) > 0))
