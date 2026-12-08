from datetime import date
from decimal import Decimal
from unittest.mock import patch

from backend.app.schemas import SettingsIn
from backend.app.services.card_alerts import (
    build_confirm_digest,
    build_upcoming_digest,
    notify_card_confirm,
    notify_card_upcoming,
)
from backend.app.services.card_schedule import confirm_charge, ensure_charges
from backend.app.services.cards import card_due_window, pending_confirm_charges
from backend.app.services.settings_svc import read_settings, write_settings
from backend.tests.test_card_schedule import _card, _charges, _session, _sub

TODAY = date(2026, 12, 8)


def _window(session, card, today=TODAY):
    return card_due_window(session, card, today=today, settings=read_settings(session))


def test_window_sums_only_pending_inside_horizon():
    session = _session()
    card = _card(session, balance="20", balance_updated=True)
    _sub(session, card, name="Netflix", amount="15.49", next_charge=date(2026, 12, 11))
    _sub(session, card, name="Spotify", amount="11.99", next_charge=date(2026, 12, 13))
    _sub(session, card, name="Yearly", amount="99", next_charge=date(2027, 6, 1))
    ensure_charges(session, TODAY)

    window = _window(session, card)
    assert window["days"] == 7
    assert window["count"] == 2
    assert window["due"] == Decimal("27.48")
    assert window["balance_state"] == "short"
    assert window["gap"] == Decimal("7.48")


def test_window_marks_sufficient_and_unknown():
    session = _session()
    rich = _card(session, name="信用卡2", alias=None, balance="500", balance_updated=True)
    _sub(session, rich, amount="15.49", next_charge=date(2026, 12, 11))
    never = _card(session, name="信用卡3", alias=None, balance="0")
    _sub(session, never, amount="15.49", next_charge=date(2026, 12, 11))
    ensure_charges(session, TODAY)

    assert _window(session, rich)["balance_state"] == "sufficient"
    assert _window(session, never)["balance_state"] == "unknown"


def test_remind_days_precedence_subscription_over_card_over_global():
    session = _session()
    session_settings = write_settings(session, SettingsIn(card_remind_days=3))
    assert session_settings.card_remind_days == 3

    card = _card(session, remind_days=10, balance="0", balance_updated=True)
    _sub(session, card, name="CardLevel", next_charge=date(2026, 12, 15))
    assert _window(session, card)["days"] == 10

    _sub(session, card, name="SubLevel", next_charge=date(2026, 12, 20), remind_days=20)
    assert _window(session, card)["days"] == 20


def test_upcoming_digest_carries_alias_and_gap():
    session = _session()
    card = _card(session, balance="20", balance_updated=True)
    _sub(session, card, name="Netflix", amount="15.49", next_charge=date(2026, 12, 11))
    _sub(session, card, name="Spotify", amount="11.99", next_charge=date(2026, 12, 13))
    ensure_charges(session, TODAY)

    digest = build_upcoming_digest(session, card, _window(session, card), today=TODAY)
    plain = digest["plain"]
    assert "信用卡1 · 流媒体专用 ·1234" in plain
    assert "账户A" in plain
    assert "未来 7 天 2 笔" in plain
    assert "合计 USD 27.48" in plain
    assert "Netflix" in plain and "Spotify" in plain
    assert "缺口 USD 7.48" in plain
    assert "<b>" in digest["html"] and "<br>" in digest["email_html"]


def test_upcoming_digest_says_sufficient_and_unmaintained():
    session = _session()
    rich = _card(session, balance="500", balance_updated=True)
    _sub(session, rich, amount="15.49", next_charge=date(2026, 12, 11))
    ensure_charges(session, TODAY)
    assert "充足" in build_upcoming_digest(session, rich, _window(session, rich), today=TODAY)["plain"]

    blank = _card(session, name="信用卡9", alias=None, balance="0", account_name="账户B")
    _sub(session, blank, amount="15.49", next_charge=date(2026, 12, 11))
    ensure_charges(session, TODAY)
    text = build_upcoming_digest(session, blank, _window(session, blank), today=TODAY)["plain"]
    assert "余额未维护" in text


def test_upcoming_is_sent_even_when_balance_is_enough():
    session = _session()
    card = _card(session, balance="500", balance_updated=True)
    _sub(session, card, amount="15.49", next_charge=date(2026, 12, 11))
    ensure_charges(session, TODAY)

    with patch("backend.app.services.notify.dispatch", return_value={"ok": True}) as sender:
        results = notify_card_upcoming(session, TODAY)
    assert len(results) == 1
    assert sender.call_count == 1
    assert sender.call_args.kwargs["kind"] == "card_upcoming"
    assert sender.call_args.kwargs["target"] == f"card:{card.id}"


def test_upcoming_skipped_when_card_notify_disabled():
    session = _session()
    card = _card(session, balance="0", balance_updated=True)
    _sub(session, card, next_charge=date(2026, 12, 11))
    ensure_charges(session, TODAY)
    write_settings(session, SettingsIn(notify_card_enabled=False))

    with patch("backend.app.services.notify.dispatch", return_value={"ok": True}) as sender:
        assert notify_card_upcoming(session, TODAY) == []
        assert notify_card_confirm(session, TODAY) == []
    assert sender.call_count == 0


def test_confirm_queue_and_digest_mark_overdue():
    session = _session()
    card = _card(session)
    sub = _sub(session, card, name="Netflix", next_charge=date(2026, 12, 5))
    ensure_charges(session, date(2026, 12, 5))

    queue = pending_confirm_charges(session, card_id=card.id, today=TODAY)
    assert len(queue) == 1
    assert queue[0].planned_date == date(2026, 12, 5)

    digest = build_confirm_digest(session, card, queue, today=TODAY)
    assert "扣费待确认" in digest["plain"]
    assert "已逾期 3 天" in digest["plain"]
    assert "请在应用内确认" in digest["plain"]

    confirm_charge(session, _charges(session, sub.id)[0], "paid", today=TODAY)
    assert pending_confirm_charges(session, card_id=card.id, today=TODAY) == []


def test_confirm_notification_uses_separate_dedupe_target():
    session = _session()
    card = _card(session)
    _sub(session, card, next_charge=date(2026, 12, 5))
    ensure_charges(session, date(2026, 12, 5))

    with patch("backend.app.services.notify.dispatch", return_value={"ok": True}) as sender:
        notify_card_confirm(session, TODAY)
    assert sender.call_args.kwargs["kind"] == "card_charge_confirm"
    assert sender.call_args.kwargs["target"] == f"card:{card.id}:confirm"


def test_window_converts_foreign_currency_into_card_currency():
    session = _session()
    write_settings(session, SettingsIn(base_currency="USD", rates={"USD": 1.0, "CNY": 0.14}))
    card = _card(session, balance="10", balance_updated=True)
    sub = _sub(session, card, amount="100", next_charge=date(2026, 12, 11))
    sub.currency = "CNY"
    session.add(sub)
    session.commit()
    ensure_charges(session, TODAY)

    window = _window(session, card)
    assert window["due"] == Decimal("14.00")
    assert window["gap"] == Decimal("4.00")
