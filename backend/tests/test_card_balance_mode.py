from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException

from backend.app.models import CardAccount
from backend.app.routers import cards
from backend.app.schemas import CardAccountIn, CardAccountUpdate, CardBalanceIn, CardIn
from backend.app.services.card_alerts import build_upcoming_digest
from backend.app.services.card_schedule import ensure_charges
from backend.app.services.cards import card_due_window
from backend.app.services.settings_svc import read_settings
from backend.tests.test_card_schedule import _card, _session, _sub

TODAY = date(2026, 12, 8)


def test_card_mode_keeps_balances_independent():
    session = _session()
    rich = _card(session, name="信用卡1", balance="100", balance_updated=True)
    poor = _card(session, name="信用卡2", alias=None, balance="5", balance_updated=True)
    _sub(session, rich, name="Small", amount="10", next_charge=date(2026, 12, 11))
    _sub(session, poor, name="Big", amount="20", next_charge=date(2026, 12, 12))
    ensure_charges(session, TODAY)

    settings = read_settings(session)
    assert card_due_window(session, rich, today=TODAY, settings=settings)["balance_state"] == "sufficient"
    poor_window = card_due_window(session, poor, today=TODAY, settings=settings)
    assert poor_window["balance_mode"] == "card"
    assert poor_window["balance_state"] == "short"
    assert poor_window["gap"] == Decimal("15.00")


def test_account_mode_shares_one_balance_across_cards():
    session = _session()
    first = _card(session, name="信用卡1", balance="999", balance_updated=True)
    second = _card(session, name="信用卡2", alias=None, balance="1", balance_updated=True)
    account = session.get(CardAccount, first.card_account_id)
    account.balance_mode = "account"
    account.currency = "USD"
    account.balance = Decimal("30")
    account.balance_updated_at = datetime.now()
    session.add(account)
    session.commit()

    _sub(session, first, name="A", amount="10", next_charge=date(2026, 12, 11))
    _sub(session, second, name="B", amount="25", next_charge=date(2026, 12, 12))
    ensure_charges(session, TODAY)

    settings = read_settings(session)
    left = card_due_window(session, first, today=TODAY, settings=settings)
    right = card_due_window(session, second, today=TODAY, settings=settings)
    assert left["balance_mode"] == "account"
    assert left["due"] == Decimal("10.00")
    assert right["due"] == Decimal("25.00")
    assert left["account_due"] == right["account_due"] == Decimal("35.00")
    assert left["balance"] == right["balance"] == Decimal("30.00")
    assert left["balance_state"] == right["balance_state"] == "short"
    assert left["gap"] == Decimal("5.00")
    assert "账户余额" in build_upcoming_digest(session, first, left, today=TODAY)["plain"]
    assert "账户内待扣合计 USD 35.00" in build_upcoming_digest(session, first, left, today=TODAY)["plain"]

    upcoming = cards.cards_upcoming(session)
    assert upcoming["short_count"] == 1


def test_account_balance_update_rejects_card_endpoint():
    session = _session()
    account = cards.create_account(
        CardAccountIn(name="共用钱包", balance_mode="account", currency="usd"), session
    )
    assert account["balance_mode"] == "account"
    assert account["currency"] == "USD"
    assert account["balance_state"] == "unknown"

    saved = cards.put_account_balance(account["id"], CardBalanceIn(balance="80"), session)
    assert str(saved["balance"]) == "80.00"
    assert saved["balance_updated_at"] is not None

    created = cards.post_card(CardIn(card_account_id=account["id"], name="卡1"), session)
    with pytest.raises(HTTPException):
        cards.put_card_balance(created["id"], CardBalanceIn(balance="1"), session)

    switched = cards.put_card_account(
        account["id"], CardAccountUpdate(balance_mode="card"), session
    )
    assert switched["balance_mode"] == "card"
    with pytest.raises(HTTPException):
        cards.put_account_balance(account["id"], CardBalanceIn(balance="1"), session)

    updated = cards.put_card_balance(created["id"], CardBalanceIn(balance="12"), session)
    assert updated["balance_mode"] == "card"
    assert str(updated["balance"]) == "12.00"


def test_new_card_under_account_mode_does_not_store_its_own_balance():
    session = _session()
    account = cards.create_account(
        CardAccountIn(name="钱包", balance_mode="account"), session
    )
    created = cards.post_card(
        CardIn(card_account_id=account["id"], name="卡1", balance="500"), session
    )
    assert created["balance_mode"] == "account"
    assert str(created["balance"]) == "0.00"
    assert created["balance_updated_at"] is None
    assert created["balance_state"] == "unknown"
