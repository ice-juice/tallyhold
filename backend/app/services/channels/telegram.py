"""Telegram Bot 发送渠道。Token 优先读本机加密配置，其次环境变量。"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlencode

_API_BASE = "https://api.telegram.org"
_TIMEOUT_SEC = 15
_UPDATES_WAIT_SEC = 20
_TOKEN_ENV = "TELEGRAM_BOT_TOKEN"
_CHAT_ID_SPLIT = re.compile(r"[,，、;\s]+")
_UPDATE_TYPES = (
    "message",
    "edited_message",
    "channel_post",
    "edited_channel_post",
    "my_chat_member",
    "chat_member",
    "chat_join_request",
)


def _token() -> str:
    try:
        from backend.app.services.local_secrets import resolve

        return resolve("telegram_bot_token", _TOKEN_ENV)
    except Exception:
        return (os.environ.get(_TOKEN_ENV) or "").strip()


def parse_telegram_chat_ids(raw: str | None) -> list[str]:
    """把保存的 Chat ID 拆成列表。兼容单个 ID，以及逗号、顿号分隔的多个 ID。"""
    seen: set[str] = set()
    ids: list[str] = []
    for part in _CHAT_ID_SPLIT.split(str(raw or "").strip()):
        item = part.strip()
        if not item or item in seen:
            continue
        seen.add(item)
        ids.append(item)
    return ids


def normalize_telegram_chat_ids(raw: str | None) -> str:
    """存成逗号分隔。原来的单个 ID 不会被改写成别的格式。"""
    return ", ".join(parse_telegram_chat_ids(raw))


def send_telegram(
    chat_id: str,
    text: str,
    *,
    parse_mode: str | None = None,
    token: str | None = None,
    proxy_channel: str = "telegram",
) -> dict:
    token = (token or "").strip() or _token()
    if not token:
        return {"ok": False, "error": "未配置 TELEGRAM_BOT_TOKEN"}

    if chat_id is None or not str(chat_id).strip():
        return {"ok": False, "error": "chat_id 不能为空"}

    url = f"{_API_BASE}/bot{token}/sendMessage"
    payload = {
        "chat_id": str(chat_id).strip(),
        "text": "" if text is None else str(text),
    }
    if parse_mode:
        payload["parse_mode"] = parse_mode
        payload["disable_web_page_preview"] = True
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    result, err = _telegram_call(request, token, proxy_channel=proxy_channel)
    if err:
        return err
    if result is None:
        return {"ok": False, "error": "接口返回无法解析"}
    if result.get("ok") is True:
        return {"ok": True}

    description = result.get("description") or result.get("error") or "Telegram 接口错误"
    return _failed(str(description), token, result.get("error_code"))


def list_recent_chats(
    *,
    query: str = "",
    wait: bool = False,
    token: str | None = None,
    proxy_channel: str = "telegram",
) -> dict:
    token = (token or "").strip() or _token()
    if not token:
        return {"ok": False, "error": "未配置 TELEGRAM_BOT_TOKEN"}

    bot = _get_me(token, proxy_channel=proxy_channel)
    chats: list[dict[str, str]] = []
    seen: set[str] = set()

    lookup = (query or "").strip()
    if lookup.startswith("@") or lookup.lstrip("-").isdigit():
        resolved = _get_chat(token, lookup, proxy_channel=proxy_channel)
        if resolved:
            seen.add(resolved["id"])
            chats.append(resolved)

    wait_sec = _UPDATES_WAIT_SEC if wait else 0
    result, err = _telegram_get(
        token,
        "getUpdates",
        {
            "limit": "100",
            "timeout": str(wait_sec),
            "allowed_updates": json.dumps(list(_UPDATE_TYPES)),
        },
        timeout=wait_sec + 15,
        proxy_channel=proxy_channel,
    )
    if err:
        return err
    if result is None:
        return {"ok": False, "error": "接口返回无法解析"}
    if result.get("ok") is not True:
        description = result.get("description") or result.get("error") or "Telegram 接口错误"
        text = _safe_error(str(description), token)
        if "webhook" in text.lower():
            text = "机器人已设置 Webhook，无法用 getUpdates 取 Chat ID。请先在 Bot 侧关掉 Webhook。"
        return {"ok": False, "error": text}

    updates = result.get("result") or []
    update_count = len(updates) if isinstance(updates, list) else 0
    if isinstance(updates, list):
        for update in updates:
            if not isinstance(update, dict):
                continue
            chat = _extract_chat(update)
            if not chat:
                continue
            if chat["id"] in seen:
                continue
            seen.add(chat["id"])
            chats.append(chat)

    hint = None
    if not chats:
        mention = f"@{bot['username']}" if bot and bot.get("username") else "机器人"
        command = f"/start@{bot['username']}" if bot and bot.get("username") else "/start"
        hint = (
            f"{mention} 还没收到可用更新。群默认隐私模式下，普通人在群里聊天不会发给机器人。"
            f"请在群里发送 {command}，或到 BotFather 对该机器人执行 /setprivacy → Disable。"
            "公开群也可在输入框填写 @群用户名 再获取。"
        )
    return {"ok": True, "chats": chats, "bot": bot, "update_count": update_count, "hint": hint}


def _telegram_get(
    token: str,
    method: str,
    params: dict[str, str] | None = None,
    *,
    timeout: float = _TIMEOUT_SEC,
    proxy_channel: str = "telegram",
) -> tuple[dict | None, dict | None]:
    query = urlencode(params or {}, safe="")
    path = f"{method}?{query}" if query else method
    request = urllib.request.Request(f"{_API_BASE}/bot{token}/{path}", method="GET")
    return _telegram_call(request, token, timeout=timeout, proxy_channel=proxy_channel)


def _get_me(token: str, *, proxy_channel: str = "telegram") -> dict[str, str] | None:
    result, err = _telegram_get(token, "getMe", proxy_channel=proxy_channel)
    if err or not result or result.get("ok") is not True:
        return None
    user = result.get("result")
    if not isinstance(user, dict):
        return None
    return {
        "id": str(user.get("id") or ""),
        "username": str(user.get("username") or "").strip(),
        "name": str(user.get("first_name") or "").strip(),
    }


def _get_chat(token: str, chat_id: str, *, proxy_channel: str = "telegram") -> dict[str, str] | None:
    result, err = _telegram_get(token, "getChat", {"chat_id": chat_id}, proxy_channel=proxy_channel)
    if err or not result or result.get("ok") is not True:
        return None
    chat = result.get("result")
    if not isinstance(chat, dict) or chat.get("id") is None:
        return None
    return _summarize_chat(chat)


def _telegram_call(
    request: urllib.request.Request,
    token: str,
    timeout: float = _TIMEOUT_SEC,
    proxy_channel: str = "telegram",
) -> tuple[dict | None, dict | None]:
    try:
        opener = _telegram_opener(proxy_channel)
        opener_cm = opener.open(request, timeout=timeout) if opener else urllib.request.urlopen(
            request, timeout=timeout
        )
        with opener_cm as resp:
            raw = resp.read()
        return _parse_api_body(raw), None
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:
            return None, _http_failure(exc.code)
        result = _parse_api_body(raw)
        if result is None:
            return None, _http_failure(exc.code)
        return result, None
    except TimeoutError:
        return None, {"ok": False, "error": "请求超时"}
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        return None, {"ok": False, "error": _safe_error(f"网络错误: {reason}", token)}
    except RuntimeError as exc:
        return None, {"ok": False, "error": _safe_error(str(exc) or "代理不可用", token)}
    except Exception as exc:
        return None, {"ok": False, "error": _safe_error(str(exc) or "发送失败", token)}


def _extract_chat(update: dict) -> dict[str, str] | None:
    for key in (
        "message",
        "edited_message",
        "channel_post",
        "edited_channel_post",
        "my_chat_member",
        "chat_member",
        "chat_join_request",
    ):
        payload = update.get(key)
        if not isinstance(payload, dict):
            continue
        for chat_key in ("chat", "sender_chat"):
            chat = payload.get(chat_key)
            if isinstance(chat, dict) and chat.get("id") is not None:
                return _summarize_chat(chat)
    return None


def _summarize_chat(chat: dict) -> dict[str, str]:
    chat_id = str(chat.get("id"))
    kind = str(chat.get("type") or "")
    title = str(chat.get("title") or "").strip()
    first = str(chat.get("first_name") or "").strip()
    last = str(chat.get("last_name") or "").strip()
    username = str(chat.get("username") or "").strip()
    person = " ".join(part for part in (first, last) if part)
    if title:
        label = title
    elif person and username:
        label = f"{person} (@{username})"
    elif person:
        label = person
    elif username:
        label = f"@{username}"
    else:
        label = chat_id
    type_label = {
        "private": "私聊",
        "group": "群组",
        "supergroup": "超级群",
        "channel": "频道",
    }.get(kind, kind or "对话")
    return {"id": chat_id, "type": kind, "type_label": type_label, "title": label}


def _telegram_opener(channel: str = "telegram"):
    try:
        from backend.app.services.channels.proxy import telegram_opener

        return telegram_opener(channel)
    except RuntimeError:
        raise
    except Exception:
        return None


def _parse_api_body(raw: bytes) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _http_failure(code: object) -> dict:
    try:
        status = int(code)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return {"ok": False, "error": f"HTTP {code}"}
    return {"ok": False, "error": f"HTTP {status}", "error_code": status}


def _failed(description: str, token: str, error_code: object = None) -> dict:
    out: dict = {"ok": False, "error": _safe_error(description, token)}
    if error_code is None:
        return out
    try:
        out["error_code"] = int(error_code)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return out
    return out


def _safe_error(message: str, token: str) -> str:
    text = message or "发送失败"
    if token:
        text = text.replace(token, "***")
    return text
