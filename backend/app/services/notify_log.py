from __future__ import annotations

import logging
import os
import re
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, select

from backend.app.models import NotifyLog

logger = logging.getLogger(__name__)

_TELEGRAM_TOKEN_RE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{20,}\b")
_PAN_RE = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_SECRET_KV_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|bot_token|smtp_password|proxy_password|device_key|encryption_key|bark_key)\b\s*[:=]\s*\S+"
)
_SECRET_KEYS = (
    "telegram_bot_token",
    "smtp_password",
    "proxy_password",
)
_SECRET_ENV = (
    "TELEGRAM_BOT_TOKEN",
    "SMTP_PASSWORD",
    "PROXY_PASSWORD",
)
_BARK_SECRET_KEYS = (
    "bark_device_key",
    "bark_encryption_key",
    "bark_auth_password",
)
_MAX_TITLE = 500
_MAX_BODY = 8000
_MAX_ERROR = 1000
_MAX_TARGET = 400


def _known_secrets() -> list[str]:
    values: list[str] = []
    for env_name in _SECRET_ENV:
        raw = os.environ.get(env_name)
        if raw and raw.strip():
            values.append(raw.strip())
    try:
        from backend.app.services.local_secrets import resolve

        for key, env_name in zip(_SECRET_KEYS, _SECRET_ENV):
            raw = resolve(key, env_name, strip=False)
            if raw and str(raw).strip():
                values.append(str(raw).strip())
        from backend.app.services.local_secrets import get_secret

        for key in _BARK_SECRET_KEYS:
            raw = get_secret(key)
            if raw and str(raw).strip():
                values.append(str(raw).strip())
    except Exception:
        pass
    unique: list[str] = []
    seen: set[str] = set()
    for item in values:
        if len(item) < 4 or item in seen:
            continue
        seen.add(item)
        unique.append(item)
    unique.sort(key=len, reverse=True)
    return unique


def sanitize_text(text: str | None) -> str:
    value = "" if text is None else str(text)
    for secret in _known_secrets():
        value = value.replace(secret, "***")
    value = _TELEGRAM_TOKEN_RE.sub("***", value)
    value = _PAN_RE.sub("***", value)
    value = _SECRET_KV_RE.sub(lambda m: f"{m.group(1)}=***", value)
    return value


def target_summary(channel: str, dest: str) -> str:
    dest = sanitize_text((dest or "").strip())
    if channel == "telegram":
        return f"chat_id={dest}"[:_MAX_TARGET]
    if channel == "email":
        return f"to={dest}"[:_MAX_TARGET]
    if channel == "bark":
        return f"key={dest}"[:_MAX_TARGET]
    return dest[:_MAX_TARGET]


def log_out(item: NotifyLog) -> dict[str, Any]:
    created = item.created_at
    return {
        "id": item.id,
        "created_at": created.isoformat(timespec="seconds") if created else None,
        "kind": item.kind,
        "channel": item.channel,
        "title": item.title,
        "body": item.body,
        "ok": bool(item.ok),
        "error": item.error,
        "target_summary": item.target_summary,
    }


def record_send(
    session: Session,
    *,
    kind: str,
    channel: str,
    title: str,
    body: str = "",
    dest: str = "",
    result: dict[str, Any] | None = None,
) -> NotifyLog | None:
    """写入一条实际发送记录。去重跳过不应调用本函数。"""
    result = result if isinstance(result, dict) else {}
    ok = bool(result.get("ok"))
    error = None if ok else sanitize_text(result.get("error") or "发送失败")
    row = NotifyLog(
        kind=sanitize_text(kind)[:32] or "unknown",
        channel=sanitize_text(channel)[:16] or "unknown",
        title=sanitize_text(title)[:_MAX_TITLE] or "(无标题)",
        body=sanitize_text(body)[:_MAX_BODY] or None,
        ok=ok,
        error=(error[:_MAX_ERROR] if error else None),
        target_summary=target_summary(channel, dest) or None,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def record_send_safe(session: Session, **kwargs: Any) -> NotifyLog | None:
    try:
        return record_send(session, **kwargs)
    except Exception:
        logger.exception("写入通知日志失败")
        try:
            session.rollback()
        except Exception:
            pass
        return None


def list_logs(
    session: Session,
    *,
    kind: str | None = None,
    channel: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    page = max(int(page or 1), 1)
    page_size = min(max(int(page_size or 20), 1), 100)
    kind = (kind or "").strip() or None
    channel = (channel or "").strip() or None

    filters = []
    if kind:
        filters.append(NotifyLog.kind == kind)
    if channel:
        filters.append(NotifyLog.channel == channel)

    count_stmt = select(func.count()).select_from(NotifyLog)
    stmt = select(NotifyLog)
    if filters:
        count_stmt = count_stmt.where(*filters)
        stmt = stmt.where(*filters)

    total = int(session.exec(count_stmt).one() or 0)
    items = session.exec(
        stmt.order_by(NotifyLog.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [log_out(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_log(session: Session, log_id: int) -> NotifyLog | None:
    return session.get(NotifyLog, log_id)
