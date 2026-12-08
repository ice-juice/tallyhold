"""扣费计划的生成、确认与订阅取消。

计划日到了不自动判定结果：记录留在 pending，进"待确认"队列，由用户确认。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.models import CardCharge, CardSubscription, CreditCard
from backend.app.services.billing import add_billing_cycles
from backend.app.services.cards import (
    CHARGE_STATUSES,
    effective_remind_days,
    prepare_subscription_payload,
)
from backend.app.services.finance import last_day_of_month, money, rate_for
from backend.app.services.settings_svc import rates_decimal, read_settings

logger = logging.getLogger(__name__)

EXTRA_HORIZON_DAYS = 60
MIN_PERIODS = 3
_GUARD_LIMIT = 400


def _fx_rate(currency: str, settings) -> str:
    rates = rates_decimal(settings)
    return rate_for((currency or settings.base_currency).upper(), rates, settings.base_currency)


def _existing_dates(session: Session, subscription_id: int) -> set[date]:
    rows = session.exec(
        select(CardCharge).where(CardCharge.subscription_id == subscription_id)
    ).all()
    return {row.planned_date for row in rows}


def ensure_charges_for_subscription(
    session: Session,
    sub: CardSubscription,
    *,
    today: date | None = None,
    settings=None,
    commit: bool = True,
) -> int:
    """在提醒窗口 + 30 天内按周期补齐 pending 计划。幂等。"""
    if sub.status != "active":
        return 0
    today = today or date.today()
    settings = settings or read_settings(session)
    card = session.get(CreditCard, sub.card_id)
    if card is None or card.status != "active":
        return 0

    horizon = effective_remind_days(sub, card, settings) + EXTRA_HORIZON_DAYS
    window_end = today + timedelta(days=horizon)
    taken = _existing_dates(session, sub.id)
    rate = _fx_rate(sub.currency, settings)

    created = 0
    cursor = sub.next_charge
    guard = 0
    periods = 0
    while guard < _GUARD_LIMIT:
        if cursor > window_end and periods >= MIN_PERIODS:
            break
        if cursor not in taken:
            session.add(
                CardCharge(
                    subscription_id=sub.id,
                    card_id=sub.card_id,
                    planned_date=cursor,
                    amount=money(sub.amount),
                    currency=sub.currency,
                    fx_rate=rate,
                    status="pending",
                )
            )
            taken.add(cursor)
            created += 1
        periods += 1
        cursor = add_billing_cycles(cursor, sub.billing_cycle, 1)
        guard += 1

    if created and commit:
        session.commit()
    return created


def ensure_charges(session: Session, today: date | None = None) -> int:
    """给所有在用订阅补齐计划。启动与每日扫描各调一次。"""
    today = today or date.today()
    settings = read_settings(session)
    subs = session.exec(
        select(CardSubscription).where(CardSubscription.status == "active")
    ).all()
    created = 0
    for sub in subs:
        created += ensure_charges_for_subscription(
            session, sub, today=today, settings=settings, commit=False
        )
    if created:
        session.commit()
    logger.info("信用卡扣费计划生成完成：新增 %s 条", created)
    return created


def _advance_subscription(sub: CardSubscription | None, planned_date: date) -> None:
    """一期结果确认后，把订阅的当前期指针推到下一期。"""
    if sub is None or sub.status != "active":
        return
    if sub.next_charge <= planned_date:
        sub.next_charge = add_billing_cycles(planned_date, sub.billing_cycle, 1)
        sub.updated_at = datetime.now()


def confirm_charge(
    session: Session,
    charge: CardCharge,
    result: str,
    *,
    charged_date: date | None = None,
    amount=None,
    notes: str | None = None,
    today: date | None = None,
) -> CardCharge:
    """确认一期扣费结果。不改动卡余额。"""
    if result not in ("paid", "unpaid", "skipped"):
        raise HTTPException(400, "确认结果只能是 paid、unpaid 或 skipped")
    if charge.status != "pending":
        raise HTTPException(400, "该扣费已确认过，如需更正请编辑记录")
    today = today or date.today()

    charge.status = result
    if result == "paid":
        charge.charged_date = charged_date or today
        if amount is not None:
            charge.amount = money(amount)
    else:
        charge.charged_date = None
    if notes is not None:
        charge.notes = notes

    sub = (
        session.get(CardSubscription, charge.subscription_id) if charge.subscription_id else None
    )
    _advance_subscription(sub, charge.planned_date)
    session.add(charge)
    if sub is not None:
        session.add(sub)
    session.commit()
    session.refresh(charge)
    if sub is not None:
        ensure_charges_for_subscription(session, sub, today=today)
    return charge


def create_manual_charge(session: Session, payload, *, today: date | None = None) -> CardCharge:
    today = today or date.today()
    settings = read_settings(session)
    card = session.get(CreditCard, payload.card_id)
    if card is None:
        raise HTTPException(404, "信用卡不存在")
    sub = None
    if payload.subscription_id is not None:
        sub = session.get(CardSubscription, payload.subscription_id)
        if sub is None:
            raise HTTPException(404, "订阅不存在")
        if sub.card_id != card.id:
            raise HTTPException(400, "订阅与信用卡不匹配")
        clash = session.exec(
            select(CardCharge).where(
                CardCharge.subscription_id == sub.id,
                CardCharge.planned_date == payload.planned_date,
            )
        ).first()
        if clash:
            raise HTTPException(400, "该订阅在这一天已有扣费记录")
    status = (payload.status or "pending").strip()
    if status not in CHARGE_STATUSES:
        raise HTTPException(400, "扣费状态不在可选范围")
    currency = (payload.currency or card.currency or settings.base_currency).upper()
    charge = CardCharge(
        subscription_id=sub.id if sub else None,
        card_id=card.id,
        planned_date=payload.planned_date,
        amount=money(payload.amount),
        currency=currency,
        fx_rate=_fx_rate(currency, settings),
        status=status,
        charged_date=payload.charged_date or (today if status == "paid" else None),
        notes=payload.notes,
    )
    session.add(charge)
    session.commit()
    session.refresh(charge)
    return charge


def month_cutoff(day: date) -> date:
    return date(day.year, day.month, last_day_of_month(day.year, day.month))


def cancel_subscription(
    session: Session, sub: CardSubscription, cancel_date: date | None = None
) -> dict:
    """取消订阅：取消当月的计划保留待确认，次月起不再生成、不再提醒。"""
    if sub.status == "cancelled":
        raise HTTPException(400, "该订阅已取消")
    cancel_date = cancel_date or date.today()
    cutoff = month_cutoff(cancel_date)

    pending = session.exec(
        select(CardCharge).where(
            CardCharge.subscription_id == sub.id,
            CardCharge.status == "pending",
        )
    ).all()
    removed = 0
    kept = 0
    for charge in pending:
        if charge.planned_date > cutoff:
            session.delete(charge)
            removed += 1
        else:
            kept += 1

    sub.status = "cancelled"
    sub.cancelled_at = cancel_date
    sub.updated_at = datetime.now()
    session.add(sub)
    session.commit()
    session.refresh(sub)
    return {"removed": removed, "kept": kept, "cutoff": cutoff, "cancelled_at": cancel_date}


def resume_subscription(
    session: Session, sub: CardSubscription, *, today: date | None = None
) -> CardSubscription:
    if sub.status == "active":
        raise HTTPException(400, "该订阅已在用")
    today = today or date.today()
    sub.status = "active"
    sub.cancelled_at = None
    if sub.next_charge <= today:
        data = prepare_subscription_payload(
            {"billing_cycle": sub.billing_cycle, "billing_start": today}, today=today
        )
        sub.next_charge = data["next_charge"]
    sub.updated_at = datetime.now()
    session.add(sub)
    session.commit()
    session.refresh(sub)
    ensure_charges_for_subscription(session, sub, today=today)
    return sub


def pause_subscription(session: Session, sub: CardSubscription) -> CardSubscription:
    if sub.status != "active":
        raise HTTPException(400, "只有在用的订阅可以暂停")
    sub.status = "paused"
    sub.updated_at = datetime.now()
    session.add(sub)
    session.commit()
    session.refresh(sub)
    return sub


def delete_subscription(session: Session, sub: CardSubscription) -> dict:
    """删除订阅：pending 计划一并删掉，已确认的历史保留并与订阅脱钩。"""
    charges = session.exec(
        select(CardCharge).where(CardCharge.subscription_id == sub.id)
    ).all()
    removed = 0
    detached = 0
    for charge in charges:
        if charge.status == "pending":
            session.delete(charge)
            removed += 1
        else:
            charge.subscription_id = None
            charge.notes = charge.notes or f"原订阅：{sub.name}"
            session.add(charge)
            detached += 1
    session.delete(sub)
    session.commit()
    return {"removed": removed, "detached": detached}
