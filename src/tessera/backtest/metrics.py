"""Distribution metrics — not just averages, the tails matter most.

Failure conditions from CLAUDE.md:
  - OOS win rate < 70%
  - OOS expectancy < +10%
  - >8% of losers are -90% or worse
  - Strategy works only in one regime (test multiple years separately)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np


@dataclass(slots=True)
class Metrics:
    n_trades: int
    win_rate: float
    avg_winner: float
    avg_loser: float
    median_trade: float
    expectancy: float
    p05: float
    p95: float
    max_drawdown_pct: float
    max_consecutive_losses: int
    sharpe: float
    sortino: float
    pct_catastrophic_losers: float  # losses worse than -90% as fraction of all trades
    win_rate_ci_low: float
    win_rate_ci_high: float


def compute_metrics(returns: Iterable[float]) -> Metrics:
    arr = np.array(list(returns), dtype=np.float64)
    n = arr.size
    if n == 0:
        return Metrics(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    wins = arr[arr > 0]
    losers = arr[arr <= 0]
    win_rate = len(wins) / n
    avg_winner = float(wins.mean()) if wins.size else 0.0
    avg_loser = float(losers.mean()) if losers.size else 0.0
    median = float(np.median(arr))
    expectancy = float(arr.mean())
    p05 = float(np.percentile(arr, 5))
    p95 = float(np.percentile(arr, 95))

    # Equity curve, multiplicative compounding
    equity = np.cumprod(1.0 + arr)
    peak = np.maximum.accumulate(equity)
    drawdown = (equity - peak) / peak
    max_dd = float(drawdown.min()) if len(drawdown) else 0.0

    # Consecutive losers
    streak = 0
    longest = 0
    for r in arr:
        if r <= 0:
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0

    # Sharpe / Sortino on per-trade returns, annualized assuming ~250 trade slots
    mu = float(arr.mean())
    sd = float(arr.std(ddof=1)) if n > 1 else 0.0
    downside = arr[arr < 0]
    sd_down = float(downside.std(ddof=1)) if downside.size > 1 else 0.0
    sharpe = (mu / sd * np.sqrt(250)) if sd > 0 else 0.0
    sortino = (mu / sd_down * np.sqrt(250)) if sd_down > 0 else 0.0

    catastrophic = float(np.sum(arr <= -0.90)) / n

    # Wilson CI for win rate (95%)
    if n > 0:
        p = win_rate
        z = 1.96
        denom = 1 + z * z / n
        center = (p + z * z / (2 * n)) / denom
        half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
        ci_lo, ci_hi = float(center - half), float(center + half)
    else:
        ci_lo = ci_hi = 0.0

    return Metrics(
        n_trades=n,
        win_rate=win_rate,
        avg_winner=avg_winner,
        avg_loser=avg_loser,
        median_trade=median,
        expectancy=expectancy,
        p05=p05,
        p95=p95,
        max_drawdown_pct=max_dd,
        max_consecutive_losses=longest,
        sharpe=sharpe,
        sortino=sortino,
        pct_catastrophic_losers=catastrophic,
        win_rate_ci_low=ci_lo,
        win_rate_ci_high=ci_hi,
    )
