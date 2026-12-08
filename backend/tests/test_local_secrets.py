from pathlib import Path

from backend.app.services.local_secrets import (
    get_secret,
    load_secrets,
    public_status,
    reset_cache,
    save_secrets,
)
from backend.app.services.notify import missing_channel_secrets


def _prep(tmp_path: Path, monkeypatch):
    path = tmp_path / "secrets.enc"
    monkeypatch.setenv("ASSET_SECRETS_PATH", str(path))
    reset_cache()
    return path


def test_roundtrip_encrypt_and_load(tmp_path, monkeypatch):
    path = _prep(tmp_path, monkeypatch)
    save_secrets(
        {
            "telegram_bot_token": "tok-abc",
            "smtp_host": "smtp.example.com",
            "smtp_port": "587",
            "smtp_user": "a@b.com",
            "smtp_password": "s3cret",
            "smtp_from": "noreply@b.com",
        },
        path=path,
    )
    raw = path.read_text(encoding="utf-8")
    assert "tok-abc" not in raw
    assert "s3cret" not in raw
    reset_cache()
    data = load_secrets(path)
    assert data["telegram_bot_token"] == "tok-abc"
    assert data["smtp_password"] == "s3cret"
    assert get_secret("smtp_host") == "smtp.example.com"


def test_blank_token_keeps_previous(tmp_path, monkeypatch):
    path = _prep(tmp_path, monkeypatch)
    save_secrets({"telegram_bot_token": "keep-me"}, path=path)
    save_secrets({"telegram_bot_token": "", "smtp_host": "h"}, path=path)
    assert load_secrets(path)["telegram_bot_token"] == "keep-me"
    assert load_secrets(path)["smtp_host"] == "h"


def test_public_status_masks_secrets(tmp_path, monkeypatch):
    path = _prep(tmp_path, monkeypatch)
    save_secrets(
        {
            "telegram_bot_token": "hidden",
            "smtp_password": "pw",
            "smtp_host": "h",
            "proxy_password": "proxy-secret",
            "proxy_enabled": "1",
            "proxy_type": "socks5",
            "proxy_host": "127.0.0.1",
            "proxy_port": "7890",
            "telegram_use_proxy": "1",
            "email_use_proxy": "0",
        },
        path=path,
    )
    status = public_status()
    assert status["telegram_bot_token_set"] is True
    assert status["smtp_password_set"] is True
    assert status["smtp_host"] == "h"
    assert status["proxy_enabled"] is True
    assert status["proxy_type"] == "socks5"
    assert status["proxy_host"] == "127.0.0.1"
    assert status["proxy_password_set"] is True
    assert status["telegram_use_proxy"] is True
    assert status["email_use_proxy"] is False
    assert "hidden" not in str(status)
    assert "pw" not in str(status)
    assert "proxy-secret" not in str(status)


def test_blank_proxy_password_keeps_previous(tmp_path, monkeypatch):
    path = _prep(tmp_path, monkeypatch)
    save_secrets({"proxy_password": "keep-proxy"}, path=path)
    save_secrets({"proxy_password": "", "proxy_host": "10.0.0.1"}, path=path)
    data = load_secrets(path)
    assert data["proxy_password"] == "keep-proxy"
    assert data["proxy_host"] == "10.0.0.1"


def test_missing_secrets_reads_local_file(tmp_path, monkeypatch):
    _prep(tmp_path, monkeypatch)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert missing_channel_secrets("telegram")
    save_secrets({"telegram_bot_token": "from-file"})
    reset_cache()
    assert missing_channel_secrets("telegram") == []
