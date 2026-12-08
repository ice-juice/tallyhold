from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session

from backend.app.db import get_session
from backend.app.services.local_secrets import get_secret, normalize_bark_server, parse_bark_device_keys, public_status, save_secrets
from backend.app.services.channels.telegram import list_recent_chats, parse_telegram_chat_ids
from backend.app.services.notify import missing_channel_secrets, resend_renewal_notice, send_via_channel
from backend.app.services.notify_log import get_log, list_logs, log_out, record_send_safe
from backend.app.services.settings_svc import read_settings

router = APIRouter(prefix="/api/notify", tags=["notify"])


class NotifyTestIn(BaseModel):
    channel: str
    bark_enabled: bool | None = None
    bark_url: str | None = None
    bark_device_keys: list[BarkDeviceKeyIn] | None = None


class BarkDeviceKeyIn(BaseModel):
    keep: int | None = None
    key: str | None = None


class NotifySecretsIn(BaseModel):
    telegram_bot_token: str | None = None
    smtp_host: str | None = None
    smtp_port: str | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    proxy_enabled: str | bool | None = None
    proxy_type: str | None = None
    proxy_host: str | None = None
    proxy_port: str | None = None
    proxy_user: str | None = None
    proxy_password: str | None = None
    telegram_use_proxy: str | bool | None = None
    email_use_proxy: str | bool | None = None
    bark_url: str | None = None
    bark_device_key: str | None = None
    bark_device_keys: list[BarkDeviceKeyIn] | None = None
    bark_title: str | None = None
    bark_group: str | None = None
    bark_icon: str | None = None
    bark_sound: str | None = None
    bark_level: str | None = None
    bark_encrypt: str | bool | None = None
    bark_cipher: str | None = None
    bark_encryption_key: str | None = None
    bark_auth_user: str | None = None
    bark_auth_password: str | None = None
    bark_use_proxy: str | bool | None = None


@router.get("/secrets")
def get_secrets():
    return public_status()


@router.post("/renewals/resend")
@router.post("/renewal-resend")
def resend_renewals(
    q: str | None = None,
    provider_id: int | None = None,
    account_id: int | None = None,
    type: str | None = None,
    status: str | None = None,
    session: Session = Depends(get_session),
):
    return resend_renewal_notice(
        session,
        q=q,
        provider_id=provider_id,
        account_id=account_id,
        asset_type=type,
        status=status,
    )


def _apply_bark_device_keys(updates: dict) -> set[str]:
    if "bark_device_keys" not in updates:
        return set()
    raw = updates.pop("bark_device_keys") or []
    current = parse_bark_device_keys(get_secret("bark_device_key") or "")
    keys: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        if item.get("keep") is not None:
            index = int(item["keep"])
            picked = current[index] if 0 <= index < len(current) else ""
            pieces = [picked] if picked else []
        else:
            pieces = parse_bark_device_keys(str(item.get("key") or ""))
        for key in pieces:
            if key in seen:
                continue
            seen.add(key)
            keys.append(key)
    updates["bark_device_key"] = "\n".join(keys)
    return {"bark_device_key"}


def _strip_key_from_bark_url(updates: dict) -> None:
    if "bark_url" not in updates and "bark_device_key" not in updates:
        return
    keys = parse_bark_device_keys(str(updates.get("bark_device_key") or ""))
    keys.extend(parse_bark_device_keys(get_secret("bark_device_key") or ""))
    url = updates["bark_url"] if "bark_url" in updates else get_secret("bark_url")
    normalized = "" if url is None else str(url)
    if keys:
        for key in keys:
            normalized = normalize_bark_server(normalized, key)
    else:
        normalized = normalize_bark_server(normalized, "")
    updates["bark_url"] = normalized


@router.put("/secrets")
def put_secrets(payload: NotifySecretsIn):
    updates = payload.model_dump(exclude_none=True)
    force = _apply_bark_device_keys(updates)
    _strip_key_from_bark_url(updates)
    save_secrets(updates, force=force)
    return public_status()


def _resolve_bark_test_keys(items: list[BarkDeviceKeyIn]) -> list[str]:
    """按测试表单解析设备 Key。掩码行用 keep 下标取已保存的真实 Key，不写回配置。"""
    current = parse_bark_device_keys(get_secret("bark_device_key") or "")
    keys: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item.keep is not None:
            index = int(item.keep)
            picked = current[index] if 0 <= index < len(current) else ""
            pieces = [picked] if picked else []
        else:
            pieces = parse_bark_device_keys(str(item.key or ""))
        for key in pieces:
            if key in seen:
                continue
            seen.add(key)
            keys.append(key)
    return keys


def _bark_test_target(payload: NotifyTestIn) -> tuple[list[str], str]:
    if payload.bark_device_keys is None:
        keys = parse_bark_device_keys(get_secret("bark_device_key") or "")
    else:
        keys = _resolve_bark_test_keys(payload.bark_device_keys)

    reasons: list[str] = []
    if not keys:
        reasons.append("未配置 Bark 设备 Key")

    if payload.bark_url is None:
        raw_url = (get_secret("bark_url") or "").strip()
    else:
        raw_url = payload.bark_url.strip()
        if not raw_url:
            reasons.append("未配置 Bark 服务器地址")
    if raw_url and not raw_url.lower().startswith("https://"):
        reasons.append("Bark 服务器地址必须是 HTTPS")
    if reasons:
        raise HTTPException(400, "；".join(reasons))

    normalized = raw_url
    for key in keys:
        normalized = normalize_bark_server(normalized, key)
    if not keys:
        normalized = normalize_bark_server(normalized, "")
    return keys, normalized


def _require_channel(channel: str) -> str:
    value = (channel or "").strip().lower()
    if value not in ("telegram", "email", "bark"):
        raise HTTPException(400, "channel 必须是 telegram、email 或 bark")
    return value


class TelegramChatsIn(BaseModel):
    query: str | None = None
    wait: bool = True


@router.post("/telegram/chats")
def telegram_chats(payload: TelegramChatsIn | None = None):
    missing = missing_channel_secrets("telegram")
    if missing:
        raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")
    body = payload or TelegramChatsIn()
    result = list_recent_chats(query=body.query or "", wait=body.wait)
    if not result.get("ok"):
        raise HTTPException(502, result.get("error") or "获取 Chat ID 失败")
    return {
        "ok": True,
        "chats": result.get("chats") or [],
        "bot": result.get("bot"),
        "update_count": result.get("update_count") or 0,
        "hint": result.get("hint"),
    }


@router.post("/test")
def notify_test(payload: NotifyTestIn, session: Session = Depends(get_session)):
    channel = _require_channel(payload.channel)
    settings = read_settings(session)

    if channel == "telegram":
        if not settings.notify_telegram_enabled:
            raise HTTPException(400, "未启用 Telegram 通知")
        chat_ids = parse_telegram_chat_ids(settings.notify_telegram_chat_id)
        if not chat_ids:
            raise HTTPException(400, "未配置 Telegram Chat ID")
        title = "TallyHold：Telegram 测试"
        body = "这是一条测试消息。若能看到，说明 Telegram 通知通道可用。"
        missing = missing_channel_secrets(channel)
        if missing:
            raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")
        outcomes: list[dict] = []
        for chat_id in chat_ids:
            result = send_via_channel(channel, to=chat_id, title=title, body=body)
            record_send_safe(
                session,
                kind="test",
                channel=channel,
                title=title,
                body=body,
                dest=chat_id,
                result=result,
            )
            outcomes.append(result)
        failed = [item for item in outcomes if not item.get("ok")]
        if len(failed) == len(outcomes):
            raise HTTPException(502, "；".join(str(item.get("error") or "发送失败") for item in failed))
        payload_out = {
            "ok": True,
            "channel": channel,
            "sent": len(outcomes) - len(failed),
            "failed": len(failed),
        }
        if failed:
            payload_out["detail"] = f"已发送 {payload_out['sent']} 个会话，{payload_out['failed']} 个失败"
        return payload_out
    elif channel == "email":
        if not settings.notify_email_enabled:
            raise HTTPException(400, "未启用邮件通知")
        to_addr = (settings.notify_email_to or "").strip()
        if not to_addr:
            raise HTTPException(400, "未配置邮件收件人")
        dest = to_addr
        title = "TallyHold：邮件测试"
        body = "这是一条测试邮件。若能看到，说明邮件通知通道可用。"
    else:
        enabled = settings.notify_bark_enabled if payload.bark_enabled is None else payload.bark_enabled
        if not enabled:
            raise HTTPException(400, "未启用 Bark 通知")
        keys, server_url = _bark_test_target(payload)
        from backend.app.services.channels.bark import config_problems, mask_device_keys

        dest = mask_device_keys(keys)
        title = "TallyHold：Bark 测试"
        body = "这是一条测试消息。若能看到，说明 Bark 通知已提交（已交给 APNs，不代表手机一定已显示）。"
        missing = config_problems(device_keys=keys, server_url=server_url)
        if missing:
            raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")
        result = send_via_channel(
            channel,
            to=dest,
            title=title,
            body=body,
            group="integration-test",
            bark_device_keys=keys,
            bark_server_url=server_url,
        )
        record_send_safe(
            session,
            kind="test",
            channel=channel,
            title=title,
            body=body,
            dest=dest,
            result=result,
        )
        if not result.get("ok"):
            raise HTTPException(502, result.get("error") or "发送失败")
        return {"ok": True, "channel": channel}

    missing = missing_channel_secrets(channel)
    if missing:
        raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")

    result = send_via_channel(channel, to=dest, title=title, body=body)
    record_send_safe(
        session,
        kind="test",
        channel=channel,
        title=title,
        body=body,
        dest=dest,
        result=result,
    )
    if not result.get("ok"):
        raise HTTPException(502, result.get("error") or "发送失败")
    return {"ok": True, "channel": channel}


@router.get("/logs")
def notify_logs(
    kind: str | None = None,
    channel: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    return list_logs(session, kind=kind, channel=channel, page=page, page_size=page_size)


@router.get("/logs/{log_id}")
def notify_log_detail(log_id: int, session: Session = Depends(get_session)):
    item = get_log(session, log_id)
    if not item:
        raise HTTPException(404, "通知日志不存在")
    return log_out(item)
