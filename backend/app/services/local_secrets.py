"""本机加密密钥文件。Windows 用 DPAPI 绑定当前用户；其它环境用本地随机钥。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import sys
from pathlib import Path
from typing import Any

from backend.app.config import DATA_DIR

logger = logging.getLogger(__name__)

SECRETS_PATH = DATA_DIR / "secrets.enc"
KEY_PATH = DATA_DIR / ".local.key"
_CACHE: dict[str, str] | None = None

SECRET_KEYS = (
    "telegram_bot_token",
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password",
    "smtp_from",
    "proxy_enabled",
    "proxy_type",
    "proxy_host",
    "proxy_port",
    "proxy_user",
    "proxy_password",
    "telegram_use_proxy",
    "email_use_proxy",
    "bark_url",
    "bark_device_key",
    "bark_title",
    "bark_group",
    "bark_icon",
    "bark_sound",
    "bark_level",
    "bark_encrypt",
    "bark_cipher",
    "bark_encryption_key",
    "bark_auth_user",
    "bark_auth_password",
    "bark_use_proxy",
    "card_telegram_bot_token",
    "card_telegram_use_proxy",
    "card_bark_url",
    "card_bark_device_key",
    "card_bark_title",
    "card_bark_group",
    "card_bark_icon",
    "card_bark_sound",
    "card_bark_level",
    "card_bark_encrypt",
    "card_bark_cipher",
    "card_bark_encryption_key",
    "card_bark_auth_user",
    "card_bark_auth_password",
    "card_bark_use_proxy",
)

_KEEP_BLANK_KEYS = (
    "telegram_bot_token",
    "smtp_password",
    "proxy_password",
    "bark_device_key",
    "bark_encryption_key",
    "bark_auth_password",
    "card_telegram_bot_token",
    "card_bark_device_key",
    "card_bark_encryption_key",
    "card_bark_auth_password",
)


def normalize_bark_server(url: str, device_key: str = "") -> str:
    """Bark 服务器根地址。去掉路径里的设备 Key、账号和查询串，避免 GET 回传密钥。"""
    from urllib.parse import urlsplit

    text = (url or "").strip()
    if not text:
        return "https://api.day.app"
    parts = urlsplit(text)
    scheme = (parts.scheme or "").lower()
    host = parts.hostname
    key = (device_key or "").strip()
    if scheme != "https" or not host:
        cleaned = text
        if key and key in cleaned:
            cleaned = cleaned.replace(key, "")
        return cleaned.strip().rstrip("/")
    port = parts.port
    netloc = host if port in (None, 443) else f"{host}:{port}"
    segments = [seg for seg in (parts.path or "").split("/") if seg]
    if key:
        segments = [seg for seg in segments if seg != key]
    path = "/" + "/".join(segments) if segments else ""
    return f"https://{netloc}{path}".rstrip("/")


def as_bool(value: str, default: bool = False) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return default
    return text in ("1", "true", "yes", "on")


def _empty() -> dict[str, str]:
    return {key: "" for key in SECRET_KEYS}


def _normalize(raw: dict[str, Any] | None) -> dict[str, str]:
    data = _empty()
    if not isinstance(raw, dict):
        return data
    for key in SECRET_KEYS:
        val = raw.get(key)
        data[key] = "" if val is None else str(val)
    return data


def _dpapi_protect(plain: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(plain, len(plain))
    blob_in = DATA_BLOB(len(plain), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptProtectData 失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(blob: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(blob, len(blob))
    blob_in = DATA_BLOB(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptUnprotectData 失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _local_key() -> bytes:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if KEY_PATH.exists():
        return KEY_PATH.read_bytes()
    key = secrets.token_bytes(32)
    KEY_PATH.write_bytes(key)
    try:
        KEY_PATH.chmod(0o600)
    except OSError:
        pass
    return key


def _xor_stream(data: bytes, key: bytes) -> bytes:
    stream = hashlib.pbkdf2_hmac("sha256", key, b"asset-manager-secrets", 20000, dklen=len(data) or 1)
    return bytes(a ^ b for a, b in zip(data, stream))


def _file_protect(plain: bytes) -> bytes:
    key = _local_key()
    cipher = _xor_stream(plain, key)
    mac = hmac.new(key, cipher, hashlib.sha256).digest()
    return mac + cipher


def _file_unprotect(blob: bytes) -> bytes:
    if len(blob) < 32:
        raise ValueError("密文过短")
    key = _local_key()
    mac, cipher = blob[:32], blob[32:]
    expect = hmac.new(key, cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expect):
        raise ValueError("本地密钥校验失败")
    return _xor_stream(cipher, key)


def _encrypt_bytes(plain: bytes) -> dict[str, str]:
    if sys.platform == "win32":
        try:
            packed = _dpapi_protect(plain)
            return {"alg": "dpapi", "data": base64.b64encode(packed).decode("ascii")}
        except OSError:
            logger.warning("DPAPI 不可用，改用本机密钥文件")
    packed = _file_protect(plain)
    return {"alg": "local", "data": base64.b64encode(packed).decode("ascii")}


def _decrypt_bytes(envelope: dict[str, Any]) -> bytes:
    alg = str(envelope.get("alg") or "")
    raw = base64.b64decode(str(envelope.get("data") or ""))
    if alg == "dpapi":
        return _dpapi_unprotect(raw)
    if alg == "local":
        return _file_unprotect(raw)
    raise ValueError(f"未知加密算法: {alg}")


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def secrets_path() -> Path:
    override = (os.environ.get("ASSET_SECRETS_PATH") or "").strip()
    return Path(override) if override else SECRETS_PATH


def load_secrets(path: Path | None = None) -> dict[str, str]:
    global _CACHE
    target = path or secrets_path()
    if not target.exists():
        _CACHE = _empty()
        return dict(_CACHE)
    try:
        envelope = json.loads(target.read_text(encoding="utf-8"))
        plain = _decrypt_bytes(envelope)
        _CACHE = _normalize(json.loads(plain.decode("utf-8")))
    except Exception:
        logger.exception("读取本地加密配置失败")
        _CACHE = _empty()
    return dict(_CACHE)


def parse_bark_device_keys(text: str) -> list[str]:
    """设备 Key 列表。支持换行、逗号，以及从首页 URL 里取出末尾 Key。"""
    raw = (text or "").strip()
    if not raw:
        return []
    keys: list[str] = []
    seen: set[str] = set()
    for part in raw.replace(";", "\n").replace(",", "\n").splitlines():
        key = _extract_bark_key(part)
        if not key or key in seen:
            continue
        seen.add(key)
        keys.append(key)
    return keys


def mask_bark_key(key: str) -> str:
    text = (key or "").strip()
    if len(text) < 12:
        return "***"
    return f"{text[:4]}…{text[-4:]}"


def _extract_bark_key(part: str) -> str:
    from urllib.parse import urlsplit

    text = (part or "").strip().strip("/")
    if not text:
        return ""
    if "://" in text:
        path = urlsplit(text).path.strip("/")
        return path.split("/")[-1] if path else ""
    if "/" in text:
        return text.split("/")[-1]
    return text


def save_secrets(
    updates: dict[str, Any],
    *,
    path: Path | None = None,
    keep_blank: bool = True,
    force: set[str] | None = None,
) -> dict[str, str]:
    current = load_secrets(path)
    merged = dict(current)
    forced = force or set()
    for key in SECRET_KEYS:
        if key not in updates:
            continue
        val = updates.get(key)
        text = "" if val is None else str(val)
        if keep_blank and text == "" and key in _KEEP_BLANK_KEYS and key not in forced:
            continue
        merged[key] = text
    target = path or secrets_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    envelope = {"v": 1, **_encrypt_bytes(json.dumps(merged, ensure_ascii=False).encode("utf-8"))}
    target.write_text(json.dumps(envelope, ensure_ascii=False), encoding="utf-8")
    global _CACHE
    _CACHE = merged
    return dict(merged)


def get_secret(key: str) -> str:
    global _CACHE
    if _CACHE is None:
        load_secrets()
    return ((_CACHE or {}).get(key) or "")


def _scrub_secrets(status: dict[str, Any], item: dict[str, str]) -> dict[str, Any]:
    secrets = [
        (item.get("telegram_bot_token") or "").strip(),
        (item.get("card_telegram_bot_token") or "").strip(),
        item.get("smtp_password") or "",
        (item.get("proxy_password") or "").strip(),
        *parse_bark_device_keys(item.get("bark_device_key") or ""),
        *parse_bark_device_keys(item.get("card_bark_device_key") or ""),
        (item.get("bark_encryption_key") or "").strip(),
        (item.get("card_bark_encryption_key") or "").strip(),
        item.get("bark_auth_password") or "",
        item.get("card_bark_auth_password") or "",
    ]
    cleaned: dict[str, Any] = {}
    for name, value in status.items():
        if isinstance(value, str):
            for secret in secrets:
                if secret and len(secret) >= 8 and secret in value:
                    value = value.replace(secret, "")
            cleaned[name] = value
        else:
            cleaned[name] = value
    return cleaned


def _bark_public(item: dict[str, str], prefix: str) -> dict[str, Any]:
    device_keys = parse_bark_device_keys(item.get(f"{prefix}bark_device_key") or "")
    bark_url = item.get(f"{prefix}bark_url") or ""
    for key in device_keys:
        bark_url = normalize_bark_server(bark_url, key)
    if not device_keys:
        bark_url = normalize_bark_server(bark_url, "")
    name = f"{prefix}bark"
    return {
        f"{name}_url": bark_url,
        f"{name}_device_key_set": bool(device_keys),
        f"{name}_device_keys": [
            {"index": index, "mask": mask_bark_key(key)} for index, key in enumerate(device_keys)
        ],
        f"{name}_title": item.get(f"{prefix}bark_title") or "",
        f"{name}_group": (item.get(f"{prefix}bark_group") or "").strip() or "billing",
        f"{name}_icon": item.get(f"{prefix}bark_icon") or "",
        f"{name}_sound": item.get(f"{prefix}bark_sound") or "",
        f"{name}_level": (item.get(f"{prefix}bark_level") or "").strip() or "active",
        f"{name}_encrypt": as_bool(item.get(f"{prefix}bark_encrypt") or ""),
        f"{name}_cipher": (item.get(f"{prefix}bark_cipher") or "").strip() or "aes256-gcm",
        f"{name}_encryption_key_set": bool((item.get(f"{prefix}bark_encryption_key") or "").strip()),
        f"{name}_auth_user": item.get(f"{prefix}bark_auth_user") or "",
        f"{name}_auth_password_set": bool((item.get(f"{prefix}bark_auth_password") or "").strip()),
        f"{name}_use_proxy": as_bool(item.get(f"{prefix}bark_use_proxy") or "", default=True),
    }


def public_status(data: dict[str, str] | None = None) -> dict[str, Any]:
    item = data if data is not None else load_secrets()
    bark = _bark_public(item, "")
    card_bark = _bark_public(item, "card_")
    return _scrub_secrets({
        "telegram_bot_token_set": bool(item.get("telegram_bot_token", "").strip()),
        "card_telegram_bot_token_set": bool((item.get("card_telegram_bot_token") or "").strip()),
        "card_telegram_use_proxy": as_bool(item.get("card_telegram_use_proxy") or "", default=True),
        "smtp_host": item.get("smtp_host") or "",
        "smtp_port": item.get("smtp_port") or "587",
        "smtp_user": item.get("smtp_user") or "",
        "smtp_from": item.get("smtp_from") or "",
        "smtp_password_set": bool(item.get("smtp_password") or ""),
        "proxy_enabled": as_bool(item.get("proxy_enabled") or ""),
        "proxy_type": (item.get("proxy_type") or "http").strip().lower() or "http",
        "proxy_host": item.get("proxy_host") or "",
        "proxy_port": item.get("proxy_port") or "7890",
        "proxy_user": item.get("proxy_user") or "",
        "proxy_password_set": bool((item.get("proxy_password") or "").strip()),
        "telegram_use_proxy": as_bool(item.get("telegram_use_proxy") or "", default=True),
        "email_use_proxy": as_bool(item.get("email_use_proxy") or "", default=False),
        **bark,
        **card_bark,
        "stored": secrets_path().exists(),
    }, item)


def resolve(key: str, env_name: str, *, strip: bool = True) -> str:
    if env_name in os.environ:
        env = os.environ.get(env_name, "")
        return env if env_name == "SMTP_PASSWORD" else (env or "").strip()
    local = get_secret(key)
    return local.strip() if strip else local
