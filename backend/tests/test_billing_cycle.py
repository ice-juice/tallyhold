from datetime import date
from decimal import Decimal

from sqlmodel import select

from backend.app.models import Asset, Bill
from backend.app.schemas import PaymentIn
from backend.app.services.billing import (
    add_billing_cycles,
    map_cycle_months,
    monthly_amount_for_cycle,
    prepare_asset_payload,
)
from backend.app.services.payment import create_payment
from backend.app.services.renewal import renew_asset
from backend.tests.test_payment import _account, _session
from backend.tests.test_renewal import _asset


def test_map_cycle_months_exact_and_nearest():
    assert map_cycle_months(1) == "monthly"
    assert map_cycle_months(3) == "quarterly"
    assert map_cycle_months(12) == "yearly"
    assert map_cycle_months(2) == "monthly"
    assert map_cycle_months(6) == "quarterly"
    assert map_cycle_months(9) == "yearly"


def test_weekly_advances_by_days_and_crosses_month():
    assert add_billing_cycles(date(2026, 1, 28), "weekly", 1) == date(2026, 2, 4)
    assert add_billing_cycles(date(2026, 1, 28), "weekly", 2) == date(2026, 2, 11)


def test_calendar_cycles_use_natural_months():
    assert add_billing_cycles(date(2026, 1, 31), "monthly", 1) == date(2026, 2, 28)
    assert add_billing_cycles(date(2026, 10, 31), "quarterly", 1) == date(2027, 1, 31)
    assert add_billing_cycles(date(2026, 2, 28), "yearly", 1) == date(2027, 2, 28)


def test_weekly_monthly_amount_uses_weeks_not_zero_months():
    assert monthly_amount_for_cycle(Decimal("7"), "weekly") == Decimal("30.33")
    assert monthly_amount_for_cycle(Decimal("30"), "quarterly") == Decimal("10.00")


def test_prepare_payload_computes_first_due():
    data = prepare_asset_payload(
        {
            "billing_cycle": "weekly",
            "billing_start": date(2026, 1, 28),
        }
    )
    assert data["next_renewal"] == date(2026, 2, 4)
    assert data["cycle_months"] == 1


def test_each_cycle_from_new_order_then_renewal():
    cases = [
        ("weekly", date(2026, 1, 28), date(2026, 2, 4), date(2026, 2, 11)),
        ("monthly", date(2026, 1, 15), date(2026, 2, 15), date(2026, 3, 15)),
        ("quarterly", date(2026, 1, 31), date(2026, 4, 30), date(2026, 7, 31)),
        ("yearly", date(2025, 3, 1), date(2026, 3, 1), date(2027, 3, 1)),
    ]
    for cycle, start, first_due, after_renew in cases:
        session = _session()
        account, asset = _account(session)
        asset.billing_cycle = cycle
        asset.billing_start = None
        asset.next_renewal = start
        session.add(asset)
        session.commit()
        create_payment(
            session,
            PaymentIn(
                kind="new_order",
                account_id=account.id,
                asset_id=asset.id,
                amount=Decimal("10"),
                paid_date=start,
            ),
        )
        session.refresh(asset)
        assert asset.billing_start == start
        assert asset.next_renewal == first_due, cycle
        create_payment(
            session,
            PaymentIn(
                kind="renewal",
                account_id=account.id,
                asset_id=asset.id,
                amount=Decimal("10"),
                paid_date=first_due,
                apply_renew=True,
            ),
        )
        session.refresh(asset)
        assert asset.next_renewal == after_renew, cycle


def test_multi_cycle_renewal_and_weekly_cross_month():
    session = _session()
    asset = _asset(
        session,
        billing_cycle="weekly",
        cycle_months=1,
        next_renewal=date(2026, 1, 28),
        price=Decimal("7"),
        pay_method="external",
    )
    result = renew_asset(session, asset, cycles=3, pay_method="external")
    assert result["ok"] is True
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 2, 18)


def test_renewal_without_apply_renew_keeps_due_date():
    session = _session()
    account, asset = _account(session)
    asset.billing_cycle = "monthly"
    asset.next_renewal = date(2026, 10, 1)
    session.add(asset)
    session.commit()
    create_payment(
        session,
        PaymentIn(
            kind="renewal",
            account_id=account.id,
            asset_id=asset.id,
            amount=Decimal("30"),
            paid_date=date(2026, 10, 1),
            apply_renew=False,
            create_bill=True,
        ),
    )
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 10, 1)


def test_renewal_apply_extends_monthly_by_exactly_one_cycle():
    session = _session()
    account, asset = _account(session)
    asset.billing_cycle = "monthly"
    asset.cycle_months = 1
    asset.billing_start = date(2026, 9, 20)
    asset.next_renewal = date(2026, 10, 20)
    session.add(asset)
    session.commit()
    create_payment(
        session,
        PaymentIn(
            kind="renewal",
            asset_id=asset.id,
            amount=Decimal("10"),
            paid_date=date(2026, 10, 10),
            apply_renew=True,
            cycles=1,
            create_bill=True,
        ),
    )
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 20)
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1


def test_asset_model_without_billing_cycle_uses_cycle_months():
    session = _session()
    asset = Asset(
        account_id=_account(session)[0].id,
        type="vps",
        nickname="旧数据",
        price=Decimal("30"),
        currency="USD",
        cycle_months=3,
        next_renewal=date(2026, 10, 31),
        status="active",
    )
    session.add(asset)
    session.commit()
    session.refresh(asset)
    renew_asset(session, asset, cycles=1, pay_method="external")
    session.refresh(asset)
    assert asset.next_renewal == date(2027, 1, 31)
