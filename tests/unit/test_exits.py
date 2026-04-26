from datetime import date, timedelta

from tessera.risk.exits import ExitReason, evaluate_exit


def test_profit_target_fires():
    out = evaluate_exit(
        as_of=date(2024, 5, 10),
        entry_premium=2.00,
        current_premium=2.85,
        entry_date=date(2024, 5, 1),
        expiry=date(2024, 6, 21),
        direction=1,
    )
    assert out.exit
    assert out.reason == ExitReason.PROFIT_TARGET


def test_hard_stop_fires():
    out = evaluate_exit(
        as_of=date(2024, 5, 10),
        entry_premium=2.00,
        current_premium=1.10,  # -45%
        entry_date=date(2024, 5, 1),
        expiry=date(2024, 6, 21),
        direction=1,
    )
    assert out.exit
    assert out.reason == ExitReason.HARD_STOP


def test_invalidation_fires():
    out = evaluate_exit(
        as_of=date(2024, 5, 10),
        entry_premium=2.00,
        current_premium=1.80,
        entry_date=date(2024, 5, 1),
        expiry=date(2024, 6, 21),
        underlying_price=98.0,
        invalidation_price=99.0,
        direction=1,
    )
    assert out.exit
    assert out.reason == ExitReason.INVALIDATION


def test_catalyst_exit_fires_one_day_before():
    out = evaluate_exit(
        as_of=date(2024, 5, 9),
        entry_premium=2.00,
        current_premium=2.10,
        entry_date=date(2024, 5, 1),
        expiry=date(2024, 6, 21),
        next_catalyst=date(2024, 5, 10),
        direction=1,
    )
    assert out.exit
    assert out.reason == ExitReason.CATALYST_EXIT


def test_no_exit_when_holding():
    out = evaluate_exit(
        as_of=date(2024, 5, 5),
        entry_premium=2.00,
        current_premium=2.05,
        entry_date=date(2024, 5, 1),
        expiry=date(2024, 6, 21),
        direction=1,
    )
    assert not out.exit
