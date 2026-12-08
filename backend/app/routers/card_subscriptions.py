"""信用卡订阅扣费项。"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from backend.app.models import CardSubscription, CreditCard
from backend.app.db import get_session
from backend.app.schemas import (
    CardSubscriptionCancelIn,
    CardSubscriptionIn,
    CardSubscriptionUpdate,
)
from backend.app.services.card_schedule import (
    cancel_subscription,
    delete_subscription,
    ensure_charges_for_subscription,
    pause_subscription,
    resume_subscription,
)
from backend.app.services.cards import (
    SUBSCRIPTION_STATUSES,
    prepare_subscription_payload,
    subscription_out,
)
from backend.app.services.finance import money
from backend.app.services.settings_svc import read_settings

router = APIRouter(prefix="/api/card-subscriptions", tags=["card-subscriptions"])


def _get_sub(session: Session, item_id: int) -> CardSubscription:
    item = session.get(CardSubscription, item_id)
    if not item:
        raise HTTPException(404, "订阅不存在")
    return item


@router.get("")
def list_subscriptions(
    card_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
):
    stmt = select(CardSubscription)
    if card_id is not None:
        stmt = stmt.where(CardSubscription.card_id == card_id)
    if status:
        stmt = stmt.where(CardSubscription.status == status)
    rows = session.exec(stmt).all()
    keyword = (q or "").strip().lower()
    if keyword:
        rows = [
            row
            for row in rows
            if keyword in (row.name or "").lower()
            or keyword in (row.merchant or "").lower()
            or keyword in (row.notes or "").lower()
        ]
    rows.sort(key=lambda r: (r.next_charge, (r.name or "").lower()))
    today = date.today()
    settings = read_settings(session)
    return [subscription_out(session, row, today=today, settings=settings) for row in rows]


@router.post("")
def create_subscription(payload: CardSubscriptionIn, session: Session = Depends(get_session)):
    card = session.get(CreditCard, payload.card_id)
    if not card:
        raise HTTPException(400, "信用卡不存在")
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(400, "请填写订阅名称")
    if money(payload.amount) <= 0:
        raise HTTPException(400, "扣费金额必须大于 0")
    status = (payload.status or "active").strip()
    if status not in SUBSCRIPTION_STATUSES:
        raise HTTPException(400, "订阅状态不在可选范围")
    data = prepare_subscription_payload(
        {
            "billing_cycle": payload.billing_cycle,
            "cycle_months": payload.cycle_months,
            "billing_start": payload.billing_start,
            "next_charge": payload.next_charge,
        }
    )
    sub = CardSubscription(
        card_id=card.id,
        name=name,
        merchant=(payload.merchant or "").strip() or None,
        amount=money(payload.amount),
        currency=(payload.currency or card.currency or "USD").upper(),
        billing_cycle=data["billing_cycle"],
        cycle_months=data["cycle_months"],
        billing_start=data["billing_start"],
        next_charge=data["next_charge"],
        remind_days=payload.remind_days,
        status=status,
        notes=payload.notes,
    )
    session.add(sub)
    session.commit()
    session.refresh(sub)
    ensure_charges_for_subscription(session, sub)
    session.refresh(sub)
    return subscription_out(session, sub)


@router.get("/{item_id}")
def get_subscription(item_id: int, session: Session = Depends(get_session)):
    return subscription_out(session, _get_sub(session, item_id))


@router.put("/{item_id}")
def put_subscription(
    item_id: int, payload: CardSubscriptionUpdate, session: Session = Depends(get_session)
):
    sub = _get_sub(session, item_id)
    data = payload.model_dump(exclude_unset=True)

    if "card_id" in data and data["card_id"] is not None and data["card_id"] != sub.card_id:
        card = session.get(CreditCard, data["card_id"])
        if not card:
            raise HTTPException(400, "信用卡不存在")
        sub.card_id = card.id
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(400, "请填写订阅名称")
        sub.name = name
    if "merchant" in data:
        sub.merchant = (data["merchant"] or "").strip() or None
    if "amount" in data and data["amount"] is not None:
        if money(data["amount"]) <= 0:
            raise HTTPException(400, "扣费金额必须大于 0")
        sub.amount = money(data["amount"])
    if "currency" in data and data["currency"]:
        sub.currency = str(data["currency"]).upper()
    if "status" in data and data["status"]:
        status = str(data["status"]).strip()
        if status not in SUBSCRIPTION_STATUSES:
            raise HTTPException(400, "订阅状态不在可选范围")
        sub.status = status
    if "remind_days" in data:
        sub.remind_days = data["remind_days"]
    if "notes" in data:
        sub.notes = data["notes"]

    if any(key in data for key in ("billing_cycle", "billing_start", "next_charge")):
        prepared = prepare_subscription_payload(
            {
                "billing_cycle": data.get("billing_cycle", sub.billing_cycle),
                "cycle_months": sub.cycle_months,
                "billing_start": data.get("billing_start", sub.billing_start),
                "next_charge": data.get("next_charge")
                if "next_charge" in data
                else sub.next_charge,
            }
        )
        sub.billing_cycle = prepared["billing_cycle"]
        sub.cycle_months = prepared["cycle_months"]
        sub.billing_start = prepared["billing_start"]
        sub.next_charge = prepared["next_charge"]

    sub.updated_at = datetime.now()
    session.add(sub)
    session.commit()
    session.refresh(sub)
    ensure_charges_for_subscription(session, sub)
    session.refresh(sub)
    return subscription_out(session, sub)


@router.delete("/{item_id}")
def remove_subscription(item_id: int, session: Session = Depends(get_session)):
    sub = _get_sub(session, item_id)
    return {"ok": True, **delete_subscription(session, sub)}


@router.post("/{item_id}/cancel")
def do_cancel(
    item_id: int,
    payload: CardSubscriptionCancelIn | None = None,
    session: Session = Depends(get_session),
):
    sub = _get_sub(session, item_id)
    cancel_date = payload.cancel_date if payload else None
    result = cancel_subscription(session, sub, cancel_date)
    return {"subscription": subscription_out(session, sub), **result}


@router.post("/{item_id}/resume")
def do_resume(item_id: int, session: Session = Depends(get_session)):
    sub = _get_sub(session, item_id)
    return subscription_out(session, resume_subscription(session, sub))


@router.post("/{item_id}/pause")
def do_pause(item_id: int, session: Session = Depends(get_session)):
    sub = _get_sub(session, item_id)
    return subscription_out(session, pause_subscription(session, sub))
