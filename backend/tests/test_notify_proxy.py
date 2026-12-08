from unittest.mock import MagicMock, patch

from backend.app.services.channels.email import send_email
from backend.app.services.channels.proxy import channel_uses_proxy, proxy_settings, wrap_smtp_socket
from backend.app.services.channels.telegram import send_telegram
from backend.app.services.local_secrets import reset_cache, save_secrets
from backend.tests.test_telegram_channel import _CHAT_ID, _TOKEN, _ok_response


def _enable_http_proxy(**extra):
    payload = {
        "proxy_enabled": "1",
        "proxy_type": "http",
        "proxy_host": "127.0.0.1",
        "proxy_port": "7890",
        "telegram_use_proxy": "1",
        "email_use_proxy": "0",
    }
    payload.update(extra)
    save_secrets(payload)
    reset_cache()


def test_proxy_off_when_disabled():
    save_secrets({"proxy_enabled": "0", "proxy_host": "127.0.0.1"})
    reset_cache()
    assert proxy_settings() is None
    assert channel_uses_proxy("telegram") is False


def test_telegram_defaults_to_proxy_when_enabled():
    _enable_http_proxy()
    assert channel_uses_proxy("telegram") is True
    assert channel_uses_proxy("email") is False


def test_telegram_can_opt_out_of_proxy():
    _enable_http_proxy(telegram_use_proxy="0")
    assert channel_uses_proxy("telegram") is False


def test_telegram_send_uses_proxy_opener(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    _enable_http_proxy(telegram_bot_token=_TOKEN)
    opener = MagicMock()
    opener.open.return_value = _ok_response()
    with patch(
        "backend.app.services.channels.proxy.urllib.request.build_opener",
        return_value=opener,
    ) as build:
        with patch("backend.app.services.channels.telegram.urllib.request.urlopen") as urlopen:
            result = send_telegram(_CHAT_ID, "到期提醒")
    assert result == {"ok": True}
    urlopen.assert_not_called()
    opener.open.assert_called_once()
    build.assert_called_once()
    handler = build.call_args[0][0]
    assert handler.proxies["https"].startswith("http://127.0.0.1:7890")


def test_telegram_send_direct_when_channel_off(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    _enable_http_proxy(telegram_use_proxy="0")
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        return_value=_ok_response(),
    ) as urlopen:
        with patch("backend.app.services.channels.proxy.urllib.request.build_opener") as build:
            result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": True}
    urlopen.assert_called_once()
    build.assert_not_called()


def test_email_http_proxy_returns_error(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "user@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "s3cret-pass")
    _enable_http_proxy(email_use_proxy="1")
    result = send_email("to@example.com", "主题", "正文")
    assert result["ok"] is False
    assert "SOCKS5" in result["error"]


def test_email_wrap_skips_when_not_enabled():
    _enable_http_proxy()
    assert wrap_smtp_socket("smtp.example.com", 587, 30) is None
