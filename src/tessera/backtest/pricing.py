"""Black-Scholes pricing + Greeks.

Used by the synthetic options adapter and by the backtest engine when it
needs to mark options through time (e.g. between chain snapshots).
"""
from __future__ import annotations

import math
from typing import Literal

from scipy.stats import norm


def bs_price(S: float, K: float, T: float, r: float, sigma: float, opt: Literal["call", "put"]) -> float:
    if T <= 0 or sigma <= 0:
        # Intrinsic only
        if opt == "call":
            return max(S - K, 0.0)
        return max(K - S, 0.0)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if opt == "call":
        return S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
    return K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)


def bs_greeks(S: float, K: float, T: float, r: float, sigma: float, opt: Literal["call", "put"]) -> dict[str, float]:
    if T <= 0 or sigma <= 0:
        return {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    sqrtT = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrtT)
    d2 = d1 - sigma * sqrtT
    pdf = norm.pdf(d1)
    delta = norm.cdf(d1) if opt == "call" else norm.cdf(d1) - 1.0
    gamma = pdf / (S * sigma * sqrtT)
    vega = S * pdf * sqrtT / 100.0
    if opt == "call":
        theta = (-S * pdf * sigma / (2 * sqrtT) - r * K * math.exp(-r * T) * norm.cdf(d2)) / 365.0
    else:
        theta = (-S * pdf * sigma / (2 * sqrtT) + r * K * math.exp(-r * T) * norm.cdf(-d2)) / 365.0
    return {"delta": delta, "gamma": gamma, "theta": theta, "vega": vega}
