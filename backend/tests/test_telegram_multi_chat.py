"""Telegram 多个 Chat ID。不访问 api.telegram.org。"""

from datetime import date
from unittest.mock import patch

import pytest
from sqlmodel import select

from backend.app.models import NotifyLog
from backend.app.routers.notify import NotifyTestIn, notify_test
from backend.app.schemas import SettingsIn
from backend.app.services.channels.telegram import normalize_telegram_chat_ids, parse_telegram_chat_ids
from backend.app.services.notify import _read_sent_store, dispatch, reset_sent_state
from backend.app.services.settings_svc import read_settings, write_settings
from backend.tests.test_renewal import _session

_TIMEOUT = "网络错误: timed out"


@pytest.fixture(autouse=True)
def _isolate_notify_dedupe(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    yield
    reset_sent_state()


def test_parse_keeps_legacy_single_id_and_splits_separators():
    assert parse_telegram_chat_ids("123") == ["123"]
    assert parse_telegram_chat_ids("-1004445523104、-5330562903") == [
        "-1004445523104",
        "-5330562903",
    ]
    assert parse_telegram_chat_ids("-100, -533, -100") == ["-100", "-533"]
    assert normalize_telegram_chat_ids("123") == "123"
    assert normalize_telegram_chat_ids(" -100 、 -533 ") == "-100, -533"


def test_saved_single_chat_id_is_unchanged():
    session = _session()
    write_settings(session, SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="123"))
    assert read_settings(session).notify_telegram_chat_id == "123"


def _dispatch(session, send):
    with (
        patch("backend.app.services.channels.telegram.send_telegram", side_effect=send) as mocked,
        patch("backend.app.services.notify.time.sleep") as sleep,
    ):
        result = dispatch(
            session,
            kind="upcoming",
            title="续费提醒",
            body="今日 1 台",
            target="digest",
            today=date(2026, 10, 8),
            parse_mode="HTML",
        )
    logs = session.exec(select(NotifyLog).order_by(NotifyLog.id)).all()
    return result, logs, mocked, sleep


def test_dispatch_sends_to_every_selected_chat():
    session = _session()
    write_settings(
        session,
        SettingsIn(
            notify_telegram_enabled=True,
            notify_telegram_chat_id="-1004445523104, -5330562903",
        ),
    )

    def send(chat_id, text, *, parse_mode=None):
        return {"ok": True}

    result, logs, mocked, sleep = _dispatch(session, send)
    assert result["ok"] is True
    assert [call.args[0] for call in mocked.call_args_list] == ["-1004445523104", "-5330562903"]
    assert len(logs) == 2
    assert [row.target_summary for row in logs] == [
        "chat_id=-1004445523104",
        "chat_id=-5330562903",
    ]
    assert all(row.ok for row in logs)
    sleep.assert_not_called()
    assert "upcoming:digest" in _read_sent_store().get("2026-10-08", [])


def test_one_chat_failure_still_sends_the_other():
    session = _session()
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="-100、-200"),
    )

    def send(chat_id, text, *, parse_mode=None):
        if str(chat_id) == "-100":
            return {"ok": False, "error": "chat not found", "error_code": 400}
        return {"ok": True}

    result, logs, mocked, sleep = _dispatch(session, send)
    assert [call.args[0] for call in mocked.call_args_list] == ["-100", "-200"]
    assert result["ok"] is True
    assert result["channels"]["telegram"]["ok"] is True
    assert "chat not found" in result["channels"]["telegram"]["error"]
    assert len(logs) == 2
    assert logs[0].ok is False
    assert logs[0].target_summary == "chat_id=-100"
    assert logs[0].error == "chat not found"
    assert logs[1].ok is True
    assert logs[1].target_summary == "chat_id=-200"
    sleep.assert_not_called()
    assert "upcoming:digest" in _read_sent_store().get("2026-10-08", [])


def test_legacy_single_chat_id_still_sends():
    session = _session()
    write_settings(session, SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="123"))

    def send(chat_id, text, *, parse_mode=None):
        return {"ok": True}

    result, logs, mocked, _sleep = _dispatch(session, send)
    assert result["ok"] is True
    assert [call.args[0] for call in mocked.call_args_list] == ["123"]
    assert len(logs) == 1
    assert logs[0].ok is True
    assert logs[0].target_summary == "chat_id=123"


def test_retryable_failure_is_isolated_per_chat():
    session = _session()
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="-100, -200"),
    )
    calls: list[str] = []

    def send(chat_id, text, *, parse_mode=None):
        calls.append(str(chat_id))
        if str(chat_id) == "-100":
            return {"ok": False, "error": _TIMEOUT}
        return {"ok": True}

    result, logs, mocked, sleep = _dispatch(session, send)
    assert calls == ["-100", "-100", "-100", "-200"]
    assert mocked.call_count == 4
    assert [item.args[0] for item in sleep.call_args_list] == [1, 2]
    assert result["ok"] is True
    assert len(logs) == 2
    assert logs[0].ok is False
    assert logs[0].target_summary == "chat_id=-100"
    assert logs[0].error == f"已重试 3 次仍失败：{_TIMEOUT}"
    assert logs[1].ok is True
    assert logs[1].target_summary == "chat_id=-200"


def test_notify_test_sends_each_chat_and_keeps_going():
    session = _session()
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="-100、-200"),
    )
    calls: list[str] = []

    def send(chat_id, text, *, parse_mode=None):
        calls.append(str(chat_id))
        if str(chat_id) == "-100":
            return {"ok": False, "error": "chat not found", "error_code": 400}
        return {"ok": True}

    with (
        patch("backend.app.routers.notify.missing_channel_secrets", return_value=[]),
        patch("backend.app.services.channels.telegram.send_telegram", side_effect=send),
    ):
        out = notify_test(NotifyTestIn(channel="telegram"), session)

    assert calls == ["-100", "-200"]
    assert out["ok"] is True
    assert out["sent"] == 1
    assert out["failed"] == 1
    rows = session.exec(select(NotifyLog).order_by(NotifyLog.id)).all()
    assert [row.target_summary for row in rows] == ["chat_id=-100", "chat_id=-200"]
    assert rows[0].ok is False
    assert rows[1].ok is True
