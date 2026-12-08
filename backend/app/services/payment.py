from __future__ import annotations

import shutil
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlmodel import Session, select

from backend.app.config import ALLOWED_RECEIPT_EXT, MAX_RECEIPT_BYTES, PAYMENT_UPLOAD_DIR
from backend.app.models import Account, Asset, PayAccount, Payment, PaymentFile
from backend.app.services.billing import apply_new_order_due
from backend.app.services.finance import money
from backend.app.services.present import payment_out
from backend.app.services.renewal import create_bill, renew_asset, write_txn
from backend.app.services.settings_svc import get_fx_rate

PAYMENT_KINDS = {"recharge", "new_order", "renewal", "other"}
PAYMENT_CHANNELS = {"alipay", "wechat", "bank", "card", "paypal", "usdt", "other"}


def _dir(payment_id: int) -> Path:
    path = PAYMENT_UPLOAD_DIR / str(payment_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_payment(session: Session, payload) -> Payment:
    kind = payload.kind
    if kind not in PAYMENT_KINDS:
        raise HTTPException(400, "缴费类型无效")
    channel = payload.channel or "other"
    if channel not in PAYMENT_CHANNELS:
        raise HTTPException(400, "支付渠道无效")
    amount = money(payload.amount)
    if amount <= 0:
        raise HTTPException(400, "金额必须为正")
    fee = money(getattr(payload, "fee", None) or 0)
    if fee < 0:
        raise HTTPException(400, "手续费不能为负")

    account = session.get(Account, payload.account_id) if payload.account_id else None
    if payload.account_id and not account:
        raise HTTPException(404, "账户不存在")
    asset = session.get(Asset, payload.asset_id) if payload.asset_id else None
    if payload.asset_id and not asset:
        raise HTTPException(404, "资产不存在")
    if kind == "recharge":
        if account is None:
            raise HTTPException(400, "余额充值必须关联平台账户")
        asset = None
    if kind == "renewal" and asset is None:
        raise HTTPException(400, "续费必须关联资产")
    pay_acc = session.get(PayAccount, payload.pay_account_id) if getattr(payload, "pay_account_id", None) else None
    if getattr(payload, "pay_account_id", None) and not pay_acc:
        raise HTTPException(404, "缴费账户不存在")

    if asset and account is None:
        account = session.get(Account, asset.account_id)

    currency = payload.currency or (account.currency if account else "USD")
    fee_currency = (getattr(payload, "fee_currency", None) or currency or "USD").strip() or currency
    paid = payload.paid_date or date.today()
    title = payload.title or {
        "recharge": "余额充值",
        "new_order": "购买新增",
        "renewal": "续费",
        "other": "其他实付",
    }.get(kind, "缴费")

    payment = Payment(
        kind=kind,
        title=title,
        account_id=account.id if account else None,
        asset_id=asset.id if asset else None,
        pay_account_id=pay_acc.id if pay_acc else None,
        amount=amount,
        currency=currency,
        fx_rate=get_fx_rate(session, currency),
        fee=fee,
        fee_currency=fee_currency,
        fee_fx_rate=get_fx_rate(session, fee_currency),
        paid_date=paid,
        channel=channel,
        reference=payload.reference,
        notes=payload.notes,
    )
    session.add(payment)
    session.flush()

    if kind == "recharge" and account:
        write_txn(
            session,
            account,
            "recharge",
            amount,
            None,
            paid,
            payload.notes or title,
            payment_id=payment.id,
        )

    cycles = getattr(payload, "cycles", 1) or 1
    will_renew = kind == "renewal" and payload.apply_renew and asset
    if kind in ("new_order", "renewal", "other") and account and payload.create_bill and not will_renew:
        category = "new_order" if kind == "new_order" else ("renewal" if kind == "renewal" else "other")
        create_bill(
            session,
            asset=asset,
            account=account,
            category=category,
            amount=amount,
            currency=currency,
            pay_method="external",
            bill_date=paid,
            notes=payload.notes or title,
            payment_id=payment.id,
        )

    if will_renew:
        result = renew_asset(
            session,
            asset,
            cycles=cycles,
            amount=amount,
            pay_method="external",
            pay_date=paid,
            notes=payload.notes or f"缴费记录 #{payment.id} 续费",
        )
        bill = result.get("bill")
        if bill:
            bill.payment_id = payment.id
            session.add(bill)
        session.refresh(asset)
    if kind == "new_order" and asset:
        apply_new_order_due(asset, paid)
        session.add(asset)

    session.commit()
    session.refresh(payment)
    return payment


def save_receipt(session: Session, payment: Payment, upload: UploadFile) -> PaymentFile:
    name = upload.filename or "receipt.bin"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_RECEIPT_EXT:
        raise HTTPException(400, f"不支持的文件类型：{ext or '无扩展名'}")
    raw = upload.file.read()
    if not raw:
        raise HTTPException(400, "空文件")
    if len(raw) > MAX_RECEIPT_BYTES:
        raise HTTPException(400, "单个凭证不能超过 12MB")
    stored = f"{uuid.uuid4().hex}{ext}"
    dest = _dir(payment.id) / stored
    dest.write_bytes(raw)
    rec = PaymentFile(
        payment_id=payment.id,
        original_name=name,
        stored_name=stored,
        mime=upload.content_type,
        size=len(raw),
    )
    session.add(rec)
    session.commit()
    session.refresh(rec)
    return rec


def file_path(rec: PaymentFile) -> Path:
    return PAYMENT_UPLOAD_DIR / str(rec.payment_id) / rec.stored_name


def delete_file(session: Session, rec: PaymentFile) -> None:
    path = file_path(rec)
    if path.exists():
        path.unlink()
    session.delete(rec)
    session.commit()


def delete_payment(session: Session, payment: Payment) -> None:
    from backend.app.models import BalanceTxn, Bill

    files = session.exec(select(PaymentFile).where(PaymentFile.payment_id == payment.id)).all()
    for rec in files:
        path = file_path(rec)
        if path.exists():
            path.unlink()
        session.delete(rec)
    folder = PAYMENT_UPLOAD_DIR / str(payment.id)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    for bill in session.exec(select(Bill).where(Bill.payment_id == payment.id)).all():
        bill.payment_id = None
        session.add(bill)
    for txn in session.exec(select(BalanceTxn).where(BalanceTxn.payment_id == payment.id)).all():
        txn.payment_id = None
        session.add(txn)
    session.delete(payment)
    session.commit()


def list_payments(
    session: Session,
    *,
    year: int | None = None,
    month: int | None = None,
    kind: str | None = None,
    account_id: int | None = None,
) -> list[dict]:
    items = session.exec(select(Payment)).all()
    if year:
        items = [p for p in items if p.paid_date.year == year]
    if month:
        items = [p for p in items if p.paid_date.month == month]
    if kind:
        items = [p for p in items if p.kind == kind]
    if account_id:
        items = [p for p in items if p.account_id == account_id]
    items.sort(key=lambda p: (p.paid_date, p.id or 0), reverse=True)
    return [payment_out(session, p) for p in items]


def month_filter(items, year: int | None, month: int | None, attr: str = "paid_date"):
    if year:
        items = [x for x in items if getattr(x, attr).year == year]
    if month:
        items = [x for x in items if getattr(x, attr).month == month]
    return items
