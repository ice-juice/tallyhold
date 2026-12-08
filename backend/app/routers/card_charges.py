"""扣费记录：列表、待确认队列、结果确认、手工补录。"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import CardCharge
from backend.app.schemas import (
    CardChargeConfirmBatchIn,
    CardChargeConfirmIn,
    CardChargeIn,
)
from backend.app.services.card_schedule import confirm_charge, create_manual_charge
from backend.app.services.cards import (
    CHARGE_STATUSES,
    charge_out,
    pending_confirm_charges,
)
from backend.app.services.settings_svc import read_settings

router = APIRouter(prefix="/api/card-charges", tags=["card-charges"])


def _get_charge(session: Session, item_id: int) -> CardCharge:
    item = session.get(CardCharge, item_id)
    if not item:
        raise HTTPException(404, "扣费记录不存在")
    return item


@router.get("/pending")
def list_pending(card_id: int | None = None, session: Session = Depends(get_session)):
    today = date.today()
    settings = read_settings(session)
    rows = pending_confirm_charges(session, card_id=card_id, today=today)
    return [charge_out(session, row, today=today, settings=settings) for row in rows]


@router.get("")
def list_charges(
    card_id: int | None = None,
    subscription_id: int | None = None,
    status: str | None = None,
    pending_only: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
    session: Session = Depends(get_session),
):
    today = date.today()
    settings = read_settings(session)
    if pending_only:
        rows = pending_confirm_charges(session, card_id=card_id, today=today)
    else:
        stmt = select(CardCharge)
        if card_id is not None:
            stmt = stmt.where(CardCharge.card_id == card_id)
        if subscription_id is not None:
            stmt = stmt.where(CardCharge.subscription_id == subscription_id)
        if status:
            if status not in CHARGE_STATUSES:
                raise HTTPException(400, "扣费状态不在可选范围")
            stmt = stmt.where(CardCharge.status == status)
        if date_from is not None:
            stmt = stmt.where(CardCharge.planned_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(CardCharge.planned_date <= date_to)
        rows = session.exec(stmt).all()
        rows.sort(key=lambda r: (r.planned_date, r.id or 0), reverse=True)
    return [charge_out(session, row, today=today, settings=settings) for row in rows]


@router.post("")
def post_charge(payload: CardChargeIn, session: Session = Depends(get_session)):
    return charge_out(session, create_manual_charge(session, payload))


@router.post("/confirm-batch")
def confirm_batch(payload: CardChargeConfirmBatchIn, session: Session = Depends(get_session)):
    if not payload.ids:
        raise HTTPException(400, "请选择要确认的扣费")
    done: list[dict] = []
    failed: list[dict] = []
    for item_id in payload.ids:
        charge = session.get(CardCharge, item_id)
        if charge is None:
            failed.append({"id": item_id, "error": "记录不存在"})
            continue
        try:
            updated = confirm_charge(
                session, charge, payload.result, charged_date=payload.charged_date
            )
        except HTTPException as exc:
            failed.append({"id": item_id, "error": exc.detail})
            continue
        done.append(charge_out(session, updated))
    return {"ok": not failed, "done": done, "failed": failed}


@router.get("/{item_id}")
def get_charge(item_id: int, session: Session = Depends(get_session)):
    return charge_out(session, _get_charge(session, item_id))


@router.post("/{item_id}/confirm")
def post_confirm(
    item_id: int, payload: CardChargeConfirmIn, session: Session = Depends(get_session)
):
    charge = _get_charge(session, item_id)
    updated = confirm_charge(
        session,
        charge,
        payload.result,
        charged_date=payload.charged_date,
        amount=payload.amount,
        notes=payload.notes,
    )
    return charge_out(session, updated)


@router.delete("/{item_id}")
def remove_charge(item_id: int, session: Session = Depends(get_session)):
    charge = _get_charge(session, item_id)
    session.delete(charge)
    session.commit()
    return {"ok": True}
