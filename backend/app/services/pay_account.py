from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlmodel import Session, select

from backend.app.config import ALLOWED_ICON_EXT, MAX_ICON_BYTES, PAY_ACCOUNT_UPLOAD_DIR
from backend.app.models import PayAccount, Payment


def pay_account_out(item: PayAccount) -> dict:
    return {
        "id": item.id,
        "name": item.name,
        "platform": item.platform,
        "email": item.email,
        "phone": item.phone,
        "identifier": item.identifier,
        "notes": item.notes,
        "icon_url": f"/api/pay-accounts/{item.id}/icon" if item.icon_name else None,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def icon_path(item: PayAccount) -> Path | None:
    if not item.icon_name:
        return None
    return PAY_ACCOUNT_UPLOAD_DIR / str(item.id) / item.icon_name


def create_pay_account(session: Session, payload) -> PayAccount:
    name = (payload.name or "").strip()
    platform = (payload.platform or "").strip()
    if not name:
        raise HTTPException(400, "请填写账户名称")
    if not platform:
        raise HTTPException(400, "请填写平台，如支付宝、USDT 钱包或交易所名称")
    item = PayAccount(
        name=name,
        platform=platform,
        email=(payload.email or None),
        phone=(payload.phone or None),
        identifier=(payload.identifier or None),
        notes=payload.notes,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def update_pay_account(session: Session, item: PayAccount, payload) -> PayAccount:
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if isinstance(v, str):
            v = v.strip() or None
        setattr(item, k, v)
    if not item.name:
        raise HTTPException(400, "账户名称不能为空")
    if not item.platform:
        raise HTTPException(400, "平台不能为空")
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def save_icon(session: Session, item: PayAccount, upload: UploadFile) -> PayAccount:
    name = upload.filename or "icon.png"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_ICON_EXT:
        raise HTTPException(400, f"图标仅支持 {', '.join(sorted(ALLOWED_ICON_EXT))}")
    raw = upload.file.read()
    if not raw:
        raise HTTPException(400, "空文件")
    if len(raw) > MAX_ICON_BYTES:
        raise HTTPException(400, "图标不能超过 2MB")
    folder = PAY_ACCOUNT_UPLOAD_DIR / str(item.id)
    folder.mkdir(parents=True, exist_ok=True)
    old = icon_path(item)
    if old and old.exists():
        old.unlink()
    stored = f"icon{ext}"
    (folder / stored).write_bytes(raw)
    item.icon_name = stored
    item.icon_mime = upload.content_type or "image/png"
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def clear_icon(session: Session, item: PayAccount) -> PayAccount:
    path = icon_path(item)
    if path and path.exists():
        path.unlink()
    item.icon_name = None
    item.icon_mime = None
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def delete_pay_account(session: Session, item: PayAccount) -> None:
    for payment in session.exec(select(Payment).where(Payment.pay_account_id == item.id)).all():
        payment.pay_account_id = None
        session.add(payment)
    path = icon_path(item)
    if path and path.parent.exists():
        for child in path.parent.iterdir():
            child.unlink()
        path.parent.rmdir()
    session.delete(item)
    session.commit()


def seed_pay_accounts(session: Session) -> None:
    if session.exec(select(PayAccount)).first():
        return
    defaults = [
        PayAccount(name="支付宝主号", platform="支付宝"),
        PayAccount(name="微信支付", platform="微信"),
        PayAccount(name="USDT 钱包", platform="USDT"),
        PayAccount(name="银行卡", platform="银行"),
    ]
    for item in defaults:
        session.add(item)
    session.commit()
