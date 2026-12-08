from datetime import date, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.db import get_session
from backend.app.routers import card_charges, card_subscriptions, cards
from backend.app.schemas import (
    CardAccountIn,
    CardBalanceIn,
    CardChargeConfirmIn,
    CardIn,
    CardNumberIn,
    CardSubscriptionCancelIn,
    CardSubscriptionIn,
    CardUpdate,
)
from backend.app.services.card_schedule import ensure_charges
from backend.app.services.card_vault import get_number
from backend.tests.test_card_schedule import _session

VISA = "4111111111111111"


def _client(session):
    app = FastAPI()
    app.include_router(cards.router)
    app.include_router(card_subscriptions.router)
    app.include_router(card_charges.router)
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


def _account(session, name="账户A"):
    return cards.create_account(CardAccountIn(name=name, issuer="招商银行"), session)


def _new_card(session, account_id, **kwargs):
    data = dict(
        card_account_id=account_id,
        name="信用卡1",
        alias="流媒体专用",
        brand="visa",
        currency="USD",
        balance="0",
    )
    data.update(kwargs)
    return cards.post_card(CardIn(**data), session)


def test_card_account_crud_and_delete_protection():
    session = _session()
    account = _account(session)
    assert account["card_count"] == 0

    with pytest.raises(HTTPException):
        _account(session)

    _new_card(session, account["id"])
    with pytest.raises(HTTPException) as exc:
        cards.remove_card_account(account["id"], session)
    assert "信用卡" in str(exc.value.detail)


def test_create_card_stores_number_in_vault_only():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"], number="4111 1111 1111 1111")

    assert card["last4"] == "1111"
    assert card["pan_stored"] is True
    assert card["masked_number"].endswith("1111")
    assert card["display_name"] == "信用卡1 · 流媒体专用 ·1111"
    assert "number" not in card
    assert get_number(card["id"]) == VISA

    assert cards.read_card_number(card["id"], session)["number"] == VISA
    cards.remove_card_number(card["id"], session)
    with pytest.raises(HTTPException):
        cards.read_card_number(card["id"], session)


def test_invalid_card_number_is_rejected_and_card_not_created():
    session = _session()
    account = _account(session)
    with pytest.raises(HTTPException):
        _new_card(session, account["id"], number="4111111111111112")
    assert cards.list_cards(session=session) == []


def test_write_number_later_backfills_last4():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"])
    assert card["last4"] is None and card["pan_stored"] is False

    updated = cards.write_card_number(card["id"], CardNumberIn(number=VISA), session)
    assert updated["last4"] == "1111"
    assert updated["pan_stored"] is True


def test_duplicate_card_name_in_same_account_is_rejected():
    session = _session()
    account = _account(session)
    _new_card(session, account["id"])
    with pytest.raises(HTTPException):
        _new_card(session, account["id"])
    other = _account(session, "账户B")
    assert _new_card(session, other["id"])["name"] == "信用卡1"


def test_search_matches_alias_and_last4_and_notes():
    session = _session()
    account = _account(session)
    _new_card(session, account["id"], name="信用卡1", alias="流媒体专用", number=VISA)
    _new_card(session, account["id"], name="信用卡2", alias="云服务专用", notes="额度 5000")

    assert len(cards.list_cards(session=session)) == 2
    assert [c["name"] for c in cards.list_cards(q="流媒体", session=session)] == ["信用卡1"]
    assert [c["name"] for c in cards.list_cards(q="云服务", session=session)] == ["信用卡2"]
    assert [c["name"] for c in cards.list_cards(q="1111", session=session)] == ["信用卡1"]
    assert [c["name"] for c in cards.list_cards(q="额度", session=session)] == ["信用卡2"]
    assert cards.list_cards(q="不存在", session=session) == []


def test_balance_update_overwrites_and_stamps_time():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"])
    assert card["balance_updated_at"] is None
    assert card["balance_state"] == "unknown"

    updated = cards.put_card_balance(card["id"], CardBalanceIn(balance="180.5"), session)
    assert str(updated["balance"]) == "180.50"
    assert updated["balance_updated_at"] is not None

    again = cards.put_card_balance(card["id"], CardBalanceIn(balance="12"), session)
    assert str(again["balance"]) == "12.00"


def test_delete_card_requires_confirm_and_clears_vault():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"], number=VISA)
    card_subscriptions.create_subscription(
        CardSubscriptionIn(card_id=card["id"], name="Netflix", amount="15.49"), session
    )

    with pytest.raises(HTTPException):
        cards.remove_card(card["id"], False, session)

    result = cards.remove_card(card["id"], True, session)
    assert result["subscriptions"] == 1
    assert result["charges"] >= 1
    assert get_number(card["id"]) is None
    assert cards.list_cards(session=session) == []


def test_update_card_alias_and_notes():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"])
    updated = cards.put_card(
        card["id"], CardUpdate(alias="云服务专用", notes="账单日 5 号"), session
    )
    assert updated["alias"] == "云服务专用"
    assert updated["notes"] == "账单日 5 号"
    assert updated["display_name"].startswith("信用卡1 · 云服务专用")

    cleared = cards.put_card(card["id"], CardUpdate(alias=""), session)
    assert cleared["alias"] is None
    assert cleared["display_name"] == "信用卡1"


def test_subscription_create_generates_plan_and_cancel_trims_it():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"])
    sub = card_subscriptions.create_subscription(
        CardSubscriptionIn(
            card_id=card["id"],
            name="Netflix",
            amount="15.49",
            billing_cycle="monthly",
            next_charge=date.today() + timedelta(days=3),
        ),
        session,
    )
    assert sub["billing_cycle_label"] == "月缴"
    assert sub["card_display_name"] == "信用卡1 · 流媒体专用"

    charges = card_charges.list_charges(card_id=card["id"], session=session)
    assert len(charges) >= 2

    result = card_subscriptions.do_cancel(sub["id"], CardSubscriptionCancelIn(), session)
    assert result["subscription"]["status"] == "cancelled"
    assert result["removed"] >= 1
    with pytest.raises(HTTPException):
        card_subscriptions.do_cancel(sub["id"], CardSubscriptionCancelIn(), session)

    resumed = card_subscriptions.do_resume(sub["id"], session)
    assert resumed["status"] == "active"


def test_confirm_endpoints_single_and_batch():
    session = _session()
    account = _account(session)
    card = _new_card(session, account["id"])
    card_subscriptions.create_subscription(
        CardSubscriptionIn(
            card_id=card["id"],
            name="Netflix",
            amount="15.49",
            next_charge=date.today() - timedelta(days=1),
        ),
        session,
    )
    card_subscriptions.create_subscription(
        CardSubscriptionIn(
            card_id=card["id"],
            name="Spotify",
            amount="11.99",
            next_charge=date.today(),
        ),
        session,
    )
    ensure_charges(session)

    queue = card_charges.list_pending(session=session)
    assert len(queue) == 2
    assert queue[0]["awaiting"] is True
    assert queue[0]["status_label"] == "待确认"
    assert queue[0]["overdue_days"] == 1

    single = card_charges.post_confirm(
        queue[0]["id"], CardChargeConfirmIn(result="paid"), session
    )
    assert single["status"] == "paid"
    assert single["charged_date"] == date.today()

    rest = [row["id"] for row in card_charges.list_pending(session=session)]
    batch = card_charges.confirm_batch(
        card_charges.CardChargeConfirmBatchIn(ids=rest, result="unpaid"), session
    )
    assert batch["ok"] is True
    assert len(batch["done"]) == 1
    assert card_charges.list_pending(session=session) == []


def test_static_card_routes_are_not_parsed_as_ids():
    session = _session()
    account = _account(session)
    _new_card(session, account["id"])
    client = _client(session)

    for path in ("/api/cards/stats", "/api/cards/upcoming"):
        res = client.get(path)
        assert res.status_code == 200, f"{path} -> {res.status_code} {res.text[:200]}"
    assert client.post("/api/cards/scan").status_code == 200
    assert client.get("/api/card-charges/pending").status_code == 200
    assert client.get("/api/cards/999999").status_code == 404
