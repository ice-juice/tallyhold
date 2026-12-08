from datetime import date
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlmodel import select

from backend.app.models import NotifyLog
from backend.app.routers.notify import NotifyTestIn, notify_log_detail, notify_logs, notify_test
from backend.app.schemas import SettingsIn
from backend.app.services.notify import dispatch, notify_upcoming, reset_sent_state
from backend.app.services.notify_log import list_logs, sanitize_text
from backend.app.services.settings_svc import write_settings
from backend.tests.test_renewal import _asset, _session


@pytest.fixture(autouse=True)
def _isolate_notify_dedupe(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    yield
    reset_sent_state()


def _enable_telegram(session, chat_id="123456"):
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id=chat_id),
    )


def test_sanitize_redacts_token_and_password(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setenv("SMTP_PASSWORD", "s3cret-pass")
    text = sanitize_text(
        "fail token=123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxx smtp password=s3cret-pass"
    )
    assert "123456789:AAH" not in text
    assert "s3cret-pass" not in text
    assert "***" in text


def test_dispatch_success_writes_log():
    session = _session()
    _enable_telegram(session)
    with patch("backend.app.services.notify._call_telegram", return_value={"ok": True}):
        result = dispatch(
            session,
            kind="threshold",
            title="余额低于阈值",
            body="账户：测试 / 主账户",
            target="account:1",
            today=date(2026, 10, 3),
        )
    assert result.get("ok") is True
    rows = session.exec(select(NotifyLog)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.kind == "threshold"
    assert row.channel == "telegram"
    assert row.title == "余额低于阈值"
    assert "主账户" in (row.body or "")
    assert row.ok is True
    assert row.error is None
    assert row.target_summary == "chat_id=123456"


def test_dispatch_failure_writes_log(monkeypatch):
    session = _session()
    _enable_telegram(session)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999888777:BBBtokentokentokentokenxxxx")
    with patch(
        "backend.app.services.notify._call_telegram",
        return_value={"ok": False, "error": "unauthorized token=999888777:BBBtokentokentokentokenxxxx"},
    ):
        result = dispatch(
            session,
            kind="gap",
            title="余额缺口预警",
            body="缺口：USD 10",
            target="account:2",
            today=date(2026, 10, 3),
        )
    assert result.get("ok") is False
    rows = session.exec(select(NotifyLog)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.ok is False
    assert row.kind == "gap"
    assert "999888777:BBB" not in (row.error or "")
    assert "***" in (row.error or "")


def test_skip_already_sent_does_not_write_log():
    session = _session()
    _asset(session, next_renewal=date(2026, 10, 10))
    _enable_telegram(session)

    with patch("backend.app.services.notify._call_telegram", return_value={"ok": True}):
        first = notify_upcoming(session, date(2026, 10, 3))
        again = notify_upcoming(session, date(2026, 10, 3))

    assert first[0].get("skipped") is not True
    assert again[0].get("skipped") is True
    rows = session.exec(select(NotifyLog)).all()
    assert len(rows) == 1
    assert rows[0].kind == "upcoming"


def test_no_channel_skip_does_not_write_log():
    session = _session()
    write_settings(session, SettingsIn(notify_telegram_enabled=False, notify_email_enabled=False))
    result = dispatch(
        session,
        kind="upcoming",
        title="续费提醒",
        body="正文",
        target="digest",
        today=date(2026, 10, 3),
    )
    assert result.get("skipped") is True
    assert result.get("reason") == "no_channel"
    assert session.exec(select(NotifyLog)).all() == []


def test_test_send_success_and_failure_write_logs():
    session = _session()
    _enable_telegram(session, chat_id="777")

    with (
        patch("backend.app.routers.notify.missing_channel_secrets", return_value=[]),
        patch("backend.app.routers.notify.send_via_channel", return_value={"ok": True}),
    ):
        out = notify_test(NotifyTestIn(channel="telegram"), session)
    assert out["ok"] is True
    rows = session.exec(select(NotifyLog)).all()
    assert len(rows) == 1
    assert rows[0].kind == "test"
    assert rows[0].ok is True
    assert rows[0].target_summary == "chat_id=777"

    with (
        patch("backend.app.routers.notify.missing_channel_secrets", return_value=[]),
        patch(
            "backend.app.routers.notify.send_via_channel",
            return_value={"ok": False, "error": "SMTP_PASSWORD=s3cret-pass boom"},
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            notify_test(NotifyTestIn(channel="telegram"), session)
    assert exc.value.status_code == 502
    rows = session.exec(select(NotifyLog).order_by(NotifyLog.id)).all()
    assert len(rows) == 2
    fail = rows[1]
    assert fail.ok is False
    assert "s3cret-pass" not in (fail.error or "")


def test_list_and_detail_api_filter():
    session = _session()
    _enable_telegram(session)
    write_settings(
        session,
        SettingsIn(
            notify_telegram_enabled=True,
            notify_telegram_chat_id="123",
            notify_email_enabled=True,
            notify_email_to="ops@example.com",
        ),
    )
    with (
        patch("backend.app.services.notify._call_telegram", return_value={"ok": True}),
        patch("backend.app.services.notify._call_email", return_value={"ok": False, "error": "smtp down"}),
    ):
        dispatch(
            session,
            kind="upcoming",
            title="续费提醒",
            body="摘要正文",
            target="digest",
            today=date(2026, 10, 3),
        )

    listed = notify_logs(kind="upcoming", channel="telegram", page=1, page_size=20, session=session)
    assert listed["total"] == 1
    assert listed["items"][0]["channel"] == "telegram"
    assert listed["items"][0]["body"] == "摘要正文"
    detail = notify_log_detail(listed["items"][0]["id"], session)
    assert detail["title"] == "续费提醒"
    assert detail["target_summary"] == "chat_id=123"

    email_listed = list_logs(session, channel="email")
    assert email_listed["total"] == 1
    assert email_listed["items"][0]["ok"] is False
    assert email_listed["items"][0]["target_summary"] == "to=ops@example.com"

    with pytest.raises(HTTPException) as exc:
        notify_log_detail(99999, session)
    assert exc.value.status_code == 404
