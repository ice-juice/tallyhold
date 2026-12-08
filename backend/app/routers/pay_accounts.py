from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import PayAccount
from backend.app.schemas import PayAccountIn, PayAccountUpdate
from backend.app.services.pay_account import (
    clear_icon,
    create_pay_account,
    delete_pay_account,
    icon_path,
    pay_account_out,
    save_icon,
    update_pay_account,
)

router = APIRouter(prefix="/api/pay-accounts", tags=["pay-accounts"])


@router.get("")
def list_all(session: Session = Depends(get_session)):
    items = session.exec(select(PayAccount).order_by(PayAccount.platform, PayAccount.name)).all()
    return [pay_account_out(x) for x in items]


@router.post("")
def create(payload: PayAccountIn, session: Session = Depends(get_session)):
    return pay_account_out(create_pay_account(session, payload))


@router.get("/{item_id}")
def get_one(item_id: int, session: Session = Depends(get_session)):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    return pay_account_out(item)


@router.put("/{item_id}")
def update(item_id: int, payload: PayAccountUpdate, session: Session = Depends(get_session)):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    return pay_account_out(update_pay_account(session, item, payload))


@router.delete("/{item_id}")
def remove(item_id: int, session: Session = Depends(get_session)):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    delete_pay_account(session, item)
    return {"ok": True}


@router.post("/{item_id}/icon")
async def upload_icon(
    item_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    return pay_account_out(save_icon(session, item, file))


@router.get("/{item_id}/icon")
def download_icon(item_id: int, session: Session = Depends(get_session)):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    path = icon_path(item)
    if not path or not path.exists():
        raise HTTPException(404, "尚未上传图标")
    return FileResponse(path, media_type=item.icon_mime or "image/png")


@router.delete("/{item_id}/icon")
def remove_icon(item_id: int, session: Session = Depends(get_session)):
    item = session.get(PayAccount, item_id)
    if not item:
        raise HTTPException(404, "缴费账户不存在")
    return pay_account_out(clear_icon(session, item))
