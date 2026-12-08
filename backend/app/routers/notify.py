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
    card_telegram_bot_token: str | None = None
    card_telegram_use_proxy: str | bool | None = None
    card_bark_url: str | None = None
    card_bark_device_key: str | None = None
    card_bark_device_keys: list[BarkDeviceKeyIn] | None = None
    card_bark_title: str | None = None
    card_bark_group: str | None = None
    card_bark_icon: str | None = None
    card_bark_sound: str | None = None
    card_bark_level: str | None = None
    card_bark_encrypt: str | bool | None = None
    card_bark_cipher: str | None = None
    card_bark_encryption_key: str | None = None
    card_bark_auth_user: str | None = None
    card_bark_auth_password: str | None = None
    card_bark_use_proxy: str | bool | None = None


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


def _collect_device_keys(raw, stored_name: str) -> list[str]:
    current = parse_bark_device_keys(get_secret(stored_name) or "")
    keys: list[str] = []
    seen: set[str] = set()
    for item in raw or []:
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
    return keys


def _apply_bark_device_keys(updates: dict) -> set[str]:
    force: set[str] = set()
    for incoming, stored in (
        ("bark_device_keys", "bark_device_key"),
        ("card_bark_device_keys", "card_bark_device_key"),
    ):
        if incoming not in updates:
            continue
        raw = updates.pop(incoming) or []
        updates[stored] = "\n".join(_collect_device_keys(raw, stored))
        force.add(stored)
    return force


def _strip_one_bark_url(updates: dict, url_key: str, stored_key: str) -> None:
    if url_key not in updates and stored_key not in updates:
        return
    keys = parse_bark_device_keys(str(updates.get(stored_key) or ""))
    keys.extend(parse_bark_device_keys(get_secret(stored_key) or ""))
    url = updates[url_key] if url_key in updates else get_secret(url_key)
    normalized = "" if url is None else str(url)
    if keys:
        for key in keys:
            normalized = normalize_bark_server(normalized, key)
    else:
        normalized = normalize_bark_server(normalized, "")
    updates[url_key] = normalized


def _strip_key_from_bark_url(updates: dict) -> None:
    _strip_one_bark_url(updates, "bark_url", "bark_device_key")
    _strip_one_bark_url(updates, "card_bark_url", "card_bark_device_key")


@router.put("/secrets")
def put_secrets(payload: NotifySecretsIn):
    updates = payload.model_dump(exclude_none=True)
    force = _apply_bark_device_keys(updates)
    _strip_key_from_bark_url(updates)
    save_secrets(updates, force=force)
    return public_status()


def _resolve_bark_test_keys(
    items: list[BarkDeviceKeyIn], stored_name: str = "bark_device_key"
) -> list[str]:
    """按测试表单解析设备 Key。掩码行用 keep 下标取已保存的真实 Key，不写回配置。"""
    current = parse_bark_device_keys(get_secret(stored_name) or "")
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
    allowed = ("telegram", "email", "bark", "card-telegram", "card-bark")
    if value not in allowed:
        raise HTTPException(400, "channel 必须是 telegram、email、bark、card-telegram 或 card-bark")
    return value


class TelegramChatsIn(BaseModel):
    query: str | None = None
    wait: bool = True
    scope: str | None = None


@router.post("/telegram/chats")
def telegram_chats(payload: TelegramChatsIn | None = None):
    body = payload or TelegramChatsIn()
    card_scope = (body.scope or "").strip().lower() == "card"
    if card_scope:
        token = (get_secret("card_telegram_bot_token") or "").strip()
        if not token:
            raise HTTPException(400, "缺少通知密钥：信用卡 Telegram Bot Token（请在设置页填写并保存）")
        result = list_recent_chats(
            query=body.query or "",
            wait=body.wait,
            token=token,
            proxy_channel="card_telegram",
        )
    else:
        missing = missing_channel_secrets("telegram")
        if missing:
            raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")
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


def _test_card_telegram(session: Session) -> dict:
    settings = read_settings(session)
    chat_ids = parse_telegram_chat_ids(settings.card_telegram_chat_id)
    if not chat_ids:
        raise HTTPException(400, "未配置信用卡 Telegram Chat ID")
    token = (get_secret("card_telegram_bot_token") or "").strip()
    if not token:
        raise HTTPException(400, "缺少通知密钥：信用卡 Telegram Bot Token（请在设置页填写并保存）")
    title = "TallyHold：信用卡 Telegram 测试"
    body = "这是一条信用卡通知测试。若能看到，说明信用卡自己的 Telegram 机器人可用。"
    outcomes: list[dict] = []
    for chat_id in chat_ids:
        result = send_via_channel(
            "telegram",
            to=chat_id,
            title=title,
            body=body,
            telegram_token=token,
            proxy_channel="card_telegram",
        )
        record_send_safe(
            session,
            kind="test",
            channel="telegram",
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
        "channel": "card-telegram",
        "sent": len(outcomes) - len(failed),
        "failed": len(failed),
    }
    if failed:
        payload_out["detail"] = f"已发送 {payload_out['sent']} 个会话，{payload_out['failed']} 个失败"
    return payload_out


def _test_card_bark(payload: NotifyTestIn, session: Session) -> dict:
    if payload.bark_device_keys is None:
        keys = parse_bark_device_keys(get_secret("card_bark_device_key") or "")
    else:
        keys = _resolve_bark_test_keys(payload.bark_device_keys, "card_bark_device_key")
    if payload.bark_url is None:
        raw_url = (get_secret("card_bark_url") or "").strip()
    else:
        raw_url = payload.bark_url.strip()
    reasons: list[str] = []
    if not keys:
        reasons.append("未配置信用卡 Bark 设备 Key")
    if not raw_url:
        reasons.append("未配置信用卡 Bark 服务器地址")
    if raw_url and not raw_url.lower().startswith("https://"):
        reasons.append("Bark 服务器地址必须是 HTTPS")
    if reasons:
        raise HTTPException(400, "；".join(reasons))
    normalized = raw_url
    for key in keys:
        normalized = normalize_bark_server(normalized, key)
    from backend.app.services.channels.bark import config_problems, mask_device_keys

    missing = config_problems(device_keys=keys, server_url=normalized, secret_prefix="card_")
    if missing:
        raise HTTPException(400, f"缺少通知密钥：{', '.join(missing)}")
    dest = mask_device_keys(keys)
    title = "TallyHold：信用卡 Bark 测试"
    body = "这是一条信用卡通知测试。若能看到，说明信用卡自己的 Bark 已提交。"
    result = send_via_channel(
        "bark",
        to=dest,
        title=title,
        body=body,
        group="integration-test",
        bark_device_keys=keys,
        bark_server_url=normalized,
        bark_secret_prefix="card_",
    )
    record_send_safe(
        session, kind="test", channel="bark", title=title, body=body, dest=dest, result=result
    )
    if not result.get("ok"):
        raise HTTPException(502, result.get("error") or "发送失败")
    return {"ok": True, "channel": "card-bark"}


@router.post("/test")
def notify_test(payload: NotifyTestIn, session: Session = Depends(get_session)):
    channel = _require_channel(payload.channel)
    if channel == "card-telegram":
        return _test_card_telegram(session)
    if channel == "card-bark":
        return _test_card_bark(payload, session)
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
