from unittest.mock import MagicMock, patch

import smtplib

from backend.app.services.channels.email import send_email


def _set_smtp_env(monkeypatch, **overrides):
    values = {
        "SMTP_HOST": "smtp.example.com",
        "SMTP_PORT": "587",
        "SMTP_USER": "user@example.com",
        "SMTP_PASSWORD": "s3cret-pass",
        "SMTP_FROM": "from@example.com",
    }
    values.update(overrides)
    for key, value in values.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)


def _mock_smtp():
    smtp_cls = MagicMock()
    instance = MagicMock()
    smtp_cls.return_value.__enter__.return_value = instance
    smtp_cls.return_value.__exit__.return_value = False
    return smtp_cls, instance


def test_missing_host_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_HOST=None)
    result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "SMTP_HOST" in result["error"]


def test_missing_user_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_USER=None)
    result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "SMTP_USER" in result["error"]


def test_missing_password_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_PASSWORD=None)
    result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "SMTP_PASSWORD" in result["error"]


def test_invalid_port_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_PORT="not-a-port")
    result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "SMTP_PORT" in result["error"]


def test_empty_recipient_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch)
    result = send_email("  ", "主题", "正文")
    assert result["ok"] is False
    assert result["error"]


def test_from_defaults_to_smtp_user(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_FROM=None)
    smtp_cls, instance = _mock_smtp()
    with patch("backend.app.services.channels.email.smtplib.SMTP", smtp_cls):
        result = send_email("to@example.com", "主题", "正文")
    assert result == {"ok": True}
    msg = instance.send_message.call_args[0][0]
    assert msg["From"] == "user@example.com"


def test_default_port_is_587(monkeypatch):
    _set_smtp_env(monkeypatch, SMTP_PORT=None)
    smtp_cls, _instance = _mock_smtp()
    with patch("backend.app.services.channels.email.smtplib.SMTP", smtp_cls):
        result = send_email("to@example.com", "主题", "正文")
    assert result == {"ok": True}
    args, kwargs = smtp_cls.call_args
    assert args[0] == "smtp.example.com"
    assert args[1] == 587


def test_send_email_success_uses_starttls(monkeypatch):
    _set_smtp_env(monkeypatch)
    smtp_cls, instance = _mock_smtp()
    with patch("backend.app.services.channels.email.smtplib.SMTP", smtp_cls):
        result = send_email("to@example.com", "到期提醒", "机器将到期")
    assert result == {"ok": True}
    smtp_cls.assert_called_once()
    assert smtp_cls.call_args[0][0] == "smtp.example.com"
    assert smtp_cls.call_args[0][1] == 587
    instance.starttls.assert_called_once()
    instance.login.assert_called_once_with("user@example.com", "s3cret-pass")
    instance.send_message.assert_called_once()
    names = [call[0] for call in instance.method_calls]
    assert names.index("starttls") < names.index("login")
    msg = instance.send_message.call_args[0][0]
    assert msg["To"] == "to@example.com"
    assert msg["Subject"] == "到期提醒"
    assert msg["From"] == "from@example.com"
    assert "机器将到期" in msg.get_content()


def test_smtp_failure_returns_error(monkeypatch):
    _set_smtp_env(monkeypatch)
    smtp_cls, instance = _mock_smtp()
    instance.send_message.side_effect = smtplib.SMTPException("relay denied")
    with patch("backend.app.services.channels.email.smtplib.SMTP", smtp_cls):
        result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "relay denied" in result["error"]


def test_error_redacts_password(monkeypatch):
    _set_smtp_env(monkeypatch)
    smtp_cls, instance = _mock_smtp()
    instance.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad s3cret-pass")
    with patch("backend.app.services.channels.email.smtplib.SMTP", smtp_cls):
        result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "s3cret-pass" not in result["error"]
