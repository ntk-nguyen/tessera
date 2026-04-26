"""TTM Squeeze (John Carter): Bollinger Bands inside Keltner Channels.

This is the timing signal — momentum says where, squeeze says when.
Sweet spot: squeeze ON for 6+ sessions, RELEASED in last 1-3 sessions,
momentum oscillator confirming direction.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import polars as pl

from tessera.signals.base import Signal, SignalResult


class SqueezeSignal(Signal):
    name = "squeeze"

    def __init__(
        self,
        bb_period: int = 20,
        bb_mult: float = 2.0,
        kc_period: int = 20,
        kc_mult: float = 1.5,
        min_squeeze_length: int = 6,
        max_release_age: int = 3,
    ):
        self.bb_period = bb_period
        self.bb_mult = bb_mult
        self.kc_period = kc_period
        self.kc_mult = kc_mult
        self.min_squeeze_length = min_squeeze_length
        self.max_release_age = max_release_age

    async def score(
        self, ticker: str, as_of: date, bars: pl.DataFrame, ctx: dict[str, Any]
    ) -> SignalResult:
        if bars.height < max(self.bb_period, self.kc_period) + 5:
            return SignalResult(self.name, 0.0, notes="insufficient bars").clamped()

        close = bars["close"].to_numpy()
        high = bars["high"].to_numpy()
        low = bars["low"].to_numpy()

        # Bollinger
        sma = _rolling_mean(close, self.bb_period)
        std = _rolling_std(close, self.bb_period)
        bb_up = sma + self.bb_mult * std
        bb_dn = sma - self.bb_mult * std

        # Keltner: SMA ± mult * ATR
        atr = _atr(high, low, close, self.kc_period)
        kc_up = sma + self.kc_mult * atr
        kc_dn = sma - self.kc_mult * atr

        squeeze_on = (bb_up < kc_up) & (bb_dn > kc_dn)

        # Carter's momentum oscillator: linreg of close - midpoint over period
        midpoint = (
            np.maximum.accumulate(high[-self.bb_period :])
            + np.minimum.accumulate(low[-self.bb_period :])
        ) / 2 if self.bb_period <= len(close) else np.zeros(0)
        mom_osc = _linreg_slope_series(close, self.bb_period)

        # Find length of current squeeze + age since release
        squeeze_len_now = _trailing_run(squeeze_on)
        release_age = _release_age(squeeze_on)

        # Direction from oscillator
        last_osc = float(mom_osc[-1]) if len(mom_osc) else 0.0
        direction = 1 if last_osc > 0 else -1 if last_osc < 0 else 0

        # Score components
        if squeeze_on[-1]:
            # Coiled: building energy. Reward longer compressions, but no fire yet.
            # Cap the "still on" score below release scores so the engine prefers a fired setup.
            length_score = min(100.0, 12.0 * squeeze_len_now)
            release_score = 30.0  # waiting room
            score = 0.5 * length_score + 0.5 * release_score
            notes = f"squeeze ON for {squeeze_len_now} sessions"
        elif release_age is not None and release_age <= self.max_release_age:
            # Just fired — best regime
            recent_squeeze_len = _last_squeeze_length(squeeze_on)
            length_score = min(100.0, 12.0 * recent_squeeze_len)
            recency_score = 100.0 - (release_age - 1) * 30.0
            osc_score = min(100.0, abs(last_osc) * 50.0) if direction != 0 else 30.0
            score = 0.35 * length_score + 0.35 * recency_score + 0.30 * osc_score
            if recent_squeeze_len < self.min_squeeze_length:
                score *= 0.6  # short squeeze = weaker setup
            notes = f"released {release_age}d ago after {recent_squeeze_len} sessions"
        else:
            # Not in a squeeze regime, fire long past
            score = 10.0
            notes = "no recent squeeze"

        return SignalResult(
            name=self.name,
            score=score,
            direction=direction,
            components={
                "squeeze_on_now": float(squeeze_on[-1]),
                "squeeze_length_now": float(squeeze_len_now),
                "release_age": float(release_age if release_age is not None else -1),
                "mom_osc": last_osc,
                "bb_up": float(bb_up[-1]),
                "bb_dn": float(bb_dn[-1]),
                "kc_up": float(kc_up[-1]),
                "kc_dn": float(kc_dn[-1]),
            },
            notes=notes,
        ).clamped()


def _rolling_mean(x: np.ndarray, window: int) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=np.float64)
    if len(x) < window:
        return out
    cumsum = np.cumsum(x, dtype=np.float64)
    out[window - 1 :] = (cumsum[window - 1 :] - np.concatenate([[0], cumsum[:-window]])) / window
    return out


def _rolling_std(x: np.ndarray, window: int) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=np.float64)
    for i in range(window - 1, len(x)):
        out[i] = float(np.std(x[i - window + 1 : i + 1], ddof=0))
    return out


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
    tr = np.maximum.reduce(
        [
            high - low,
            np.abs(high - np.concatenate([[close[0]], close[:-1]])),
            np.abs(low - np.concatenate([[close[0]], close[:-1]])),
        ]
    )
    out = np.full_like(close, np.nan, dtype=np.float64)
    if len(tr) < period:
        return out
    out[period - 1] = float(np.mean(tr[:period]))
    for i in range(period, len(tr)):
        out[i] = (out[i - 1] * (period - 1) + tr[i]) / period
    return out


def _linreg_slope_series(close: np.ndarray, period: int) -> np.ndarray:
    """Carter-ish momentum oscillator: per-bar slope of close vs index over period."""
    out = np.zeros_like(close, dtype=np.float64)
    if len(close) < period:
        return out
    x = np.arange(period, dtype=np.float64)
    x_mean = x.mean()
    x_var = float(np.sum((x - x_mean) ** 2))
    for i in range(period - 1, len(close)):
        y = close[i - period + 1 : i + 1]
        y_mean = y.mean()
        slope = float(np.sum((x - x_mean) * (y - y_mean)) / x_var)
        out[i] = slope
    return out


def _trailing_run(mask: np.ndarray) -> int:
    """Length of trailing True run."""
    if len(mask) == 0 or not mask[-1]:
        return 0
    n = 0
    for v in mask[::-1]:
        if v:
            n += 1
        else:
            break
    return n


def _release_age(mask: np.ndarray) -> int | None:
    """Sessions since the last True in mask; None if currently True or never True."""
    if len(mask) == 0 or mask[-1]:
        return None
    for i, v in enumerate(mask[::-1]):
        if v:
            return i
    return None


def _last_squeeze_length(mask: np.ndarray) -> int:
    """Length of the most recent True run (looking back from the most recent True)."""
    if len(mask) == 0:
        return 0
    # Find most recent True
    idx = None
    for i in range(len(mask) - 1, -1, -1):
        if mask[i]:
            idx = i
            break
    if idx is None:
        return 0
    n = 0
    while idx >= 0 and mask[idx]:
        n += 1
        idx -= 1
    return n
