from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.models import CardAccount, CardCharge, CardSubscription, CreditCard
from backend.app.services.card_schedule import (
    cancel_subscription,
    confirm_charge,
    delete_subscription,
    ensure_charges,
    month_cutoff,
    resume_subscription,
)
from backend.app.services.settings_svc import ensure_defaults


def _session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def _card(
    session: Session,
    *,
    name: str = "信用卡1",
    alias: str | None = "流媒体专用",
    balance: str = "0",
    last4: str = "1234",
    balance_updated: bool = False,
    remind_days: int | None = None,
    account_name: str = "账户A",
) -> CreditCard:
    account = session.exec(select(CardAccount).where(CardAccount.name == account_name)).first()
    if account is None:
        account = CardAccount(name=account_name, issuer="招商银行")
        session.add(account)
        session.flush()
    card = CreditCard(
        card_account_id=account.id,
        name=name,
        alias=alias,
        brand="visa",
        last4=last4,
        currency="USD",
        balance=Decimal(balance),
        balance_updated_at=datetime.now() if balance_updated else None,
        remind_days=remind_days,
    )
    session.add(card)
    session.commit()
    session.refresh(card)
    return card


def _sub(
    session: Session,
    card: CreditCard,
    *,
    name: str = "Netflix",
    amount: str = "15.49",
    cycle: str = "monthly",
    next_charge: date | None = None,
    merchant: str | None = None,
    remind_days: int | None = None,
) -> CardSubscription:
    next_charge = next_charge or date.today() + timedelta(days=3)
    months = {"monthly": 1, "quarterly": 3, "yearly": 12}.get(cycle, 1)
    sub = CardSubscription(
        card_id=card.id,
        name=name,
        merchant=merchant,
        amount=Decimal(amount),
        currency="USD",
        billing_cycle=cycle,
        cycle_months=months,
        billing_start=next_charge - timedelta(days=30),
        next_charge=next_charge,
        remind_days=remind_days,
    )
    session.add(sub)
    session.commit()
    session.refresh(sub)
    return sub


def _charges(session: Session, sub_id: int) -> list[CardCharge]:
    rows = session.exec(
        select(CardCharge).where(CardCharge.subscription_id == sub_id)
    ).all()
    return sorted(rows, key=lambda r: r.planned_date)


def test_ensure_charges_generates_window_and_is_idempotent():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 11))
    today = date(2026, 12, 8)

    first = ensure_charges(session, today)
    rows = _charges(session, sub.id)
    assert first == len(rows) >= 2
    assert rows[0].planned_date == date(2026, 12, 11)
    assert all(row.status == "pending" for row in rows)
    assert all(row.card_id == card.id for row in rows)

    again = ensure_charges(session, today)
    assert again == 0
    assert len(_charges(session, sub.id)) == len(rows)


def test_month_end_dates_clamp_to_short_months():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 31))
    ensure_charges(session, date(2026, 12, 8))
    dates = [row.planned_date for row in _charges(session, sub.id)]
    assert date(2026, 12, 31) in dates
    assert date(2027, 1, 31) in dates


def test_paused_and_archived_are_skipped():
    session = _session()
    card = _card(session)
    paused = _sub(session, card, name="Paused")
    paused.status = "paused"
    session.add(paused)
    session.commit()
    assert ensure_charges(session, date.today()) == 0

    card.status = "archived"
    session.add(card)
    active = _sub(session, card, name="Active")
    session.commit()
    assert ensure_charges(session, date.today()) == 0
    assert _charges(session, active.id) == []


def test_confirm_paid_advances_subscription_without_touching_balance():
    session = _session()
    card = _card(session, balance="100", balance_updated=True)
    sub = _sub(session, card, next_charge=date(2026, 12, 11))
    today = date(2026, 12, 11)
    ensure_charges(session, today)
    charge = _charges(session, sub.id)[0]

    confirm_charge(session, charge, "paid", today=today)
    session.refresh(charge)
    session.refresh(sub)
    session.refresh(card)

    assert charge.status == "paid"
    assert charge.charged_date == today
    assert sub.next_charge == date(2027, 1, 11)
    assert card.balance == Decimal("100.0000")


def test_confirm_unpaid_and_skipped_also_advance_period():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 11))
    ensure_charges(session, date(2026, 12, 11))
    rows = _charges(session, sub.id)

    confirm_charge(session, rows[0], "unpaid", today=date(2026, 12, 11))
    session.refresh(sub)
    assert rows[0].status == "unpaid"
    assert rows[0].charged_date is None
    assert sub.next_charge == date(2027, 1, 11)

    confirm_charge(session, rows[1], "skipped", today=date(2027, 1, 11))
    session.refresh(sub)
    assert rows[1].status == "skipped"
    assert sub.next_charge == date(2027, 2, 11)


def test_confirm_twice_is_rejected():
    import pytest
    from fastapi import HTTPException

    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 11))
    ensure_charges(session, date(2026, 12, 11))
    charge = _charges(session, sub.id)[0]
    confirm_charge(session, charge, "paid", today=date(2026, 12, 11))
    with pytest.raises(HTTPException):
        confirm_charge(session, charge, "paid", today=date(2026, 12, 11))


def test_cancel_keeps_current_month_and_drops_later_plans():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 20))
    ensure_charges(session, date(2026, 12, 8))
    before = [row.planned_date for row in _charges(session, sub.id)]
    assert any(d.month == 12 for d in before)
    assert any(d > date(2026, 12, 31) for d in before)

    result = cancel_subscription(session, sub, date(2026, 12, 8))
    session.refresh(sub)
    left = [row.planned_date for row in _charges(session, sub.id)]

    assert sub.status == "cancelled"
    assert sub.cancelled_at == date(2026, 12, 8)
    assert result["cutoff"] == date(2026, 12, 31)
    assert result["kept"] == 1
    assert result["removed"] >= 1
    assert left == [date(2026, 12, 20)]
    assert ensure_charges(session, date(2027, 1, 8)) == 0


def test_cancel_preserves_paid_history():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 11, 20))
    ensure_charges(session, date(2026, 11, 8))
    paid = _charges(session, sub.id)[0]
    confirm_charge(session, paid, "paid", today=date(2026, 11, 20))

    cancel_subscription(session, sub, date(2026, 12, 8))
    rows = _charges(session, sub.id)
    assert any(row.status == "paid" and row.planned_date == date(2026, 11, 20) for row in rows)


def test_resume_recomputes_next_charge_and_regenerates():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 20))
    ensure_charges(session, date(2026, 12, 8))
    cancel_subscription(session, sub, date(2026, 12, 8))

    resume_subscription(session, sub, today=date(2027, 3, 5))
    session.refresh(sub)
    assert sub.status == "active"
    assert sub.cancelled_at is None
    assert sub.next_charge > date(2027, 3, 5)
    assert len(_charges(session, sub.id)) > 1


def test_delete_subscription_detaches_history_and_drops_pending():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, next_charge=date(2026, 12, 11))
    ensure_charges(session, date(2026, 12, 8))
    paid = _charges(session, sub.id)[0]
    confirm_charge(session, paid, "paid", today=date(2026, 12, 11))

    result = delete_subscription(session, sub)
    assert result["detached"] == 1
    assert result["removed"] >= 1
    left = session.exec(select(CardCharge)).all()
    assert len(left) == 1
    assert left[0].subscription_id is None
    assert left[0].card_id == card.id


def test_month_cutoff_is_last_day():
    assert month_cutoff(date(2026, 2, 3)) == date(2026, 2, 28)
    assert month_cutoff(date(2026, 12, 31)) == date(2026, 12, 31)
