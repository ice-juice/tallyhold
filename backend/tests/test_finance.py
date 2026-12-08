from datetime import date
from decimal import Decimal

from backend.app.services.finance import (
    add_cycles,
    add_months,
    iter_forecast_dates,
    monthly_amount,
    to_base,
)


def test_month_end_jan31_to_feb():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)


def test_month_end_jan31_plus_two_months():
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)


def test_oct31_to_nov30():
    assert add_months(date(2026, 10, 31), 1) == date(2026, 11, 30)


def test_mid_month_keeps_day():
    assert add_months(date(2026, 10, 15), 1) == date(2026, 11, 15)


def test_multi_cycle_renewal_date():
    assert add_cycles(date(2026, 10, 20), 1, 3) == date(2027, 1, 20)
    assert add_cycles(date(2026, 1, 31), 1, 2) == date(2026, 3, 31)
    assert add_cycles(date(2026, 10, 31), 3, 2) == date(2027, 4, 30)


def test_quarterly_to_monthly():
    assert monthly_amount(Decimal("30"), 3) == Decimal("10.00")
    assert monthly_amount(Decimal("120"), 12) == Decimal("10.00")
    assert monthly_amount(Decimal("40"), 1) == Decimal("40.00")


def test_to_base_uses_rate():
    rates = {"USD": 1, "CNY": 0.14}
    assert to_base(Decimal("10"), "CNY", rates, "USD") == Decimal("1.40")
    assert to_base(Decimal("10"), "USD", rates, "USD") == Decimal("10.00")


def test_stop_policy_not_in_forecast():
    dates = iter_forecast_dates(
        date(2026, 10, 1),
        1,
        "stop",
        date(2026, 9, 28),
        date(2027, 9, 28),
    )
    assert dates == []


def test_weekly_forecast_crosses_month():
    dates = iter_forecast_dates(
        date(2026, 1, 28),
        1,
        "manual",
        date(2026, 1, 1),
        date(2026, 2, 20),
        billing_cycle="weekly",
    )
    assert date(2026, 1, 28) in dates
    assert date(2026, 2, 4) in dates
    assert date(2026, 2, 11) in dates
    assert date(2026, 2, 18) in dates


def test_manual_policy_forecast_includes_cycles():
    dates = iter_forecast_dates(
        date(2026, 10, 31),
        3,
        "manual",
        date(2026, 9, 28),
        date(2027, 9, 28),
    )
    assert date(2026, 10, 31) in dates
    assert date(2027, 1, 31) in dates
    assert date(2027, 4, 30) in dates
