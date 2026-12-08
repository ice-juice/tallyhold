import json
import urllib.error
from io import BytesIO
from unittest.mock import MagicMock, patch

from backend.app.services.channels.telegram import list_recent_chats, send_telegram

_TOKEN = "test-bot-token-do-not-leak"
_CHAT_ID = "123456789"


def _ok_response(payload: dict | None = None):
    body = json.dumps(payload or {"ok": True, "result": {"message_id": 1}}).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_missing_token_returns_error(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with patch("backend.app.services.channels.telegram.urllib.request.urlopen") as urlopen:
        result = send_telegram(_CHAT_ID, "hello")
    assert result["ok"] is False
    assert "TELEGRAM_BOT_TOKEN" in result["error"]
    urlopen.assert_not_called()


def test_blank_token_returns_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "   ")
    with patch("backend.app.services.channels.telegram.urllib.request.urlopen") as urlopen:
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "未配置 TELEGRAM_BOT_TOKEN"}
    urlopen.assert_not_called()


def test_missing_chat_id_returns_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch("backend.app.services.channels.telegram.urllib.request.urlopen") as urlopen:
        assert send_telegram("", "hello")["ok"] is False
        assert send_telegram("   ", "hello")["ok"] is False
        assert send_telegram(None, "hello")["ok"] is False  # type: ignore[arg-type]
    urlopen.assert_not_called()


def test_send_success_calls_send_message(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["body"] = request.data
        captured["content_type"] = request.get_header("Content-type")
        captured["timeout"] = timeout
        return _ok_response()

    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=fake_urlopen,
    ):
        result = send_telegram(_CHAT_ID, "到期提醒")

    assert result == {"ok": True}
    assert captured["url"] == f"https://api.telegram.org/bot{_TOKEN}/sendMessage"
    assert captured["method"] == "POST"
    assert "application/json" in captured["content_type"]
    assert captured["timeout"] == 15
    payload = json.loads(captured["body"].decode("utf-8"))
    assert payload == {"chat_id": _CHAT_ID, "text": "到期提醒"}


def test_api_ok_false_returns_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        return_value=_ok_response({"ok": False, "description": "chat not found"}),
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "chat not found"}


def test_http_error_with_telegram_body(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    http_err = urllib.error.HTTPError(
        url="https://api.telegram.org/botHIDDEN/sendMessage",
        code=400,
        msg="Bad Request",
        hdrs=None,
        fp=BytesIO(
            json.dumps(
                {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
            ).encode("utf-8")
        ),
    )
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=http_err,
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "Bad Request: chat not found", "error_code": 400}


def test_http_error_without_json_body(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    http_err = urllib.error.HTTPError(
        url="https://api.telegram.org/botHIDDEN/sendMessage",
        code=502,
        msg="Bad Gateway",
        hdrs=None,
        fp=BytesIO(b"<html>upstream</html>"),
    )
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=http_err,
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "HTTP 502", "error_code": 502}


def test_network_error_returns_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=urllib.error.URLError("name or service not known"),
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result["ok"] is False
    assert "网络错误" in result["error"]


def test_timeout_returns_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=TimeoutError(),
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "请求超时"}


def test_error_message_never_contains_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=urllib.error.URLError(
            f"https://api.telegram.org/bot{_TOKEN}/sendMessage failed"
        ),
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result["ok"] is False
    assert _TOKEN not in result["error"]
    assert "***" in result["error"]


def test_invalid_json_response(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    resp = MagicMock()
    resp.read.return_value = b"not-json"
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        return_value=resp,
    ):
        result = send_telegram(_CHAT_ID, "hello")
    assert result == {"ok": False, "error": "接口返回无法解析"}


def test_list_recent_chats_dedupes_and_labels(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    payload = {
        "ok": True,
        "result": [
            {
                "update_id": 1,
                "message": {
                    "chat": {
                        "id": 123456789,
                        "type": "private",
                        "first_name": "Ada",
                        "username": "ada",
                    }
                },
            },
            {
                "update_id": 2,
                "message": {
                    "chat": {
                        "id": 123456789,
                        "type": "private",
                        "first_name": "Ada",
                    }
                },
            },
            {
                "update_id": 3,
                "my_chat_member": {
                    "chat": {"id": -100111, "type": "supergroup", "title": "运维群"}
                },
            },
        ],
    }
    captured = {"urls": []}

    def fake_urlopen(request, timeout=None):
        captured["urls"].append(request.full_url)
        captured["method"] = request.get_method()
        if "getMe" in request.full_url:
            return _ok_response({"ok": True, "result": {"id": 1, "username": "assetbot", "first_name": "Bot"}})
        return _ok_response(payload)

    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=fake_urlopen,
    ):
        result = list_recent_chats(wait=False)

    assert result["ok"] is True
    assert captured["method"] == "GET"
    assert any("/getUpdates" in url for url in captured["urls"])
    assert f"/bot{_TOKEN}/getUpdates" in captured["urls"][-1]
    assert result["chats"] == [
        {"id": "123456789", "type": "private", "type_label": "私聊", "title": "Ada (@ada)"},
        {"id": "-100111", "type": "supergroup", "type_label": "超级群", "title": "运维群"},
    ]


def test_list_recent_chats_empty(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)

    def fake_urlopen(request, timeout=None):
        if "getMe" in request.full_url:
            return _ok_response({"ok": True, "result": {"id": 1, "username": "assetbot"}})
        return _ok_response({"ok": True, "result": []})

    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=fake_urlopen,
    ):
        result = list_recent_chats(wait=False)
    assert result["ok"] is True
    assert result["chats"] == []
    assert result["bot"]["username"] == "assetbot"
    assert "/start@assetbot" in result["hint"]


def test_list_recent_chats_resolves_public_username(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)

    def fake_urlopen(request, timeout=None):
        if "getChat" in request.full_url:
            return _ok_response(
                {"ok": True, "result": {"id": -100222, "type": "supergroup", "title": "公开群", "username": "pub"}}
            )
        if "getMe" in request.full_url:
            return _ok_response({"ok": True, "result": {"id": 1, "username": "assetbot"}})
        return _ok_response({"ok": True, "result": []})

    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        side_effect=fake_urlopen,
    ):
        result = list_recent_chats(query="@pub", wait=False)
    assert result["ok"] is True
    assert result["chats"][0]["id"] == "-100222"
    assert result["chats"][0]["title"] == "公开群"


def test_list_recent_chats_missing_token(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with patch("backend.app.services.channels.telegram.urllib.request.urlopen") as urlopen:
        result = list_recent_chats()
    assert result["ok"] is False
    urlopen.assert_not_called()


def test_list_recent_chats_webhook_conflict(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", _TOKEN)
    with patch(
        "backend.app.services.channels.telegram.urllib.request.urlopen",
        return_value=_ok_response(
            {"ok": False, "description": "Conflict: can't use getUpdates method while webhook is active"}
        ),
    ):
        result = list_recent_chats()
    assert result["ok"] is False
    assert "Webhook" in result["error"]
    assert _TOKEN not in result["error"]
