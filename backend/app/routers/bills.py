from datetime import date
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import Account, Bill
from backend.app.schemas import BillIn
from backend.app.services.finance import money
from backend.app.services.present import bill_out
from backend.app.services.renewal import create_bill, write_txn
from backend.app.services.settings_svc import get_fx_rate

router = APIRouter(prefix="/api/bills", tags=["bills"])


@router.get("")
def list_bills(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    items = session.exec(select(Bill)).all()
    if year:
        items = [b for b in items if b.date.year == year]
    if month:
        items = [b for b in items if b.date.month == month]
    items.sort(key=lambda b: (b.date, b.id or 0), reverse=True)
    out = [bill_out(session, b) for b in items]
    totals: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for row in out:
        totals[(row["provider_name"] or "", row["account_name"] or "")] += Decimal(str(row["amount_base"]))
    summary = [
        {"provider_name": k[0], "account_name": k[1], "amount_base": money(v)}
        for k, v in sorted(totals.items())
    ]
    grand = money(sum((Decimal(str(x["amount_base"])) for x in out), Decimal("0")))
    return {"items": out, "summary": summary, "total_base": grand}


@router.post("")
def create_manual_bill(payload: BillIn, session: Session = Depends(get_session)):
    account = session.get(Account, payload.account_id)
    if not account:
        raise HTTPException(404, "账户不存在")
    currency = payload.currency or account.currency
    bill_date = payload.date or date.today()
    bill = create_bill(
        session,
        asset=None,
        account=account,
        category=payload.category,
        amount=payload.amount,
        currency=currency,
        pay_method=payload.pay_method,
        bill_date=bill_date,
        notes=payload.notes,
    )
    if payload.asset_id:
        bill.asset_id = payload.asset_id
        session.add(bill)
    if payload.pay_method == "balance":
        write_txn(
            session,
            account,
            "renewal_debit" if payload.category == "renewal" else "adjust",
            -money(payload.amount),
            bill.id,
            bill_date,
            payload.notes,
        )
    else:
        # 确保汇率已写入
        bill.fx_rate = get_fx_rate(session, currency)
        session.add(bill)
    session.commit()
    session.refresh(bill)
    return bill_out(session, bill)


@router.delete("/{bill_id}")
def delete_bill(bill_id: int, session: Session = Depends(get_session)):
    item = session.get(Bill, bill_id)
    if not item:
        raise HTTPException(404, "账单不存在")
    session.delete(item)
    session.commit()
    return {"ok": True}
