"""信用卡两类通知：扣费前预提醒、到期确认提醒。

预提醒无条件发送（窗口内有待扣就发），余额只决定文案里的充足标记。
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlmodel import Session, select

from backend.app.models import CardAccount, CreditCard
from backend.app.services.cards import (
    card_display,
    card_due_window,
    pending_confirm_charges,
)
from backend.app.services.finance import money
from backend.app.services.settings_svc import read_settings

logger = logging.getLogger(__name__)

_EMAIL_WRAP = (
    "<div style=\"font-family:'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;"
    "font-size:15px;line-height:1.75;color:#1d2433\">{body}</div>"
)


def _esc(text: Any) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _card_title(session: Session, card: CreditCard) -> str:
    account = session.get(CardAccount, card.card_account_id)
    prefix = f"{account.name} / " if account else ""
    return f"{prefix}{card_display(card)}"


def _balance_lines(card: CreditCard, window: dict) -> tuple[str, str]:
    state = window["balance_state"]
    ccy = window.get("balance_currency") or card.currency
    label = "账户余额" if window.get("balance_mode") == "account" else "当前余额"
    if state == "unknown":
        plain = f"{label}未维护，请自行确认" if label == "账户余额" else "余额未维护，请自行确认"
        html = f"ℹ️ {_esc(plain)}"
        return html, f"ℹ️ {plain}"
    if window.get("balance_mode") == "account":
        shared = f"账户内待扣合计 {ccy} {window.get('account_due')}"
        if state == "sufficient":
            plain = f"{label} {ccy} {window['balance']}，{shared}，充足"
        else:
            plain = (
                f"{label} {ccy} {window['balance']}，{shared}"
                f" → 缺口 {ccy} {window['gap']}，请充值"
            )
        mark = "✅" if state == "sufficient" else "⚠️"
        html = f"{mark} {_esc(plain)}" if state == "sufficient" else f"{mark} <b>{_esc(plain)}</b>"
        return html, f"{mark} {plain}"
    if state == "sufficient":
        plain = f"当前余额 {ccy} {window['balance']}，充足"
        return f"✅ {_esc(plain)}", f"✅ {plain}"
    plain = (
        f"当前余额 {ccy} {window['balance']} → 缺口 {ccy} {window['gap']}，请充值"
    )
    return f"⚠️ <b>{_esc(plain)}</b>", f"⚠️ {plain}"


def build_upcoming_digest(
    session: Session, card: CreditCard, window: dict, *, today: date
) -> dict[str, Any]:
    name = _card_title(session, card)
    rows_html: list[str] = []
    rows_plain: list[str] = []
    for index, item in enumerate(window["items"], 1):
        line = (
            f"{index}. {item['planned_date'].isoformat()} "
            f"{item['name']} {item['currency']} {item['amount']}"
        )
        rows_html.append(f"• <code>{_esc(line)}</code>")
        rows_plain.append(f"• {line}")

    bal_html, bal_plain = _balance_lines(card, window)
    head_html = (
        f"💳 <b>信用卡扣费提醒</b>\n"
        f"🗓 通知日期：<code>{today.isoformat()}</code>\n"
        f"🏦 卡片：<b>{_esc(name)}</b>\n"
        f"⏳ 未来 {window['days']} 天 <b>{window['count']}</b> 笔，"
        f"合计 <b>{_esc(card.currency)} {window['due']}</b>"
    )
    head_plain = (
        f"💳 信用卡扣费提醒\n"
        f"🗓 通知日期：{today.isoformat()}\n"
        f"🏦 卡片：{name}\n"
        f"⏳ 未来 {window['days']} 天 {window['count']} 笔，"
        f"合计 {card.currency} {window['due']}"
    )
    html = head_html + "\n\n" + "\n".join(rows_html) + "\n\n" + bal_html
    plain = head_plain + "\n\n" + "\n".join(rows_plain) + "\n\n" + bal_plain
    if len(html) > 3900:
        html = html[:3850] + "\n\n…"
        plain = plain[:3850] + "\n\n…"
    return {
        "title": f"信用卡扣费提醒 · {name} · {window['count']} 笔",
        "html": html,
        "plain": plain,
        "email_html": _EMAIL_WRAP.format(body=html.replace("\n", "<br>")),
    }


def build_confirm_digest(
    session: Session, card: CreditCard, charges: list, *, today: date
) -> dict[str, Any]:
    from backend.app.models import CardSubscription

    name = _card_title(session, card)
    total: dict[str, Any] = {}
    rows_html: list[str] = []
    rows_plain: list[str] = []
    for index, charge in enumerate(charges, 1):
        sub = (
            session.get(CardSubscription, charge.subscription_id)
            if charge.subscription_id
            else None
        )
        label = (sub.name if sub else None) or (charge.notes or "手工补录")
        overdue = (today - charge.planned_date).days
        suffix = f"（已逾期 {overdue} 天）" if overdue > 0 else ""
        line = (
            f"{index}. {charge.planned_date.isoformat()} {label} "
            f"{charge.currency} {money(charge.amount)}{suffix}"
        )
        rows_html.append(f"• <code>{_esc(line)}</code>")
        rows_plain.append(f"• {line}")
        total[charge.currency] = total.get(charge.currency, money(0)) + money(charge.amount)

    totals = "、".join(f"{ccy} {amount}" for ccy, amount in sorted(total.items()))
    head_html = (
        f"❓ <b>扣费待确认</b>\n"
        f"🗓 通知日期：<code>{today.isoformat()}</code>\n"
        f"🏦 卡片：<b>{_esc(name)}</b>\n"
        f"📦 共 <b>{len(charges)}</b> 笔，合计 <b>{_esc(totals)}</b>"
    )
    head_plain = (
        f"❓ 扣费待确认\n"
        f"🗓 通知日期：{today.isoformat()}\n"
        f"🏦 卡片：{name}\n"
        f"📦 共 {len(charges)} 笔，合计 {totals}"
    )
    tail = "请在应用内确认是否已扣费成功"
    html = head_html + "\n\n" + "\n".join(rows_html) + f"\n\n👉 {_esc(tail)}"
    plain = head_plain + "\n\n" + "\n".join(rows_plain) + f"\n\n👉 {tail}"
    if len(html) > 3900:
        html = html[:3850] + "\n\n…"
        plain = plain[:3850] + "\n\n…"
    return {
        "title": f"扣费待确认 · {name} · {len(charges)} 笔",
        "html": html,
        "plain": plain,
        "email_html": _EMAIL_WRAP.format(body=html.replace("\n", "<br>")),
    }


def _active_cards(session: Session) -> list[CreditCard]:
    cards = session.exec(select(CreditCard).where(CreditCard.status == "active")).all()
    return sorted(cards, key=lambda c: (c.card_account_id, (c.name or "").lower()))


def notify_card_upcoming(
    session: Session, today: date | None = None
) -> list[dict[str, Any]]:
    from backend.app.services.notify import dispatch

    today = today or date.today()
    settings = read_settings(session)
    if not settings.notify_card_enabled:
        return []
    results: list[dict[str, Any]] = []
    for card in _active_cards(session):
        window = card_due_window(session, card, today=today, settings=settings)
        if not window["items"]:
            continue
        digest = build_upcoming_digest(session, card, window, today=today)
        result = dispatch(
            session,
            kind="card_upcoming",
            title=digest["title"],
            body=digest["plain"],
            html=digest["email_html"],
            parse_mode="HTML",
            target=f"card:{card.id}",
            today=today,
            audience="card",
        )
        results.append(
            {
                "card_id": card.id,
                "count": window["count"],
                "balance_state": window["balance_state"],
                **result,
            }
        )
    return results


def notify_card_confirm(
    session: Session, today: date | None = None
) -> list[dict[str, Any]]:
    from backend.app.services.notify import dispatch

    today = today or date.today()
    settings = read_settings(session)
    if not settings.notify_card_enabled:
        return []
    results: list[dict[str, Any]] = []
    for card in _active_cards(session):
        charges = pending_confirm_charges(session, card_id=card.id, today=today)
        if not charges:
            continue
        digest = build_confirm_digest(session, card, charges, today=today)
        result = dispatch(
            session,
            kind="card_charge_confirm",
            title=digest["title"],
            body=digest["plain"],
            html=digest["email_html"],
            parse_mode="HTML",
            target=f"card:{card.id}:confirm",
            today=today,
            audience="card",
        )
        results.append({"card_id": card.id, "count": len(charges), **result})
    return results


def scan_card_notifications(
    session: Session, today: date | None = None
) -> dict[str, Any]:
    today = today or date.today()
    upcoming = notify_card_upcoming(session, today)
    confirm = notify_card_confirm(session, today)
    logger.info(
        "信用卡提醒扫描完成：预提醒 %s 条，待确认 %s 条", len(upcoming), len(confirm)
    )
    return {"card_upcoming": upcoming, "card_confirm": confirm}
