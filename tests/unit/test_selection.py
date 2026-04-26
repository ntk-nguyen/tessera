from datetime import date, timedelta

from tessera.data.adapters.base import OptionContract
from tessera.scoring.composite import Conviction
from tessera.selection.dte import pick_expiry
from tessera.selection.strike import pick_strike


def _exp(year, month, day):
    return date(year, month, day)


def test_dte_picks_after_catalyst():
    as_of = date(2024, 5, 1)
    cat = date(2024, 5, 10)
    expiries = [_exp(2024, 5, 17), _exp(2024, 6, 21), _exp(2024, 7, 19)]
    pick = pick_expiry(
        as_of=as_of, available_expiries=expiries, next_catalyst=cat,
        squeeze_just_released=False, tier=Conviction.A_TIER,
    )
    assert pick == _exp(2024, 5, 17)  # cat + 7 = May 17


def test_dte_squeeze_release_30_45():
    as_of = date(2024, 5, 1)
    expiries = [_exp(2024, 5, 17), _exp(2024, 6, 7), _exp(2024, 6, 21)]
    pick = pick_expiry(
        as_of=as_of, available_expiries=expiries, next_catalyst=None,
        squeeze_just_released=True, tier=Conviction.A_TIER,
    )
    dte = (pick - as_of).days
    assert 30 <= dte <= 45


def test_dte_b_tier_buys_more_time():
    as_of = date(2024, 5, 1)
    expiries = [
        _exp(2024, 5, 17), _exp(2024, 6, 21), _exp(2024, 7, 19), _exp(2024, 8, 16),
    ]
    pick = pick_expiry(
        as_of=as_of, available_expiries=expiries, next_catalyst=None,
        squeeze_just_released=False, tier=Conviction.B_TIER,
    )
    dte = (pick - as_of).days
    assert 60 <= dte <= 90


def _contract(strike, opt, delta, oi=2000, vol=1500):
    return OptionContract(
        symbol="X", underlying="X", expiry=date(2024, 6, 21),
        strike=strike, option_type=opt, bid=1.0, ask=1.10, last=1.05,
        volume=vol, open_interest=oi, iv=0.30,
        delta=delta, gamma=0.01, theta=-0.05, vega=0.10,
    )


def test_strike_a_tier_picks_high_delta_band():
    chain = [
        _contract(95, "call", 0.65),
        _contract(100, "call", 0.50),
        _contract(105, "call", 0.40),
        _contract(110, "call", 0.30),
        _contract(115, "call", 0.20),
    ]
    pick = pick_strike(chain=chain, direction=1, tier=Conviction.A_TIER, as_of=date(2024, 5, 1))
    assert pick is not None
    assert 0.40 <= abs(pick.delta) <= 0.50


def test_strike_b_tier_picks_lower_delta_band():
    chain = [
        _contract(100, "call", 0.50),
        _contract(105, "call", 0.40),
        _contract(110, "call", 0.30),
        _contract(115, "call", 0.20),
    ]
    pick = pick_strike(chain=chain, direction=1, tier=Conviction.B_TIER, as_of=date(2024, 5, 1))
    assert pick is not None
    assert 0.30 <= abs(pick.delta) <= 0.40


def test_strike_skips_low_oi():
    chain = [
        _contract(100, "call", 0.45, oi=500),  # below OI gate
        _contract(105, "call", 0.40, oi=2000),
    ]
    pick = pick_strike(chain=chain, direction=1, tier=Conviction.A_TIER, as_of=date(2024, 5, 1))
    assert pick is not None
    assert pick.strike == 105
