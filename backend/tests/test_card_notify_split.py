"""信用卡通知与资产通知分渠道。不访问外网。"""

from datetime import date
from unittest.mock import patch

from backend.app.schemas import SettingsIn
from backend.app.services.local_secrets import reset_cache, save_secrets
from backend.app.services.notify import dispatch, reset_sent_state
from backend.app.services.settings_svc import read_settings, write_settings
from backend.tests.test_renewal import _session

TODAY = date(2026, 12, 8)


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr("backend.app.services.notify.SENT_PATH", tmp_path / "sent.json")
    reset_sent_state()


def test_card_can_reuse_asset_channels(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    session = _session()
    write_settings(
        session,
        SettingsIn(
            notify_telegram_enabled=True,
            notify_telegram_chat_id="111",
            notify_email_enabled=True,
            notify_email_to="asset@example.com",
            notify_bark_enabled=True,
            card_telegram_chat_id="222",
        ),
    )
    save_secrets(
        {
            "telegram_bot_token": "asset-token",
            "card_telegram_bot_token": "card-token",
            "bark_device_key": "asset-device-key-123456",
            "bark_url": "https://api.day.app",
            "card_bark_device_key": "card-device-key-1234567",
            "card_bark_url": "https://card.example",
        }
    )
    reset_cache()
    assert read_settings(session).card_telegram_reuse is True

    with (
        patch("backend.app.services.channels.telegram.send_telegram", return_value={"ok": True}) as tg,
        patch("backend.app.services.channels.email.send_email", return_value={"ok": True}) as mail,
        patch("backend.app.services.channels.bark.send_bark", return_value={"ok": True}) as bark,
    ):
        result = dispatch(
            session,
            kind="card_upcoming",
            title="卡提醒",
            body="正文",
            target="card:1",
            today=TODAY,
            audience="card",
        )
    assert result["channels"].keys() == {"telegram", "email", "bark"}
    assert tg.call_args.args[0] == "111"
    assert "token" not in tg.call_args.kwargs
    mail.assert_called_once()
    assert bark.call_args.kwargs["secret_prefix"] == ""


def test_card_independent_telegram_and_bark_skip_asset_and_email(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    session = _session()
    write_settings(
        session,
        SettingsIn(
            notify_telegram_enabled=True,
            notify_telegram_chat_id="111",
            notify_email_enabled=True,
            notify_email_to="asset@example.com",
            notify_bark_enabled=True,
            card_telegram_reuse=False,
            card_email_reuse=False,
            card_bark_reuse=False,
            card_telegram_chat_id="222",
        ),
    )
    save_secrets(
        {
            "telegram_bot_token": "asset-token",
            "card_telegram_bot_token": "card-token",
            "bark_device_key": "asset-device-key-123456",
            "card_bark_device_key": "card-device-key-1234567",
            "card_bark_url": "https://card.example",
        }
    )
    reset_cache()

    with (
        patch("backend.app.services.channels.telegram.send_telegram", return_value={"ok": True}) as tg,
        patch("backend.app.services.channels.email.send_email", return_value={"ok": True}) as mail,
        patch("backend.app.services.channels.bark.send_bark", return_value={"ok": True}) as bark,
    ):
        result = dispatch(
            session,
            kind="card_upcoming",
            title="卡提醒",
            body="正文",
            target="card:9",
            today=TODAY,
            audience="card",
        )
    assert "email" not in result["channels"]
    mail.assert_not_called()
    assert tg.call_args.args[0] == "222"
    assert tg.call_args.kwargs["token"] == "card-token"
    assert tg.call_args.kwargs["proxy_channel"] == "card_telegram"
    assert bark.call_args.kwargs["secret_prefix"] == "card_"


def test_asset_dispatch_never_uses_card_bot(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    session = _session()
    write_settings(
        session,
        SettingsIn(
            notify_telegram_enabled=True,
            notify_telegram_chat_id="111",
            card_telegram_reuse=False,
            card_telegram_chat_id="222",
        ),
    )
    save_secrets({"card_telegram_bot_token": "card-token", "telegram_bot_token": "asset-token"})
    reset_cache()
    with patch("backend.app.services.channels.telegram.send_telegram", return_value={"ok": True}) as tg:
        dispatch(
            session,
            kind="upcoming",
            title="资产",
            body="正文",
            target="digest",
            today=TODAY,
        )
    assert tg.call_args.args[0] == "111"
    assert "token" not in tg.call_args.kwargs
    assert "proxy_channel" not in tg.call_args.kwargs
