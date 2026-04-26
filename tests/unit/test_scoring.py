from tessera.scoring.composite import Conviction, score_setup
from tessera.scoring.gates import evaluate_gates
from tessera.signals.base import SignalResult
from datetime import date


def _all(scores: dict[str, tuple[float, int]]) -> dict[str, SignalResult]:
    return {
        name: SignalResult(name, sc, direction=d)
        for name, (sc, d) in scores.items()
    }


def test_a_tier_when_all_signals_strong():
    sigs = _all({
        "momentum": (90, 1),
        "squeeze": (85, 1),
        "flow": (80, 1),
        "iv_edge": (70, 0),
        "catalyst": (75, 1),
    })
    out = score_setup(sigs)
    assert out.tier == Conviction.A_TIER
    assert out.direction == 1


def test_b_tier_mid_range():
    sigs = _all({
        "momentum": (70, 1),
        "squeeze": (70, 1),
        "flow": (65, 0),
        "iv_edge": (65, 0),
        "catalyst": (65, 0),
    })
    out = score_setup(sigs)
    assert out.tier in (Conviction.B_TIER, Conviction.A_TIER)


def test_momentum_floor_zeroes_out():
    sigs = _all({
        "momentum": (0, 0),
        "squeeze": (95, 1),
        "flow": (95, 1),
        "iv_edge": (95, 0),
        "catalyst": (95, 0),
    })
    sigs["momentum"].passed_floor = False
    out = score_setup(sigs)
    assert out.tier == Conviction.REJECT
    assert out.score == 0.0


def test_gates_reject_low_adv():
    res = evaluate_gates(
        ticker="X",
        as_of=date(2024, 5, 1),
        adv=1_000_000,  # < 5M
        iv_rank=40.0,
        chosen_contract=None,
        next_earnings=None,
        expiry=None,
    )
    assert not res.passed
    assert any("adv" in f for f in res.failures)


def test_gates_reject_iv_extremes():
    res = evaluate_gates(
        ticker="X",
        as_of=date(2024, 5, 1),
        adv=10_000_000,
        iv_rank=95.0,
        chosen_contract=None,
        next_earnings=None,
        expiry=None,
    )
    assert not res.passed
    assert any("iv_rank" in f for f in res.failures)
