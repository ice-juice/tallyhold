from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.models import Account, Asset, BalanceTxn, Bill, Payment, Provider
from backend.app.routers.assets import create_asset
from backend.app.schemas import AssetIn
from backend.app.services.finance import money
from backend.app.services.renewal import NeedConfirm
from backend.app.services.settings_svc import ensure_defaults


def _session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def _account(session: Session, *, name: str = "默认账户", balance: str = "100") -> Account:
    provider = Provider(name=f"平台-{name}")
    session.add(provider)
    session.flush()
    account = Account(
        provider_id=provider.id,
        name=name,
        currency="USD",
        balance=Decimal(balance),
        low_balance_threshold=Decimal("0"),
    )
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def _payload(account_id: int, **kwargs) -> AssetIn:
    data = dict(
        account_id=account_id,
        nickname="c58onik0i-5G",
        service_id="c58onik0i",
        ip="89.28.239.112",
        price=Decimal("15"),
        currency="USD",
        pay_method="external",
        billing_cycle="monthly",
        next_renewal=date(2026, 11, 20),
        record_purchase=False,
        deduct_balance=False,
    )
    data.update(kwargs)
    return AssetIn(**data)


def test_duplicate_service_id_is_rejected_and_does_not_insert():
    session = _session()
    account = _account(session)
    create_asset(_payload(account.id), session)
    with pytest.raises(HTTPException) as exc:
        create_asset(_payload(account.id, nickname="再点一次", service_id=" C58ONIK0I "), session)
    assert exc.value.status_code == 409
    assert "c58onik0i" in exc.value.detail
    assert "再点一次" not in exc.value.detail
    assert len(session.exec(select(Asset)).all()) == 1


def test_duplicate_ip_is_rejected_even_if_service_id_differs():
    session = _session()
    account = _account(session)
    create_asset(_payload(account.id), session)
    with pytest.raises(HTTPException) as exc:
        create_asset(
            _payload(account.id, nickname="另一条", service_id="other", ip="89.28.239.112\n"),
            session,
        )
    assert exc.value.status_code == 409
    assert "89.28.239.112" in exc.value.detail
    assert len(session.exec(select(Asset)).all()) == 1


def test_same_ip_tokens_in_different_order_are_duplicate():
    session = _session()
    account = _account(session)
    create_asset(_payload(account.id, ip="10.0.0.2， 10.0.0.1"), session)
    with pytest.raises(HTTPException) as exc:
        create_asset(
            _payload(account.id, service_id="other-id", ip="10.0.0.1, 10.0.0.2"),
            session,
        )
    assert "10.0.0.1" in exc.value.detail


def test_same_service_id_on_another_account_is_allowed():
    session = _session()
    first = _account(session, name="甲")
    second = _account(session, name="乙")
    create_asset(_payload(first.id), session)
    created = create_asset(_payload(second.id, record_purchase=False), session)
    assert created["account_id"] == second.id
    assert len(session.exec(select(Asset)).all()) == 2


def test_blank_service_and_ip_rejects_same_nickname_only():
    session = _session()
    account = _account(session)
    create_asset(_payload(account.id, service_id="  ", ip="", nickname="补录机"), session)
    with pytest.raises(HTTPException) as exc:
        create_asset(_payload(account.id, service_id=None, ip=None, nickname=" 补录机 "), session)
    assert exc.value.status_code == 409
    assert "同名" in exc.value.detail
    create_asset(_payload(account.id, service_id=None, ip=None, nickname="另一台"), session)
    assert len(session.exec(select(Asset)).all()) == 2


def test_backfill_does_not_debit_or_book():
    session = _session()
    account = _account(session, balance="50")
    created = create_asset(_payload(account.id, price=Decimal("15")), session)
    session.refresh(account)
    assert created["balance_action"] == "none"
    assert money(account.balance) == Decimal("50.00")
    assert session.exec(select(Bill)).all() == []
    assert session.exec(select(Payment)).all() == []
    assert session.exec(select(BalanceTxn)).all() == []


def test_deduct_balance_debits_without_changing_future_pay_method():
    session = _session()
    account = _account(session, balance="40")
    created = create_asset(
        _payload(
            account.id,
            pay_method="external",
            record_purchase=True,
            deduct_balance=True,
            price=Decimal("15"),
        ),
        session,
    )
    session.refresh(account)
    assert created["balance_action"] == "deducted"
    assert created["pay_method"] == "external"
    assert created["debit_currency"] == "USD"
    assert Decimal(created["debited_amount"]) == Decimal("15.00")
    assert Decimal(created["balance_after"]) == Decimal("25.00")
    assert money(account.balance) == Decimal("25.00")
    bill = session.exec(select(Bill)).one()
    assert bill.pay_method == "balance"
    assert bill.category == "new_order"
    txn = session.exec(select(BalanceTxn)).one()
    assert txn.type == "purchase_debit"
    assert txn.amount == Decimal("-15.00")


def test_deduct_zero_price_skips_debit():
    session = _session()
    account = _account(session, balance="40")
    created = create_asset(
        _payload(account.id, price=Decimal("0"), deduct_balance=True, record_purchase=True),
        session,
    )
    session.refresh(account)
    assert created["balance_action"] == "skipped_zero"
    assert money(account.balance) == Decimal("40.00")
    assert session.exec(select(Bill)).all() == []


def test_deduct_need_confirm_rolls_back_asset():
    session = _session()
    account = _account(session, balance="3")
    with pytest.raises(NeedConfirm):
        create_asset(
            _payload(account.id, price=Decimal("15"), deduct_balance=True, record_purchase=True),
            session,
        )
    assert session.exec(select(Asset)).all() == []
    session.refresh(account)
    assert money(account.balance) == Decimal("3.00")
    created = create_asset(
        _payload(
            account.id,
            price=Decimal("15"),
            deduct_balance=True,
            record_purchase=True,
            confirm=True,
        ),
        session,
    )
    session.refresh(account)
    assert created["balance_action"] == "deducted"
    assert money(account.balance) == Decimal("-12.00")
    assert len(session.exec(select(Asset)).all()) == 1


def test_blank_nickname_rejected():
    session = _session()
    account = _account(session)
    with pytest.raises(HTTPException) as exc:
        create_asset(_payload(account.id, nickname="   "), session)
    assert exc.value.status_code == 400
    assert session.exec(select(Asset)).all() == []
