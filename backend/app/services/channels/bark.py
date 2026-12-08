"""Bark 推送渠道。设备 Key 与加密密钥只读本机加密配置，不读环境变量。"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import string
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

_USER_AGENT = "TallyHold-Bark/1.0"
_DEFAULT_URL = "https://api.day.app"
_DEFAULT_GROUP = "billing"
_TIMEOUT_SEC = 15
_MAX_RETRIES = 3
_BATCH_LIMIT = 10
_BACKOFF_SEC = (0.5, 1.0, 2.0)
_NO_RETRY = {400, 401, 403, 404, 405}
_RETRY_STATUS = {408, 429, 500, 502, 503, 504}
_LEVELS = {"active", "timeSensitive", "passive"}
_IV_ALPHABET = string.ascii_letters + string.digits
_CIPHERS = {
    "aes128-cbc": {"mode": "cbc", "key_len": 16, "iv_len": 16},
    "aes192-cbc": {"mode": "cbc", "key_len": 24, "iv_len": 16},
    "aes256-cbc": {"mode": "cbc", "key_len": 32, "iv_len": 16},
    "aes128-gcm": {"mode": "gcm", "key_len": 16, "iv_len": 12},
    "aes192-gcm": {"mode": "gcm", "key_len": 24, "iv_len": 12},
    "aes256-gcm": {"mode": "gcm", "key_len": 32, "iv_len": 12},
}


def mask_device_key(key: str) -> str:
    from backend.app.services.local_secrets import mask_bark_key

    return mask_bark_key(key)


def mask_device_keys(keys: list[str]) -> str:
    shown = [mask_device_key(key) for key in keys if (key or "").strip()]
    if not shown:
        return ""
    if len(shown) <= 5:
        return "、".join(shown)
    return "、".join(shown[:5]) + f" 等 {len(shown)} 台"


def config_problems(
    *,
    device_keys: list[str] | None = None,
    server_url: str | None = None,
    secret_prefix: str = "",
) -> list[str]:
    return _config_problems(
        _load_config(device_keys=device_keys, server_url=server_url, secret_prefix=secret_prefix)
    )


def _config_problems(cfg: dict) -> list[str]:
    problems: list[str] = []
    if not cfg["keys"]:
        problems.append("Bark 设备 Key")
    if not str(cfg["base_url"]).lower().startswith("https://"):
        problems.append("Bark 服务器地址（必须是 HTTPS）")
    icon = cfg["icon"]
    if icon and not icon.lower().startswith("https://"):
        problems.append("Bark 图标（必须是 HTTPS）")
    if cfg["encrypt"]:
        problem = _encryption_key_problem(cfg["encryption_key"], cfg["cipher"])
        if problem:
            problems.append(problem)
    if cfg["auth_user"] and not cfg["auth_password"]:
        problems.append("Bark Basic Auth 密码")
    if cfg["auth_password"] and not cfg["auth_user"]:
        problems.append("Bark Basic Auth 用户名")
    return problems


def send_bark(
    title: str,
    body: str,
    *,
    group: str | None = None,
    device_keys: list[str] | None = None,
    server_url: str | None = None,
    secret_prefix: str = "",
) -> dict:
    """POST {server}/push。成功条件：HTTP 2xx 且 JSON code == 200（已交给 APNs）。"""
    cfg = _load_config(
        device_keys=device_keys, server_url=server_url, secret_prefix=secret_prefix
    )
    proxy_channel = "card_bark" if secret_prefix else "bark"
    problems = _config_problems(cfg)
    if problems:
        return {"ok": False, "error": "缺少或无效的 Bark 配置：" + "、".join(problems)}
    secrets_list = _mask_secrets(cfg)
    final_title, final_body = _title_and_body(cfg, title, body)
    level = cfg["level"] if cfg["level"] in _LEVELS else "active"
    sound = _sound_name(cfg["sound"])
    fields = {
        "title": final_title,
        "body": final_body,
        "group": (group or cfg["group"] or _DEFAULT_GROUP).strip() or _DEFAULT_GROUP,
        "level": level,
    }
    if cfg["icon"]:
        fields["icon"] = cfg["icon"]
    if sound:
        fields["sound"] = sound

    ciphertext = ""
    iv = ""
    if cfg["encrypt"]:
        try:
            ciphertext, iv = encrypt_mapping(fields, cfg["encryption_key"], cfg["cipher"])
        except ValueError as exc:
            logger.error("Bark 加密失败，已停止发送")
            return {"ok": False, "error": str(exc)}

    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": _USER_AGENT,
        "Accept": "application/json",
    }
    if cfg["auth_user"] and cfg["auth_password"]:
        token = base64.b64encode(f"{cfg['auth_user']}:{cfg['auth_password']}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"

    url = cfg["base_url"].rstrip("/") + "/push"
    batches = list(_chunks(cfg["keys"], _BATCH_LIMIT))
    for index, batch in enumerate(batches):
        payload = _push_payload(batch, fields, ciphertext, iv)
        result = _post_json(url, payload, headers, secrets_list, proxy_channel=proxy_channel)
        if not result.get("ok"):
            if index:
                result["error"] = "部分设备可能已收到。" + (result.get("error") or "Bark 发送失败")
            return result
    return {"ok": True}


def encrypt_mapping(fields: dict, key: str, cipher: str, iv: str | None = None) -> tuple[str, str]:
    spec = _cipher_spec(cipher)
    iv_text = iv or _random_iv(spec["iv_len"])
    plain = json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ciphertext = encrypt_bytes(plain, key, cipher, iv_text)
    return ciphertext, iv_text


def encrypt_bytes(plain: bytes, key: str, cipher: str, iv: str) -> str:
    """按 Bark 约定加密。GCM 输出 Base64(密文+tag)；CBC 为 PKCS7。"""
    spec = _cipher_spec(cipher)
    key_bytes = _ascii_bytes(key, spec["key_len"], "Bark 加密密钥")
    iv_bytes = _ascii_bytes(iv, spec["iv_len"], "Bark 加密 IV")
    try:
        if spec["mode"] == "gcm":
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            raw = AESGCM(key_bytes).encrypt(iv_bytes, plain, None)
        else:
            from cryptography.hazmat.primitives import padding
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

            padder = padding.PKCS7(128).padder()
            padded = padder.update(plain) + padder.finalize()
            encryptor = Cipher(algorithms.AES(key_bytes), modes.CBC(iv_bytes)).encryptor()
            raw = encryptor.update(padded) + encryptor.finalize()
    except ImportError as exc:
        raise ValueError("Bark 加密需要安装 cryptography") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Bark 加密失败，已停止发送，不会改发明文") from exc
    return base64.b64encode(raw).decode("ascii")


def _load_config(
    *,
    device_keys: list[str] | None = None,
    server_url: str | None = None,
    secret_prefix: str = "",
) -> dict:
    from backend.app.services.local_secrets import get_secret, normalize_bark_server, parse_bark_device_keys

    def secret(name: str) -> str:
        return get_secret(f"{secret_prefix}{name}") or ""

    if device_keys is None:
        keys = parse_bark_device_keys(secret("bark_device_key"))
    else:
        keys = [key for key in device_keys if (key or "").strip()]
    cipher = secret("bark_cipher").strip().lower() or "aes256-gcm"
    if cipher not in _CIPHERS:
        cipher = "aes256-gcm"
    base_url = secret("bark_url") if server_url is None else server_url
    for key in keys:
        base_url = normalize_bark_server(base_url, key)
    if not keys:
        base_url = normalize_bark_server(base_url, "")
    return {
        "base_url": base_url,
        "keys": keys,
        "title": secret("bark_title").strip(),
        "group": secret("bark_group").strip() or _DEFAULT_GROUP,
        "icon": secret("bark_icon").strip(),
        "sound": secret("bark_sound").strip(),
        "level": secret("bark_level").strip() or "active",
        "encrypt": _as_bool(secret("bark_encrypt")),
        "cipher": cipher,
        "encryption_key": secret("bark_encryption_key"),
        "auth_user": secret("bark_auth_user").strip(),
        "auth_password": secret("bark_auth_password"),
    }


def _chunks(keys: list[str], size: int) -> list[list[str]]:
    step = size if size > 0 else 10
    return [keys[index : index + step] for index in range(0, len(keys), step)]


def _push_payload(keys: list[str], fields: dict, ciphertext: str, iv: str) -> dict:
    target = {"device_key": keys[0]} if len(keys) == 1 else {"device_keys": keys}
    if ciphertext:
        return {**target, "ciphertext": ciphertext, "iv": iv}
    return {**target, **fields}


def _as_bool(value: str) -> bool:
    from backend.app.services.local_secrets import as_bool

    return as_bool(value or "")


def _title_and_body(cfg: dict, title: str, body: str) -> tuple[str, str]:
    prefix = cfg["title"]
    event = (title or "").strip()
    if prefix and event:
        final_title = f"{prefix} · {event}"
    else:
        final_title = prefix or event or "通知"
    final_body = (body or "").strip() or final_title
    return final_title, final_body


def _sound_name(sound: str) -> str:
    text = (sound or "").strip()
    if text.lower().endswith(".caf"):
        text = text[:-4].strip()
    if not text or "/" in text or "\\" in text or ".." in text:
        return ""
    return text


def _cipher_spec(cipher: str) -> dict:
    spec = _CIPHERS.get((cipher or "").strip().lower())
    if not spec:
        raise ValueError("Bark 加密算法无效")
    return spec


def _encryption_key_problem(key: str, cipher: str) -> str | None:
    spec = _CIPHERS.get(cipher) or _CIPHERS["aes256-gcm"]
    text = (key or "").strip()
    if not text:
        return "Bark 加密密钥"
    try:
        raw = text.encode("ascii")
    except UnicodeEncodeError:
        return f"Bark 加密密钥（需要 {spec['key_len']} 位 ASCII）"
    if len(raw) != spec["key_len"]:
        return f"Bark 加密密钥（需要 {spec['key_len']} 位 ASCII）"
    return None


def _ascii_bytes(value: str, length: int, label: str) -> bytes:
    text = value if label == "Bark 加密 IV" else (value or "").strip()
    try:
        raw = text.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{label}必须是 ASCII") from exc
    if len(raw) != length:
        raise ValueError(f"{label}长度应为 {length} 个 ASCII 字符")
    return raw


def _random_iv(length: int) -> str:
    return "".join(secrets.choice(_IV_ALPHABET) for _ in range(length))


def _mask_secrets(cfg: dict) -> list[str]:
    values = [*cfg["keys"], (cfg["encryption_key"] or "").strip(), cfg["auth_password"]]
    if cfg["auth_user"] and cfg["auth_password"]:
        values.append(f"{cfg['auth_user']}:{cfg['auth_password']}")
    unique: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = item or ""
        if len(text) < 4 or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    unique.sort(key=len, reverse=True)
    return unique


def _sanitize(message: str, secret_values: list[str]) -> str:
    text = message or "Bark 发送失败"
    for secret in secret_values:
        text = text.replace(secret, "***")
    return text


def _parse_body(raw: bytes) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _code_ok(data: dict | None) -> bool:
    if not isinstance(data, dict):
        return False
    try:
        return int(data.get("code")) == 200
    except (TypeError, ValueError):
        return False


def _status_message(status: int, data: dict | None, secret_values: list[str]) -> str:
    message = ""
    if isinstance(data, dict):
        message = str(data.get("message") or data.get("error") or "")
    if status == 401:
        message = message or "Bark 推送接口需要 Basic Auth"
    elif status == 403:
        message = message or "当前出口 IP 不在 Bark 服务器白名单"
    elif status == 404:
        message = message or "Bark 路径不正确"
    elif status == 400:
        message = message or "Bark 拒绝了请求（设备 Key 无效或参数错误）"
    elif status == 429:
        message = message or "Bark 请求过于频繁"
    elif not message:
        message = f"Bark 服务返回 HTTP {status}"
    return _sanitize(message, secret_values)


def _post_json(
    url: str,
    payload: dict,
    headers: dict,
    secret_values: list[str],
    *,
    proxy_channel: str = "bark",
) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last = {"ok": False, "error": "Bark 请求失败"}
    for attempt in range(_MAX_RETRIES + 1):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            status, raw = _open(request, proxy_channel=proxy_channel)
        except TimeoutError:
            last = {"ok": False, "error": "请求超时"}
            if attempt >= _MAX_RETRIES:
                return last
            time.sleep(_BACKOFF_SEC[attempt])
            continue
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            last = {"ok": False, "error": _sanitize(f"网络错误: {reason}", secret_values)}
            if attempt >= _MAX_RETRIES:
                return last
            time.sleep(_BACKOFF_SEC[attempt])
            continue
        except RuntimeError as exc:
            return {"ok": False, "error": _sanitize(str(exc) or "代理不可用", secret_values)}
        except Exception as exc:
            return {"ok": False, "error": _sanitize(str(exc) or "发送失败", secret_values)}

        data = _parse_body(raw)
        code = data.get("code") if isinstance(data, dict) else None
        logger.info("Bark 推送 http=%s code=%s", status, code)
        if 200 <= status < 300 and _code_ok(data):
            return {"ok": True}
        if status in _NO_RETRY or (200 <= status < 300):
            return {"ok": False, "error": _status_message(status, data, secret_values)}
        if status in _RETRY_STATUS or status >= 500:
            last = {"ok": False, "error": _status_message(status, data, secret_values)}
            if attempt >= _MAX_RETRIES:
                return last
            time.sleep(_BACKOFF_SEC[attempt])
            continue
        return {"ok": False, "error": _status_message(status, data, secret_values)}
    return last


def _open(request: urllib.request.Request, *, proxy_channel: str = "bark") -> tuple[int, bytes]:
    from backend.app.services.channels.proxy import http_opener

    try:
        opener = http_opener(proxy_channel)
        opener_cm = opener.open(request, timeout=_TIMEOUT_SEC) if opener else urllib.request.urlopen(
            request, timeout=_TIMEOUT_SEC
        )
        with opener_cm as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            return int(status), resp.read()
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:
            raw = b""
        return int(exc.code), raw
