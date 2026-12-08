"""Telegram 通知的有限次重试。不访问 api.telegram.org。"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from sqlmodel import select

from backend.app.models import Bill, NotifyLog
from backend.app.schemas import SettingsIn
from backend.app.services.notify import _telegram_should_retry, reset_sent_state
from backend.app.services.renewal import renew_asset
from backend.app.services.settings_svc import write_settings
from backend.tests.test_renewal import _asset, _session

_SSL_TIMEOUT = "网络错误: _ssl.c:1015: The handshake operation timed out"


def _enable_telegram(session):
    write_settings(
        session,
        SettingsIn(notify_telegram_enabled=True, notify_telegram_chat_id="123"),
    )


def _renew_with_send(monkeypatch, tmp_path, send):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    session = _session()
    asset = _asset(
        session,
        nickname="HK-Node",
        ip="203.0.113.10",
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 10, 15),
        pay_method="external",
    )
    _enable_telegram(session)
    with (
        patch("backend.app.services.channels.telegram.send_telegram", side_effect=send) as mocked,
        patch("backend.app.services.notify.time.sleep") as sleep,
    ):
        result = renew_asset(session, asset, cycles=1, pay_method="external")
    session.refresh(asset)
    logs = session.exec(select(NotifyLog).where(NotifyLog.kind == "renewed")).all()
    bills = session.exec(select(Bill)).all()
    return result, asset, logs, bills, mocked, sleep


def test_retryable_and_business_errors_are_classified():
    assert _telegram_should_retry({"ok": False, "error": _SSL_TIMEOUT}) is True
    assert _telegram_should_retry({"ok": False, "error": "请求超时"}) is True
    assert _telegram_should_retry({"ok": False, "error": "网络错误: timed out"}) is True
    assert _telegram_should_retry({"ok": False, "error": "Too Many Requests", "error_code": 429}) is True
    assert _telegram_should_retry({"ok": False, "error": "HTTP 503", "error_code": 503}) is True
    assert _telegram_should_retry({"ok": False, "error": "HTTP 500"}) is True
    assert _telegram_should_retry({"ok": False, "error": "Unauthorized", "error_code": 401}) is False
    assert _telegram_should_retry({"ok": False, "error": "HTTP 403"}) is False
    assert _telegram_should_retry({"ok": False, "error": "Bad Request: chat not found", "error_code": 400}) is False
    assert _telegram_should_retry({"ok": False, "error": "chat not found"}) is False
    assert (
        _telegram_should_retry(
            {"ok": False, "error": "Forbidden: bot was kicked from the group chat", "error_code": 403}
        )
        is False
    )
    assert _telegram_should_retry({"ok": False, "error": "未配置 TELEGRAM_BOT_TOKEN"}) is False
    assert _telegram_should_retry({"ok": True}) is False


def test_ssl_timeout_then_success_writes_one_success_log(tmp_path, monkeypatch):
    calls = {"n": 0}

    def send(chat_id, text, *, parse_mode=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"ok": False, "error": _SSL_TIMEOUT}
        return {"ok": True}

    result, asset, logs, _bills, mocked, sleep = _renew_with_send(monkeypatch, tmp_path, send)
    assert result["ok"] is True
    assert "notice_message" not in result
    assert asset.next_renewal == date(2026, 11, 15)
    assert mocked.call_count == 2
    assert calls["n"] == 2
    sleep.assert_called_once_with(1)
    assert len(logs) == 1
    assert logs[0].ok is True
    assert logs[0].error is None
    assert logs[0].channel == "telegram"


def test_retryable_errors_exhausted_keep_renewal_and_log_attempts(tmp_path, monkeypatch):
    def send(chat_id, text, *, parse_mode=None):
        return {"ok": False, "error": _SSL_TIMEOUT}

    result, asset, logs, bills, mocked, sleep = _renew_with_send(monkeypatch, tmp_path, send)
    assert result["ok"] is True
    assert asset.next_renewal == date(2026, 11, 15)
    assert len(bills) == 1
    assert mocked.call_count == 3
    assert [item.args[0] for item in sleep.call_args_list] == [1, 2]
    assert len(logs) == 1
    assert logs[0].ok is False
    assert logs[0].error == f"已重试 3 次仍失败：{_SSL_TIMEOUT}"
    assert "续费已成功，但已续费通知发送失败" in result["notice_message"]
    assert "已重试 3 次仍失败" in result["notice_message"]


def test_http_401_is_not_retried(tmp_path, monkeypatch):
    def send(chat_id, text, *, parse_mode=None):
        return {"ok": False, "error": "Unauthorized", "error_code": 401}

    result, asset, logs, bills, mocked, sleep = _renew_with_send(monkeypatch, tmp_path, send)
    assert len(bills) == 1
    assert result["ok"] is True
    assert asset.next_renewal == date(2026, 11, 15)
    assert mocked.call_count == 1
    sleep.assert_not_called()
    assert len(logs) == 1
    assert logs[0].ok is False
    assert logs[0].error == "Unauthorized"
    assert "已重试" not in (logs[0].error or "")
