import json
import urllib.error
from datetime import date
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from sqlmodel import select

from backend.app.models import NotifyLog
from backend.app.routers.notify import NotifyTestIn, notify_test
from backend.app.schemas import SettingsIn
from backend.app.services.channels.bark import encrypt_bytes, send_bark
from backend.app.services.local_secrets import load_secrets, public_status, reset_cache, save_secrets
from backend.app.services.notify import dispatch, reset_sent_state
from backend.app.services.settings_svc import read_settings, write_settings
from backend.tests.test_renewal import _session


@pytest.fixture(autouse=True)
def _isolate_notify_dedupe(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()
    yield
    reset_sent_state()

_KEY = "device-key-abcdefghij"
_ENC_KEY = "12345678901234567890123456789012"
_AUTH_PASSWORD = "bark-auth-secret"


def _response(payload, status=200):
    body = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.status = status
    resp.getcode.return_value = status
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _http_error(code, payload):
    raw = json.dumps(payload).encode("utf-8")
    return urllib.error.HTTPError("https://api.day.app/push", code, "error", hdrs=None, fp=BytesIO(raw))


def _enable_bark(session, **extra):
    write_settings(session, SettingsIn(notify_bark_enabled=True, notify_telegram_enabled=False, notify_email_enabled=False))
    payload = {"bark_device_key": _KEY, "bark_url": "https://api.day.app", "bark_group": "billing"}
    payload.update(extra)
    save_secrets(payload)
    reset_cache()


def test_missing_key_does_not_send():
    save_secrets({"bark_url": "https://api.day.app", "bark_device_key": ""})
    reset_cache()
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        result = send_bark("标题", "正文")
    assert result["ok"] is False
    assert "设备 Key" in result["error"]
    urlopen.assert_not_called()


def test_send_success_requires_http_and_json_code():
    save_secrets({"bark_device_key": _KEY, "bark_group": "billing", "bark_level": "critical"})
    reset_cache()
    captured = {}

    def fake_open(request, timeout=15):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success", "timestamp": 1710000000})

    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        result = send_bark("编码测试", "https://a/b/c?x=1+2", group=None)
    assert result == {"ok": True}
    assert captured["url"] == "https://api.day.app/push"
    assert _KEY not in captured["url"]
    # 写死期望值而不引用常量：这是发到 Bark 服务端的报文内容，改动要显式可见。
    assert captured["headers"]["User-agent"] == "TallyHold-Bark/1.0"
    assert "Mozilla" not in captured["headers"]["User-agent"]
    body = captured["body"]
    assert body["device_key"] == _KEY
    assert body["title"] == "编码测试"
    assert body["body"] == "https://a/b/c?x=1+2"
    assert body["group"] == "billing"
    assert body["level"] == "active"
    assert "id" not in body


def test_http_200_with_bad_code_is_failure_and_hides_key():
    save_secrets({"bark_device_key": _KEY})
    reset_cache()
    with patch(
        "backend.app.services.channels.bark.urllib.request.urlopen",
        return_value=_response({"code": 400, "message": f"invalid {_KEY}"}),
    ) as urlopen:
        result = send_bark("标题", "正文")
    assert result["ok"] is False
    assert _KEY not in result["error"]
    assert urlopen.call_count == 1


def test_http_400_is_not_retried():
    save_secrets({"bark_device_key": _KEY})
    reset_cache()
    with (
        patch(
            "backend.app.services.channels.bark.urllib.request.urlopen",
            side_effect=_http_error(400, {"code": 400, "message": f"no device {_KEY}"}),
        ) as urlopen,
        patch("backend.app.services.channels.bark.time.sleep") as sleep,
    ):
        result = send_bark("标题", "正文")
    assert result["ok"] is False
    assert _KEY not in result["error"]
    assert urlopen.call_count == 1
    sleep.assert_not_called()


def test_http_503_retries_then_succeeds():
    save_secrets({"bark_device_key": _KEY})
    reset_cache()
    with (
        patch(
            "backend.app.services.channels.bark.urllib.request.urlopen",
            side_effect=[
                _http_error(503, {"code": 503, "message": "busy"}),
                _response({"code": 200, "message": "success"}),
            ],
        ) as urlopen,
        patch("backend.app.services.channels.bark.time.sleep") as sleep,
    ):
        result = send_bark("标题", "正文")
    assert result == {"ok": True}
    assert urlopen.call_count == 2
    sleep.assert_called_once()


def test_encrypted_push_has_no_plaintext_body():
    save_secrets(
        {
            "bark_device_key": _KEY,
            "bark_encrypt": "1",
            "bark_cipher": "aes256-gcm",
            "bark_encryption_key": _ENC_KEY,
            "bark_icon": "https://cdn.example.com/icon.png",
            "bark_sound": "minuet.caf",
        }
    )
    reset_cache()
    captured = {}

    def fake_open(request, timeout=15):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success"})

    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        result = send_bark("验证码", "机密正文 123456")
    assert result == {"ok": True}
    body = captured["body"]
    assert set(body) == {"device_key", "ciphertext", "iv"}
    assert "机密正文" not in json.dumps(body)
    assert "验证码" not in json.dumps(body)
    assert len(body["iv"]) == 12
    raw = __import__("base64").b64decode(body["ciphertext"])
    plain = AESGCM(_ENC_KEY.encode("ascii")).decrypt(body["iv"].encode("ascii"), raw, None)
    decoded = json.loads(plain)
    assert decoded["body"] == "机密正文 123456"
    assert decoded["sound"] == "minuet"
    assert _KEY not in captured["url"]


def test_aes128_cbc_matches_bark_openssl_example():
    ciphertext = encrypt_bytes(
        b'{"body": "test", "sound": "birdsong"}',
        "1234567890123456",
        "aes128-cbc",
        "1234567890123456",
    )
    assert ciphertext == "+aPt5cwN9GbTLLSFri60l3h1X00u/9j1FENfWiTxhNHVLGU+XoJ15JJG5W/d/yf0"


def test_send_uses_device_keys_for_multiple_devices():
    second = "second-key-klmnopqrst"
    save_secrets({"bark_device_key": f"{_KEY}\n{second}", "bark_group": "billing"})
    reset_cache()
    captured = {}

    def fake_open(request, timeout=15):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success"})

    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        result = send_bark("标题", "正文")
    assert result == {"ok": True}
    assert captured["body"]["device_keys"] == [_KEY, second]
    assert "device_key" not in captured["body"]
    assert _KEY not in captured["body"]["title"]


def test_public_status_masks_every_device_key():
    second = "second-key-klmnopqrst"
    save_secrets({"bark_device_key": f"{_KEY}\nhttps://api.day.app/{second}", "bark_url": f"https://api.day.app/{_KEY}"})
    reset_cache()
    status = public_status()
    assert status["bark_device_key_set"] is True
    assert [item["mask"] for item in status["bark_device_keys"]] == ["devi…ghij", "seco…qrst"]
    assert _KEY not in str(status)
    assert second not in str(status)
    assert status["bark_url"] == "https://api.day.app"


def test_device_key_list_keeps_adds_and_can_clear():
    from backend.app.routers.notify import BarkDeviceKeyIn, NotifySecretsIn, put_secrets

    save_secrets({"bark_device_key": _KEY})
    reset_cache()
    added = "added-key-uvwxyz1234"
    status = put_secrets(
        NotifySecretsIn(
            bark_device_keys=[
                BarkDeviceKeyIn(keep=0),
                BarkDeviceKeyIn(key=f"{added}, https://api.day.app/third-key-1234567890"),
            ]
        )
    )
    stored = load_secrets()["bark_device_key"].splitlines()
    assert stored == [_KEY, added, "third-key-1234567890"]
    assert len(status["bark_device_keys"]) == 3
    assert _KEY not in str(status)
    cleared = put_secrets(NotifySecretsIn(bark_device_keys=[]))
    assert load_secrets()["bark_device_key"] == ""
    assert cleared["bark_device_keys"] == []
    assert cleared["bark_device_key_set"] is False


def test_public_status_hides_bark_secrets():
    save_secrets(
        {
            "bark_url": f"https://api.day.app/{_KEY}",
            "bark_device_key": _KEY,
            "bark_encryption_key": _ENC_KEY,
            "bark_auth_user": "pusher",
            "bark_auth_password": _AUTH_PASSWORD,
            "bark_title": "续费",
            "bark_group": "billing",
            "bark_encrypt": "1",
            "bark_cipher": "aes256-gcm",
            "bark_use_proxy": "1",
        }
    )
    reset_cache()
    status = public_status()
    dumped = json.dumps(status, ensure_ascii=False)
    assert _KEY not in dumped
    assert _ENC_KEY not in dumped
    assert _AUTH_PASSWORD not in dumped
    assert status["bark_device_key_set"] is True
    assert status["bark_encryption_key_set"] is True
    assert status["bark_auth_password_set"] is True
    assert status["bark_auth_user"] == "pusher"
    assert status["bark_url"] == "https://api.day.app"
    assert status["bark_encrypt"] is True
    assert status["bark_use_proxy"] is True
    assert load_secrets()["bark_device_key"] == _KEY


def test_blank_bark_secrets_keep_previous():
    save_secrets({"bark_device_key": _KEY, "bark_encryption_key": _ENC_KEY, "bark_auth_password": _AUTH_PASSWORD})
    save_secrets({"bark_device_key": "", "bark_encryption_key": "", "bark_auth_password": "", "bark_group": "ops"})
    data = load_secrets()
    assert data["bark_device_key"] == _KEY
    assert data["bark_encryption_key"] == _ENC_KEY
    assert data["bark_auth_password"] == _AUTH_PASSWORD
    assert data["bark_group"] == "ops"


def test_dispatch_without_key_does_not_send():
    session = _session()
    write_settings(session, SettingsIn(notify_bark_enabled=True, notify_telegram_enabled=False, notify_email_enabled=False))
    save_secrets({"bark_device_key": ""})
    reset_cache()
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        result = dispatch(session, kind="threshold", title="余额低于阈值", body="正文", target="account:9", today=date(2026, 10, 3))
    assert result.get("skipped") is True
    assert result.get("reason") == "no_channel"
    urlopen.assert_not_called()
    assert session.exec(select(NotifyLog)).all() == []


def test_dispatch_success_and_failure_write_bark_log():
    session = _session()
    _enable_bark(session)
    with patch("backend.app.services.channels.bark.urllib.request.urlopen", return_value=_response({"code": 200, "message": "success"})):
        ok = dispatch(session, kind="upcoming", title="续费提醒", body="今日 1 台", target="digest", today=date(2026, 10, 3))
    assert ok.get("ok") is True
    assert "bark" in ok["channels"]
    rows = session.exec(select(NotifyLog)).all()
    assert len(rows) == 1
    assert rows[0].channel == "bark"
    assert rows[0].ok is True
    assert _KEY not in (rows[0].target_summary or "")
    assert rows[0].target_summary.startswith("key=")

    with patch(
        "backend.app.services.channels.bark.urllib.request.urlopen",
        side_effect=_http_error(400, {"code": 400, "message": f"bad {_KEY}"}),
    ):
        failed = dispatch(session, kind="gap", title="余额缺口", body=f"缺口正文 {_KEY}", target="account:3", today=date(2026, 10, 3))
    assert failed.get("ok") is False
    rows = session.exec(select(NotifyLog).order_by(NotifyLog.id)).all()
    assert len(rows) == 2
    assert rows[1].channel == "bark"
    assert rows[1].ok is False
    assert _KEY not in (rows[1].error or "")
    assert _KEY not in (rows[1].body or "")
    assert "***" in (rows[1].error or "")


def test_notify_test_missing_disabled_and_upstream(monkeypatch):
    session = _session()
    write_settings(session, SettingsIn(notify_bark_enabled=False))
    save_secrets({"bark_device_key": _KEY})
    reset_cache()
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as exc:
            notify_test(NotifyTestIn(channel="bark"), session)
    assert exc.value.status_code == 400
    urlopen.assert_not_called()

    _enable_bark(session)
    save_secrets({"bark_device_key": ""}, keep_blank=False)
    reset_cache()
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as missing:
            notify_test(NotifyTestIn(channel="bark"), session)
    assert missing.value.status_code == 400
    urlopen.assert_not_called()

    _enable_bark(session)
    captured = {}

    def fake_open(request, timeout=15):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success"})

    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        out = notify_test(NotifyTestIn(channel="bark"), session)
    assert out == {"ok": True, "channel": "bark"}
    assert captured["body"]["group"] == "integration-test"

    with patch(
        "backend.app.services.channels.bark.urllib.request.urlopen",
        side_effect=_http_error(401, {"code": 401, "message": f"auth {_AUTH_PASSWORD}"}),
    ):
        save_secrets({"bark_auth_user": "pusher", "bark_auth_password": _AUTH_PASSWORD})
        reset_cache()
        with pytest.raises(HTTPException) as upstream:
            notify_test(NotifyTestIn(channel="bark"), session)
    assert upstream.value.status_code == 502
    assert _KEY not in str(upstream.value.detail)
    assert _AUTH_PASSWORD not in str(upstream.value.detail)


def test_notify_test_uses_unsaved_form_without_clearing_key():
    session = _session()
    write_settings(session, SettingsIn(notify_bark_enabled=False))
    save_secrets({"bark_device_key": _KEY, "bark_url": "https://saved.example"})
    reset_cache()
    captured = {}

    def fake_open(request, timeout=15):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success"})

    draft_url = "https://bark.example.test"
    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        out = notify_test(
            NotifyTestIn(
                channel="bark",
                bark_enabled=True,
                bark_url=draft_url,
                bark_device_keys=[{"keep": 0}],
            ),
            session,
        )
    assert out == {"ok": True, "channel": "bark"}
    assert captured["url"] == f"{draft_url}/push"
    assert captured["body"]["device_key"] == _KEY
    assert captured["body"]["group"] == "integration-test"
    assert read_settings(session).notify_bark_enabled is False
    stored = load_secrets()
    assert stored["bark_device_key"] == _KEY
    assert stored["bark_url"] == "https://saved.example"
    rows = session.exec(select(NotifyLog)).all()
    assert rows and rows[-1].ok is True
    assert _KEY not in (rows[-1].target_summary or "")

    _enable_bark(session)
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as disabled:
            notify_test(
                NotifyTestIn(
                    channel="bark",
                    bark_enabled=False,
                    bark_url=draft_url,
                    bark_device_keys=[{"keep": 0}],
                ),
                session,
            )
    assert disabled.value.status_code == 400
    assert disabled.value.detail == "未启用 Bark 通知"
    urlopen.assert_not_called()

    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as missing_key:
            notify_test(
                NotifyTestIn(channel="bark", bark_enabled=True, bark_url=draft_url, bark_device_keys=[]),
                session,
            )
    assert missing_key.value.status_code == 400
    assert missing_key.value.detail == "未配置 Bark 设备 Key"
    assert "未启用" not in str(missing_key.value.detail)
    urlopen.assert_not_called()

    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as missing_url:
            notify_test(
                NotifyTestIn(
                    channel="bark",
                    bark_enabled=True,
                    bark_url="  ",
                    bark_device_keys=[{"keep": 0}],
                ),
                session,
            )
    assert missing_url.value.detail == "未配置 Bark 服务器地址"
    urlopen.assert_not_called()

    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as both:
            notify_test(
                NotifyTestIn(channel="bark", bark_enabled=True, bark_url="", bark_device_keys=[]),
                session,
            )
    assert both.value.detail == "未配置 Bark 设备 Key；未配置 Bark 服务器地址"
    urlopen.assert_not_called()


def test_notify_test_rejects_insecure_bark_url():
    session = _session()
    write_settings(session, SettingsIn(notify_bark_enabled=False))
    save_secrets({"bark_device_key": _KEY, "bark_url": "https://saved.example"})
    reset_cache()
    typed = "typed-device-key-zzzz"
    with patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen:
        with pytest.raises(HTTPException) as insecure:
            notify_test(
                NotifyTestIn(
                    channel="bark",
                    bark_enabled=True,
                    bark_url="http://insecure.example",
                    bark_device_keys=[{"key": typed}],
                ),
                session,
            )
    assert insecure.value.detail == "Bark 服务器地址必须是 HTTPS"
    urlopen.assert_not_called()
    assert load_secrets()["bark_device_key"] == _KEY

    captured = {}

    def fake_open(request, timeout=15):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _response({"code": 200, "message": "success"})

    with patch("backend.app.services.channels.bark.urllib.request.urlopen", side_effect=fake_open):
        notify_test(
            NotifyTestIn(
                channel="bark",
                bark_enabled=True,
                bark_url="https://draft.example",
                bark_device_keys=[{"key": typed}],
            ),
            session,
        )
    assert captured["body"]["device_key"] == typed
    assert load_secrets()["bark_device_key"] == _KEY
    assert typed not in (session.exec(select(NotifyLog)).all()[-1].target_summary or "")


def test_bark_uses_proxy_opener():
    save_secrets(
        {
            "bark_device_key": _KEY,
            "bark_use_proxy": "1",
            "proxy_enabled": "1",
            "proxy_type": "http",
            "proxy_host": "127.0.0.1",
            "proxy_port": "7890",
        }
    )
    reset_cache()
    opener = MagicMock()
    opener.open.return_value = _response({"code": 200, "message": "success"})
    with (
        patch("backend.app.services.channels.proxy.urllib.request.build_opener", return_value=opener) as build,
        patch("backend.app.services.channels.bark.urllib.request.urlopen") as urlopen,
    ):
        result = send_bark("标题", "正文")
    assert result == {"ok": True}
    urlopen.assert_not_called()
    opener.open.assert_called_once()
    handler = build.call_args[0][0]
    assert handler.proxies["https"].startswith("http://127.0.0.1:7890")
