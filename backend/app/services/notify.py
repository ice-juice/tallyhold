from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlmodel import Session, select

from backend.app.config import DATA_DIR
from backend.app.models import Account, Asset
from backend.app.services.alerts import build_alerts
from backend.app.services.finance import money, to_base
from backend.app.services.settings_svc import rates_decimal, read_settings

logger = logging.getLogger(__name__)

TELEGRAM_ENV = ("TELEGRAM_BOT_TOKEN",)
EMAIL_ENV = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
SENT_PATH = DATA_DIR / "notify_sent.json"
_SENT_MEMORY: set[str] = set()


def reset_sent_state() -> None:
    global _SENT_MEMORY
    _SENT_MEMORY = set()


def remaining_text(days_left: int) -> str:
    if days_left > 0:
        return f"还有 {days_left} 天"
    if days_left == 0:
        return "今天到期"
    return f"已过期 {abs(days_left)} 天"


def _ip_text(asset: Asset) -> str:
    raw = (asset.ip or "").strip()
    if not raw:
        return "未填写"
    parts = [part.strip() for part in raw.replace(",", "\n").splitlines() if part.strip()]
    return " / ".join(parts) if parts else "未填写"


def _cost_text(asset: Asset) -> str:
    from backend.app.services.billing import asset_billing_cycle, cycle_label

    return f"{asset.currency} {money(asset.price)} / {cycle_label(asset_billing_cycle(asset))}"


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _remain_icon(days_left: int) -> str:
    if days_left < 0:
        return "🚨"
    if days_left == 0:
        return "⏰"
    if days_left <= 2:
        return "⚠️"
    return "⏳"


def _due_assets(session: Session, today: date, settings) -> list[Asset]:
    ranked: list[tuple[int, str, Asset]] = []
    for asset in session.exec(select(Asset).where(Asset.status == "active")).all():
        days_left = (asset.next_renewal - today).days
        remind = asset.remind_days if asset.remind_days is not None else settings.remind_days
        if days_left > remind:
            continue
        ranked.append((days_left, asset.nickname or "", asset))
    ranked.sort(key=lambda item: (item[0], item[1].lower()))
    return [item[2] for item in ranked]


def build_renewal_digest(assets: list[Asset], *, today: date, settings) -> dict[str, Any]:
    rates = rates_decimal(settings)
    base = settings.base_currency
    by_ccy: dict[str, Decimal] = {}
    base_total = Decimal("0")
    html_blocks: list[str] = []
    plain_blocks: list[str] = []

    for index, asset in enumerate(assets, 1):
        days_left = (asset.next_renewal - today).days
        remain = remaining_text(days_left)
        icon = _remain_icon(days_left)
        name = asset.nickname or ""
        ip = _ip_text(asset)
        cost = _cost_text(asset)
        due = asset.next_renewal.isoformat()
        ccy = (asset.currency or base).upper()
        by_ccy[ccy] = by_ccy.get(ccy, Decimal("0")) + money(asset.price)
        base_total += to_base(asset.price, asset.currency, rates, base)
        html_blocks.append(
            f"{icon} <b>{index}. {_esc(name)}</b>\n"
            f"🖥 资产名称：<b>{_esc(name)}</b>\n"
            f"🌐 IP：<code>{_esc(ip)}</code>\n"
            f"⏳ 到期剩余：<b>{_esc(remain)}</b>（{_esc(due)}）\n"
            f"💰 费用：<code>{_esc(cost)}</code>"
        )
        plain_blocks.append(
            f"{icon} {index}. {name}\n"
            f"🖥 资产名称：{name}\n"
            f"🌐 IP：{ip}\n"
            f"⏳ 到期剩余：{remain}（{due}）\n"
            f"💰 费用：{cost}"
        )

    count = len(assets)
    total_html = []
    total_plain = []
    for ccy, amount in sorted(by_ccy.items()):
        total_html.append(f"• <code>{ccy} {money(amount)}</code>")
        total_plain.append(f"• {ccy} {money(amount)}")
    if len(by_ccy) > 1:
        total_html.append(f"• 折合 <b>{_esc(base)} {money(base_total)}</b>")
        total_plain.append(f"• 折合 {base} {money(base_total)}")

    header_html = f"📅 <b>续费提醒</b>\n🗓 通知日期：<code>{today.isoformat()}</code>"
    header_plain = f"📅 续费提醒\n🗓 通知日期：{today.isoformat()}"
    summary_html = (
        f"📊 <b>今日汇总</b>\n"
        f"📦 续费资产：<b>{count}</b> 台\n"
        f"💵 合计续费总额：\n" + "\n".join(total_html)
    )
    summary_plain = (
        f"📊 今日汇总\n"
        f"📦 续费资产：{count} 台\n"
        f"💵 合计续费总额：\n" + "\n".join(total_plain)
    )
    sep_html = "\n\n┄┄┄┄┄┄┄┄┄┄\n\n"
    sep_plain = "\n\n──────────\n\n"
    html = header_html + sep_html + sep_html.join(html_blocks) + sep_html + summary_html
    plain = header_plain + sep_plain + sep_plain.join(plain_blocks) + sep_plain + summary_plain
    if len(html) > 3900:
        html = html[:3850] + "\n\n…"
        plain = plain[:3850] + "\n\n…"
    return {
        "title": f"续费提醒 · {today.isoformat()} · {count} 台",
        "html": html,
        "plain": plain,
        "count": count,
        "base_total": money(base_total),
        "by_currency": {ccy: money(amount) for ccy, amount in by_ccy.items()},
        "email_html": (
            "<div style=\"font-family:'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;"
            "font-size:15px;line-height:1.75;color:#1d2433\">"
            + html.replace("\n", "<br>")
            + "</div>"
        ),
    }


def build_renewal_notice(asset: Asset, *, today: date, settings=None) -> tuple[str, str]:
    from types import SimpleNamespace

    digest = build_renewal_digest(
        [asset],
        today=today,
        settings=settings or SimpleNamespace(base_currency="USD", rates={"USD": 1.0}),
    )
    return digest["title"], digest["plain"]


def missing_channel_secrets(channel: str) -> list[str]:
    from backend.app.services.local_secrets import resolve

    if channel == "telegram":
        if resolve("telegram_bot_token", "TELEGRAM_BOT_TOKEN"):
            return []
        return ["Telegram Bot Token（请在设置页填写并保存）"]
    if channel == "bark":
        from backend.app.services.channels.bark import config_problems

        return config_problems()
    labels = {
        "SMTP_HOST": ("smtp_host", "SMTP 服务器"),
        "SMTP_USER": ("smtp_user", "SMTP 用户名"),
        "SMTP_PASSWORD": ("smtp_password", "SMTP 密码"),
    }
    missing = []
    for env_name, (key, label) in labels.items():
        strip = env_name != "SMTP_PASSWORD"
        if not resolve(key, env_name, strip=strip):
            missing.append(label)
    port = resolve("smtp_port", "SMTP_PORT") or "587"
    try:
        n = int(port)
        if n <= 0 or n > 65535:
            missing.append("SMTP 端口")
    except ValueError:
        missing.append("SMTP 端口")
    return missing


def _dedupe_token(kind: str, target: str, today: date) -> str:
    return f"{today.isoformat()}:{kind}:{target}"


def _read_sent_store() -> dict[str, list[str]]:
    if not SENT_PATH.exists():
        return {}
    try:
        raw = json.loads(SENT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    store: dict[str, list[str]] = {}
    for day, items in raw.items():
        if isinstance(items, list):
            store[str(day)] = [str(item) for item in items]
    return store


def _write_sent_store(store: dict[str, list[str]], today: date) -> None:
    cutoff = (today - timedelta(days=14)).isoformat()
    pruned = {day: items for day, items in store.items() if day >= cutoff}
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SENT_PATH.write_text(json.dumps(pruned, ensure_ascii=False, indent=2), encoding="utf-8")


def _already_sent(kind: str, target: str, today: date) -> bool:
    token = _dedupe_token(kind, target, today)
    if token in _SENT_MEMORY:
        return True
    store = _read_sent_store()
    item = f"{kind}:{target}"
    return item in store.get(today.isoformat(), [])


def _mark_sent(kind: str, target: str, today: date) -> None:
    token = _dedupe_token(kind, target, today)
    _SENT_MEMORY.add(token)
    store = _read_sent_store()
    day = today.isoformat()
    items = store.setdefault(day, [])
    item = f"{kind}:{target}"
    if item not in items:
        items.append(item)
    try:
        _write_sent_store(store, today)
    except OSError:
        logger.exception("写入通知去重状态失败")


_TELEGRAM_MAX_ATTEMPTS = 3
_TELEGRAM_RETRY_DELAYS_SEC = (1, 2)
_HTTP_STATUS_RE = re.compile(r"\bHTTP[\s:/-]*(\d{3})\b", re.IGNORECASE)
_RETRYABLE_TELEGRAM_RE = re.compile(
    r"(网络错误|请求超时|handshake|timed?\s*out|timeout|"
    r"connection reset|connection aborted|connection refused|broken pipe|"
    r"network is unreachable|name or service not known|nodename nor servname|"
    r"getaddrinfo|temporarily unavailable|temporary failure|unexpected eof|"
    r"eof occurred|too many requests|flood control|retry after|"
    r"internal server error|bad gateway|service unavailable|gateway time-?out)",
    re.IGNORECASE,
)


def _telegram_status_code(result: dict[str, Any]) -> int | None:
    raw = result.get("error_code")
    if raw is None:
        match = _HTTP_STATUS_RE.search(str(result.get("error") or ""))
        raw = match.group(1) if match else None
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _telegram_should_retry(result: dict[str, Any]) -> bool:
    """网络抖动、超时、429 和 5xx 可以重试。4xx 业务错误不重试。"""
    if not isinstance(result, dict) or result.get("ok"):
        return False
    code = _telegram_status_code(result)
    if code == 408 or code == 429 or (code is not None and code >= 500):
        return True
    if code is not None and 400 <= code < 500:
        return False
    return _RETRYABLE_TELEGRAM_RE.search(str(result.get("error") or "")) is not None


def _invoke_telegram(
    chat_id: str,
    text: str,
    *,
    parse_mode: str | None = None,
    token: str | None = None,
    proxy_channel: str = "telegram",
) -> dict[str, Any]:
    try:
        from backend.app.services.channels.telegram import send_telegram

        extra = {}
        if token:
            extra["token"] = token
        if proxy_channel != "telegram":
            extra["proxy_channel"] = proxy_channel
        result = send_telegram(chat_id, text, parse_mode=parse_mode, **extra)
    except ImportError:
        return {"ok": False, "error": "Telegram 渠道模块尚未就绪"}
    except Exception as exc:
        from backend.app.services.notify_log import sanitize_text

        result = {"ok": False, "error": sanitize_text(str(exc) or "发送失败")}
        if _telegram_should_retry(result):
            logger.warning("Telegram 发送异常：%s", result["error"])
        else:
            logger.exception("Telegram 发送异常")
        return result
    if not isinstance(result, dict):
        return {"ok": False, "error": "Telegram 渠道返回格式无效"}
    return result


def _call_telegram(
    chat_id: str,
    text: str,
    *,
    parse_mode: str | None = None,
    token: str | None = None,
    proxy_channel: str = "telegram",
) -> dict[str, Any]:
    """最多尝试 3 次（含首次）。只把最终结果交给通知日志，中间失败不落库。"""
    result: dict[str, Any] = {"ok": False, "error": "发送失败"}
    for attempt in range(1, _TELEGRAM_MAX_ATTEMPTS + 1):
        result = _invoke_telegram(
            chat_id,
            text,
            parse_mode=parse_mode,
            token=token,
            proxy_channel=proxy_channel,
        )
        if result.get("ok") or not _telegram_should_retry(result):
            return result
        if attempt >= _TELEGRAM_MAX_ATTEMPTS:
            break
        delay = _TELEGRAM_RETRY_DELAYS_SEC[min(attempt - 1, len(_TELEGRAM_RETRY_DELAYS_SEC) - 1)]
        logger.warning("Telegram 通知第 %s 次失败，%ss 后重试：%s", attempt, delay, result.get("error"))
        time.sleep(delay)
    error = result.get("error") or "发送失败"
    failed = dict(result)
    failed["ok"] = False
    failed["error"] = f"已重试 {_TELEGRAM_MAX_ATTEMPTS} 次仍失败：{error}"
    return failed


def _combine_telegram_results(per_chat: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """任一会话成功即视为本渠道已发出。失败会话的错误留在 error 里，供部分失败提示使用。"""
    failed = [(chat_id, item) for chat_id, item in per_chat if not item.get("ok")]
    merged: dict[str, Any] = {"ok": len(failed) < len(per_chat)}
    if failed:
        merged["error"] = "；".join(
            f"{chat_id}：{item.get('error') or '发送失败'}" for chat_id, item in failed
        )
    return merged


def _call_bark(
    title: str,
    body: str,
    *,
    group: str | None = None,
    device_keys: list[str] | None = None,
    server_url: str | None = None,
    secret_prefix: str = "",
) -> dict[str, Any]:
    from backend.app.services.notify_log import sanitize_text

    try:
        from backend.app.services.channels.bark import send_bark

        result = send_bark(
            title,
            body,
            group=group,
            device_keys=device_keys,
            server_url=server_url,
            secret_prefix=secret_prefix,
        )
    except ImportError:
        return {"ok": False, "error": "Bark 渠道模块尚未就绪"}
    except Exception as exc:
        logger.exception("Bark 发送异常")
        return {"ok": False, "error": sanitize_text(str(exc) or "发送失败")}
    if not isinstance(result, dict):
        return {"ok": False, "error": "Bark 渠道返回格式无效"}
    if not result.get("ok"):
        result = dict(result)
        result["error"] = sanitize_text(result.get("error") or "发送失败")
    return result


def _call_email(to: str, subject: str, body: str, *, html: str | None = None) -> dict[str, Any]:
    try:
        from backend.app.services.channels.email import send_email

        result = send_email(to, subject, body, html=html)
    except ImportError:
        return {"ok": False, "error": "邮件渠道模块尚未就绪"}
    except Exception as exc:
        logger.exception("邮件发送异常")
        return {"ok": False, "error": str(exc)}
    if not isinstance(result, dict):
        return {"ok": False, "error": "邮件渠道返回格式无效"}
    return result


def _record_channel_log(
    session: Session,
    *,
    kind: str,
    channel: str,
    title: str,
    body: str,
    dest: str,
    result: dict[str, Any],
) -> None:
    from backend.app.services.notify_log import record_send_safe

    record_send_safe(
        session,
        kind=kind,
        channel=channel,
        title=title,
        body=body,
        dest=dest,
        result=result,
    )


def send_via_channel(
    channel: str,
    *,
    to: str,
    title: str,
    body: str,
    html: str | None = None,
    parse_mode: str | None = None,
    group: str | None = None,
    bark_device_keys: list[str] | None = None,
    bark_server_url: str | None = None,
    telegram_token: str | None = None,
    proxy_channel: str = "telegram",
    bark_secret_prefix: str = "",
) -> dict[str, Any]:
    text = body if parse_mode else ((f"{title}\n\n{body}".strip() if body else title))
    if channel == "telegram":
        return _call_telegram(
            to, text, parse_mode=parse_mode, token=telegram_token, proxy_channel=proxy_channel
        )
    if channel == "bark":
        return _call_bark(
            title,
            body or title,
            group=group,
            device_keys=bark_device_keys,
            server_url=bark_server_url,
            secret_prefix=bark_secret_prefix,
        )
    return _call_email(to, title, body or title, html=html)


def dispatch(
    session: Session,
    *,
    kind: str,
    title: str,
    body: str,
    target: str | None = None,
    today: date | None = None,
    html: str | None = None,
    parse_mode: str | None = None,
    force: bool = False,
    audience: str = "asset",
) -> dict[str, Any]:
    """按 Settings 开关向已启用渠道发送一条通知。force 时忽略当日去重。

    audience=asset 只走服务器资产渠道。audience=card 按信用卡的复用开关选择渠道。
    """
    today = today or date.today()
    if target and not force and _already_sent(kind, target, today):
        return {"ok": True, "skipped": True, "reason": "already_sent"}
    if audience == "card":
        return _dispatch_card(
            session,
            kind=kind,
            title=title,
            body=body,
            target=target,
            today=today,
            html=html,
            parse_mode=parse_mode,
        )

    settings = read_settings(session)
    text = body if parse_mode else ((f"{title}\n\n{body}".strip() if body else title))
    channels: dict[str, Any] = {}

    from backend.app.services.channels.telegram import parse_telegram_chat_ids

    chat_ids = parse_telegram_chat_ids(settings.notify_telegram_chat_id)
    if settings.notify_telegram_enabled and chat_ids:
        per_chat: list[tuple[str, dict[str, Any]]] = []
        for dest in chat_ids:
            result = _call_telegram(dest, text, parse_mode=parse_mode)
            _record_channel_log(
                session,
                kind=kind,
                channel="telegram",
                title=title,
                body=body,
                dest=dest,
                result=result,
            )
            per_chat.append((dest, result))
        channels["telegram"] = _combine_telegram_results(per_chat)
    if settings.notify_email_enabled and (settings.notify_email_to or "").strip():
        dest = settings.notify_email_to.strip()
        channels["email"] = _call_email(dest, title, body or title, html=html)
        _record_channel_log(
            session,
            kind=kind,
            channel="email",
            title=title,
            body=body,
            dest=dest,
            result=channels["email"],
        )
    from backend.app.services.channels.bark import mask_device_keys
    from backend.app.services.local_secrets import get_secret, parse_bark_device_keys

    bark_keys = parse_bark_device_keys(get_secret("bark_device_key") or "")
    if settings.notify_bark_enabled and bark_keys:
        bark_body = (body or "").strip() or title
        channels["bark"] = _call_bark(title, bark_body)
        _record_channel_log(
            session,
            kind=kind,
            channel="bark",
            title=title,
            body=body,
            dest=mask_device_keys(bark_keys),
            result=channels["bark"],
        )

    if not channels:
        return {"ok": True, "skipped": True, "reason": "no_channel", "kind": kind}

    succeeded = any(isinstance(item, dict) and item.get("ok") for item in channels.values())
    if succeeded and target:
        _mark_sent(kind, target, today)
    return {"ok": succeeded, "kind": kind, "channels": channels}


def _finish_channels(
    session: Session,
    *,
    kind: str,
    target: str | None,
    today: date,
    channels: dict[str, Any],
) -> dict[str, Any]:
    if not channels:
        return {"ok": True, "skipped": True, "reason": "no_channel", "kind": kind}
    succeeded = any(isinstance(item, dict) and item.get("ok") for item in channels.values())
    if succeeded and target:
        _mark_sent(kind, target, today)
    return {"ok": succeeded, "kind": kind, "channels": channels}


def _dispatch_card(
    session: Session,
    *,
    kind: str,
    title: str,
    body: str,
    target: str | None,
    today: date,
    html: str | None,
    parse_mode: str | None,
) -> dict[str, Any]:
    """信用卡通知。复用开关打开时走资产渠道；关掉后 Telegram / Bark 用信用卡自己的配置，邮件则不发。"""
    from backend.app.services.channels.bark import mask_device_keys
    from backend.app.services.channels.telegram import parse_telegram_chat_ids
    from backend.app.services.local_secrets import get_secret, parse_bark_device_keys

    settings = read_settings(session)
    text = body if parse_mode else ((f"{title}\n\n{body}".strip() if body else title))
    channels: dict[str, Any] = {}

    if settings.card_telegram_reuse:
        chat_ids = (
            parse_telegram_chat_ids(settings.notify_telegram_chat_id)
            if settings.notify_telegram_enabled
            else []
        )
        token = None
        proxy_channel = "telegram"
    else:
        chat_ids = parse_telegram_chat_ids(settings.card_telegram_chat_id)
        token = (get_secret("card_telegram_bot_token") or "").strip()
        proxy_channel = "card_telegram"
        if not token:
            chat_ids = []
    if chat_ids:
        per_chat: list[tuple[str, dict[str, Any]]] = []
        for dest in chat_ids:
            result = _call_telegram(
                dest, text, parse_mode=parse_mode, token=token, proxy_channel=proxy_channel
            )
            _record_channel_log(
                session,
                kind=kind,
                channel="telegram",
                title=title,
                body=body,
                dest=dest,
                result=result,
            )
            per_chat.append((dest, result))
        channels["telegram"] = _combine_telegram_results(per_chat)

    if settings.card_email_reuse and settings.notify_email_enabled and (settings.notify_email_to or "").strip():
        dest = settings.notify_email_to.strip()
        channels["email"] = _call_email(dest, title, body or title, html=html)
        _record_channel_log(
            session,
            kind=kind,
            channel="email",
            title=title,
            body=body,
            dest=dest,
            result=channels["email"],
        )

    if settings.card_bark_reuse:
        bark_keys = (
            parse_bark_device_keys(get_secret("bark_device_key") or "")
            if settings.notify_bark_enabled
            else []
        )
        secret_prefix = ""
    else:
        bark_keys = parse_bark_device_keys(get_secret("card_bark_device_key") or "")
        secret_prefix = "card_"
    if bark_keys:
        bark_body = (body or "").strip() or title
        channels["bark"] = _call_bark(title, bark_body, secret_prefix=secret_prefix)
        _record_channel_log(
            session,
            kind=kind,
            channel="bark",
            title=title,
            body=body,
            dest=mask_device_keys(bark_keys),
            result=channels["bark"],
        )

    return _finish_channels(session, kind=kind, target=target, today=today, channels=channels)


def notify_upcoming(session: Session, today: date | None = None) -> list[dict[str, Any]]:
    """进入提前提醒窗口后，每个自然日发送一条汇总通知（默认提前 7 天）。"""
    today = today or date.today()
    settings = read_settings(session)
    assets = _due_assets(session, today, settings)
    if not assets:
        return []
    digest = build_renewal_digest(assets, today=today, settings=settings)
    result = dispatch(
        session,
        kind="upcoming",
        title=digest["title"],
        body=digest["plain"],
        html=digest["email_html"],
        parse_mode="HTML",
        target="digest",
        today=today,
    )
    return [
        {
            "asset_ids": [asset.id for asset in assets],
            "count": digest["count"],
            **result,
        }
    ]


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _matches_asset_list_filters(
    session: Session,
    asset: Asset,
    *,
    q: str | None = None,
    provider_id: int | None = None,
    account_id: int | None = None,
    asset_type: str | None = None,
    status: str | None = None,
) -> bool:
    """与资产列表相同的筛选：q、平台、账户、类型、状态。"""
    if not _blank(account_id) and asset.account_id != int(account_id):
        return False
    if not _blank(provider_id):
        account = session.get(Account, asset.account_id)
        if not account or account.provider_id != int(provider_id):
            return False
    if not _blank(asset_type) and asset.type != asset_type:
        return False
    if not _blank(status) and asset.status != status:
        return False
    text = (q or "").strip().lower()
    if text:
        blob = " ".join(
            filter(
                None,
                [
                    asset.nickname,
                    asset.service_id,
                    asset.ip,
                    asset.hostname,
                    asset.product_name,
                    asset.plan_name,
                ],
            )
        ).lower()
        if text not in blob:
            return False
    return True


_CHANNEL_LABEL = {"telegram": "Telegram", "email": "邮件", "bark": "Bark"}


def _channel_error_lines(channels: dict[str, Any]) -> list[str]:
    from backend.app.services.notify_log import sanitize_text

    lines: list[str] = []
    for name, item in (channels or {}).items():
        if not isinstance(item, dict):
            continue
        err = item.get("error")
        if item.get("ok") and not err:
            continue
        label = _CHANNEL_LABEL.get(str(name), str(name))
        text = sanitize_text(err or "发送失败")
        lines.append(f"{label}：{text}")
    return lines


def _due_assets_for_resend(
    session: Session,
    today: date,
    settings,
    *,
    q: str | None = None,
    provider_id: int | None = None,
    account_id: int | None = None,
    asset_type: str | None = None,
    status: str | None = None,
) -> list[Asset]:
    """提醒窗口口径与 scan_notifications 相同，再套上资产列表筛选。"""
    return [
        asset
        for asset in _due_assets(session, today, settings)
        if _matches_asset_list_filters(
            session,
            asset,
            q=q,
            provider_id=provider_id,
            account_id=account_id,
            asset_type=asset_type,
            status=status,
        )
    ]


def resend_renewal_notice(
    session: Session,
    today: date | None = None,
    *,
    q: str | None = None,
    provider_id: int | None = None,
    account_id: int | None = None,
    asset_type: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """补发进入提醒窗口的在役资产续费汇总。忽略当天去重，可按资产列表筛选。"""
    today = today or date.today()
    settings = read_settings(session)
    assets = _due_assets_for_resend(
        session,
        today,
        settings,
        q=q,
        provider_id=provider_id,
        account_id=account_id,
        asset_type=asset_type,
        status=status,
    )
    asset_ids = [asset.id for asset in assets]
    if not assets:
        return {
            "ok": False,
            "count": 0,
            "sent": 0,
            "failed": 0,
            "skipped": True,
            "reason": "none",
            "message": "没有需要补发的资产",
            "asset_ids": [],
        }
    digest = build_renewal_digest(assets, today=today, settings=settings)
    result = dispatch(
        session,
        kind="upcoming",
        title=digest["title"],
        body=digest["plain"],
        html=digest["email_html"],
        parse_mode="HTML",
        target="digest",
        today=today,
        force=True,
    )
    if result.get("reason") == "no_channel":
        count = digest["count"]
        return {
            "ok": False,
            "count": count,
            "sent": 0,
            "failed": count,
            "skipped": True,
            "reason": "no_channel",
            "message": f"已补发 0 条，失败 {count} 条。没有已启用且配置完整的通知渠道",
            "asset_ids": asset_ids,
        }
    channels = {}
    for name, item in (result.get("channels") or {}).items():
        if isinstance(item, dict):
            channels[name] = {"ok": bool(item.get("ok"))}
    errors = _channel_error_lines(result.get("channels") or {})
    ok = bool(result.get("ok"))
    sent = digest["count"] if ok else 0
    failed = 0 if ok else digest["count"]
    message = f"已补发 {sent} 条，失败 {failed} 条"
    if errors:
        message += "。" + ("部分渠道失败：" if ok else "") + "；".join(errors)
    return {
        "ok": ok,
        "count": digest["count"],
        "sent": sent,
        "failed": failed,
        "skipped": False,
        "reason": None if ok else "send_failed",
        "message": message,
        "channels": channels,
        "asset_ids": asset_ids,
    }


def build_renewed_notice(asset: Asset, *, amount, currency: str) -> tuple[str, str]:
    name = (asset.nickname or "").strip() or "未命名资产"
    lines = ["✅ 已续费", f"🖥 资产名称：{name}"]
    raw_ip = (asset.ip or "").strip()
    if raw_ip:
        parts = [part.strip() for part in raw_ip.replace(",", "\n").splitlines() if part.strip()]
        if parts:
            lines.append("🌐 IP：" + " / ".join(parts))
    ccy = (currency or asset.currency or "").upper()
    due = asset.next_renewal.isoformat() if asset.next_renewal else ""
    lines.append(f"💰 金额：{ccy} {money(amount)}")
    lines.append(f"📅 下次续费日：{due}")
    return f"已续费 · {name}", "\n".join(lines)


def _renewed_failure_message(result: dict[str, Any]) -> str | None:
    from backend.app.services.notify_log import sanitize_text

    if result.get("skipped"):
        return None
    errors = _channel_error_lines(result.get("channels") or {})
    if result.get("ok"):
        if not errors:
            return None
        return sanitize_text("续费已成功，部分通知渠道发送失败：" + "；".join(errors))
    detail = "；".join(errors) if errors else "发送失败"
    return sanitize_text(f"续费已成功，但已续费通知发送失败：{detail}")


def notify_renewed(
    session: Session,
    asset: Asset,
    *,
    amount,
    currency: str,
    bill_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """续费成功后额外发一条「已续费」。发送失败只返回说明，不抛出。"""
    today = today or date.today()
    title, body = build_renewed_notice(asset, amount=amount, currency=currency)
    stamp = bill_id if bill_id is not None else asset.next_renewal.isoformat()
    try:
        result = dispatch(
            session,
            kind="renewed",
            title=title,
            body=body,
            target=f"asset:{asset.id}:bill:{stamp}",
            today=today,
            force=True,
        )
    except Exception:
        logger.exception("已续费通知发送失败")
        return {"ok": False, "message": "续费已成功，但已续费通知发送失败"}
    if not isinstance(result, dict):
        return {"ok": False, "message": "续费已成功，但已续费通知发送失败"}
    message = _renewed_failure_message(result)
    if message:
        result = dict(result)
        result["message"] = message
    return result


def build_plan_change_notice(
    asset: Asset,
    *,
    amount,
    currency: str,
    old_price,
    new_price,
    old_plan: str | None = None,
    old_bandwidth: str | None = None,
    old_traffic: str | None = None,
) -> tuple[str, str]:
    from backend.app.services.billing import asset_billing_cycle, cycle_label

    name = (asset.nickname or "").strip() or "未命名资产"
    lines = ["↕️ 套餐已调整", f"🖥 资产名称：{name}"]
    raw_ip = (asset.ip or "").strip()
    if raw_ip:
        parts = [part.strip() for part in raw_ip.replace(",", "\n").splitlines() if part.strip()]
        if parts:
            lines.append("🌐 IP：" + " / ".join(parts))
    ccy = (currency or asset.currency or "").upper()
    lines.append(f"💰 本次扣费：{ccy} {money(amount)}")
    lines.append(
        f"📦 套餐价格：{ccy} {money(old_price)} → {ccy} {money(new_price)} / {cycle_label(asset_billing_cycle(asset))}"
    )
    previous = (old_plan or "").strip()
    current = (asset.plan_name or "").strip()
    if previous != current and (previous or current):
        lines.append(f"📋 套餐：{previous or '未填写'} → {current or '未填写'}")
    bandwidth_now = (asset.bandwidth or "").strip()
    traffic_now = (asset.traffic_quota or "").strip()
    if (old_bandwidth or "") != bandwidth_now and ((old_bandwidth or "").strip() or bandwidth_now):
        lines.append(f"🌐 带宽：{(old_bandwidth or '').strip() or '未填写'} → {bandwidth_now or '未填写'}")
    if (old_traffic or "") != traffic_now and ((old_traffic or "").strip() or traffic_now):
        lines.append(f"📊 流量：{(old_traffic or '').strip() or '未填写'} → {traffic_now or '未填写'}")
    due = asset.next_renewal.isoformat() if asset.next_renewal else ""
    lines.append(f"📅 下次续费日：{due}")
    return f"套餐已调整 · {name}", "\n".join(lines)


def _plan_change_failure_message(result: dict[str, Any]) -> str | None:
    from backend.app.services.notify_log import sanitize_text

    if result.get("skipped"):
        return None
    errors = _channel_error_lines(result.get("channels") or {})
    if result.get("ok"):
        if not errors:
            return None
        return sanitize_text("套餐已调整，部分通知渠道发送失败：" + "；".join(errors))
    detail = "；".join(errors) if errors else "发送失败"
    return sanitize_text(f"套餐已调整，但通知发送失败：{detail}")


def notify_plan_changed(
    session: Session,
    asset: Asset,
    *,
    amount,
    currency: str,
    old_price,
    new_price,
    old_plan: str | None = None,
    old_bandwidth: str | None = None,
    old_traffic: str | None = None,
    bill_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """套餐价格已改写后再发通知。发送失败只返回说明，不抛出。"""
    today = today or date.today()
    title, body = build_plan_change_notice(
        asset,
        amount=amount,
        currency=currency,
        old_price=old_price,
        new_price=new_price,
        old_plan=old_plan,
        old_bandwidth=old_bandwidth,
        old_traffic=old_traffic,
    )
    stamp = bill_id if bill_id is not None else "plan"
    try:
        result = dispatch(
            session,
            kind="plan_change",
            title=title,
            body=body,
            target=f"asset:{asset.id}:bill:{stamp}",
            today=today,
            force=True,
        )
    except Exception:
        logger.exception("套餐调整通知发送失败")
        return {"ok": False, "message": "套餐已调整，但通知发送失败"}
    if not isinstance(result, dict):
        return {"ok": False, "message": "套餐已调整，但通知发送失败"}
    message = _plan_change_failure_message(result)
    if message:
        result = dict(result)
        result["message"] = message
    return result


def build_traffic_pack_notice(asset: Asset, *, amount, currency: str, traffic_size: str) -> tuple[str, str]:
    name = (asset.nickname or "").strip() or "未命名资产"
    lines = ["📦 已购买流量包", f"🖥 资产名称：{name}"]
    raw_ip = (asset.ip or "").strip()
    if raw_ip:
        parts = [part.strip() for part in raw_ip.replace(",", "\n").splitlines() if part.strip()]
        if parts:
            lines.append("🌐 IP：" + " / ".join(parts))
    ccy = (currency or asset.currency or "").upper()
    lines.append(f"📊 流量包：{traffic_size}")
    lines.append(f"💰 金额：{ccy} {money(amount)}")
    due = asset.next_renewal.isoformat() if asset.next_renewal else ""
    lines.append(f"📅 下次续费日：{due}")
    return f"流量包 · {name}", "\n".join(lines)


def _traffic_pack_failure_message(result: dict[str, Any]) -> str | None:
    from backend.app.services.notify_log import sanitize_text

    if result.get("skipped"):
        return None
    errors = _channel_error_lines(result.get("channels") or {})
    if result.get("ok"):
        if not errors:
            return None
        return sanitize_text("流量包已入账，部分通知渠道发送失败：" + "；".join(errors))
    detail = "；".join(errors) if errors else "发送失败"
    return sanitize_text(f"流量包已入账，但通知发送失败：{detail}")


def notify_traffic_pack(
    session: Session,
    asset: Asset,
    *,
    amount,
    currency: str,
    traffic_size: str,
    bill_id: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """流量包扣费落库后再发通知。发送失败只返回说明，不抛出。"""
    today = today or date.today()
    title, body = build_traffic_pack_notice(
        asset,
        amount=amount,
        currency=currency,
        traffic_size=traffic_size,
    )
    stamp = bill_id if bill_id is not None else "traffic"
    try:
        result = dispatch(
            session,
            kind="traffic_pack",
            title=title,
            body=body,
            target=f"asset:{asset.id}:bill:{stamp}",
            today=today,
            force=True,
        )
    except Exception:
        logger.exception("流量包通知发送失败")
        return {"ok": False, "message": "流量包已入账，但通知发送失败"}
    if not isinstance(result, dict):
        return {"ok": False, "message": "流量包已入账，但通知发送失败"}
    message = _traffic_pack_failure_message(result)
    if message:
        result = dict(result)
        result["message"] = message
    return result


def notify_balance_alerts(session: Session, today: date | None = None) -> list[dict[str, Any]]:
    """余额低于阈值、未来窗口缺口，以及自动续费失败。"""
    today = today or date.today()
    results: list[dict[str, Any]] = []
    for alert in build_alerts(session, today):
        kind = str(alert.get("kind") or "")
        if kind == "threshold":
            title = str(alert.get("message") or "余额低于阈值")
            body = (
                f"账户：{alert.get('provider_name', '')} / {alert.get('account_name', '')}\n"
                f"当前余额：{alert.get('currency', '')} {alert.get('balance', '')}\n"
                f"预警阈值：{alert.get('currency', '')} {alert.get('threshold', '')}"
            )
            target = f"account:{alert.get('account_id')}"
        elif kind == "gap":
            title = str(alert.get("message") or "余额缺口预警")
            body = (
                f"账户：{alert.get('provider_name', '')} / {alert.get('account_name', '')}\n"
                f"当前余额：{alert.get('currency', '')} {alert.get('balance', '')}\n"
                f"未来 {alert.get('days', '')} 天应付：{alert.get('currency', '')} {alert.get('needed', '')}\n"
                f"缺口：{alert.get('currency', '')} {alert.get('gap', '')}"
            )
            target = f"account:{alert.get('account_id')}"
        elif kind == "renewal_failed":
            title = str(alert.get("message") or "自动续费失败")
            body = title
            target = f"asset:{alert.get('asset_id')}"
        else:
            continue
        result = dispatch(
            session,
            kind=kind,
            title=title,
            body=body,
            target=target,
            today=today,
        )
        results.append({"target": target, **result})
    return results


def scan_notifications(session: Session, today: date | None = None) -> dict[str, Any]:
    """启动或自动续费后扫描到期与余额预警。"""
    today = today or date.today()
    upcoming = notify_upcoming(session, today)
    alerts = notify_balance_alerts(session, today)
    logger.info("提醒扫描完成：即将到期 %s 条，预警 %s 条", len(upcoming), len(alerts))
    cards: dict[str, Any] = {"card_upcoming": [], "card_confirm": []}
    try:
        from backend.app.services.card_alerts import scan_card_notifications
        from backend.app.services.card_schedule import ensure_charges

        ensure_charges(session, today)
        cards = scan_card_notifications(session, today)
    except Exception:
        logger.exception("信用卡提醒扫描失败，已忽略")
    return {"upcoming": upcoming, "alerts": alerts, **cards}
