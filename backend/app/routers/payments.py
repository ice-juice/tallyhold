from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import Session

from backend.app.db import get_session
from backend.app.models import PayAccount, Payment, PaymentFile
from backend.app.schemas import PaymentIn, PaymentUpdate
from backend.app.services.finance import money
from backend.app.services.settings_svc import get_fx_rate
from backend.app.services.payment import (
    create_payment,
    delete_file,
    delete_payment,
    file_path,
    list_payments,
    save_receipt,
)
from backend.app.services.present import payment_file_out, payment_out

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.get("")
def list_all(
    year: int | None = None,
    month: int | None = None,
    kind: str | None = None,
    account_id: int | None = None,
    session: Session = Depends(get_session),
):
    items = list_payments(session, year=year, month=month, kind=kind, account_id=account_id)
    total = money(
        sum(
            (
                Decimal(str(x["amount_base"])) + Decimal(str(x.get("fee_base") or 0))
                for x in items
            ),
            Decimal("0"),
        )
    )
    return {"items": items, "total_base": total}


@router.post("")
def create(payload: PaymentIn, session: Session = Depends(get_session)):
    payment = create_payment(session, payload)
    return payment_out(session, payment)


@router.get("/{payment_id}")
def get_one(payment_id: int, session: Session = Depends(get_session)):
    item = session.get(Payment, payment_id)
    if not item:
        raise HTTPException(404, "缴费记录不存在")
    return payment_out(session, item)


@router.put("/{payment_id}")
def update(payment_id: int, payload: PaymentUpdate, session: Session = Depends(get_session)):
    item = session.get(Payment, payment_id)
    if not item:
        raise HTTPException(404, "缴费记录不存在")
    data = payload.model_dump(exclude_unset=True)
    fee_value = data.pop("fee", None)
    fee_currency = data.pop("fee_currency", None)
    if "pay_account_id" in data and data["pay_account_id"] is not None:
        if not session.get(PayAccount, data["pay_account_id"]):
            raise HTTPException(404, "缴费账户不存在")
    for k, v in data.items():
        setattr(item, k, v)
    if fee_value is not None or fee_currency is not None:
        if fee_value is not None:
            fee = money(fee_value)
            if fee < 0:
                raise HTTPException(400, "手续费不能为负")
            item.fee = fee
        item.fee_currency = (fee_currency or item.fee_currency or item.currency or "USD").strip()
        item.fee_fx_rate = get_fx_rate(session, item.fee_currency)
    session.add(item)
    session.commit()
    session.refresh(item)
    return payment_out(session, item)


@router.delete("/{payment_id}")
def remove(payment_id: int, session: Session = Depends(get_session)):
    item = session.get(Payment, payment_id)
    if not item:
        raise HTTPException(404, "缴费记录不存在")
    delete_payment(session, item)
    return {"ok": True}


@router.post("/{payment_id}/files")
async def upload_files(
    payment_id: int,
    files: list[UploadFile] = File(...),
    session: Session = Depends(get_session),
):
    item = session.get(Payment, payment_id)
    if not item:
        raise HTTPException(404, "缴费记录不存在")
    saved = []
    for upload in files:
        saved.append(payment_file_out(save_receipt(session, item, upload)))
    return {"files": saved}


@router.get("/{payment_id}/files/{file_id}")
def download_file(payment_id: int, file_id: int, session: Session = Depends(get_session)):
    rec = session.get(PaymentFile, file_id)
    if not rec or rec.payment_id != payment_id:
        raise HTTPException(404, "凭证不存在")
    path = file_path(rec)
    if not path.exists():
        raise HTTPException(404, "文件已丢失")
    media = rec.mime or "application/octet-stream"
    return FileResponse(path, media_type=media, filename=rec.original_name)


@router.delete("/{payment_id}/files/{file_id}")
def remove_file(payment_id: int, file_id: int, session: Session = Depends(get_session)):
    rec = session.get(PaymentFile, file_id)
    if not rec or rec.payment_id != payment_id:
        raise HTTPException(404, "凭证不存在")
    delete_file(session, rec)
    return {"ok": True}
