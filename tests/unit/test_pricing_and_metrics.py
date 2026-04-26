from tessera.backtest.metrics import compute_metrics
from tessera.backtest.pricing import bs_greeks, bs_price


def test_bs_call_atm_positive():
    p = bs_price(100, 100, 30 / 365, 0.045, 0.30, "call")
    assert p > 0
    g = bs_greeks(100, 100, 30 / 365, 0.045, 0.30, "call")
    assert 0.4 < g["delta"] < 0.6


def test_bs_put_call_parity_approx():
    S, K, T, r, sigma = 100, 100, 60 / 365, 0.045, 0.30
    c = bs_price(S, K, T, r, sigma, "call")
    p = bs_price(S, K, T, r, sigma, "put")
    # C - P = S - K e^{-rT}
    import math
    rhs = S - K * math.exp(-r * T)
    assert abs((c - p) - rhs) < 0.01


def test_metrics_basic_distribution():
    rets = [0.4, 0.4, 0.4, 0.4, -0.4, -0.4, 0.4, 0.4]
    m = compute_metrics(rets)
    assert m.n_trades == 8
    assert m.win_rate == 0.75
    assert m.expectancy > 0


def test_metrics_catastrophic_flag():
    rets = [0.3, 0.3, -0.95, 0.3, 0.3, -0.95, 0.3]
    m = compute_metrics(rets)
    assert m.pct_catastrophic_losers > 0
