from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import Account, Asset, BalanceTxn, Provider
from backend.app.schemas import AccountIn, AccountUpdate, AmountIn, PaymentIn
from backend.app.services.finance import money
from backend.app.services.payment import create_payment
from backend.app.services.present import account_out
from backend.app.services.renewal import write_txn

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


@router.get("")
def list_accounts(provider_id: int | None = None, session: Session = Depends(get_session)):
    q = select(Account)
    if provider_id:
        q = q.where(Account.provider_id == provider_id)
    items = session.exec(q.order_by(Account.name)).all()
    return [account_out(session, a) for a in items]


@router.post("")
def create_account(payload: AccountIn, session: Session = Depends(get_session)):
    if not session.get(Provider, payload.provider_id):
        raise HTTPException(404, "平台不存在")
    exists = session.exec(
        select(Account).where(Account.provider_id == payload.provider_id, Account.name == payload.name)
    ).first()
    if exists:
        raise HTTPException(400, "同一平台下账户名已存在")
    item = Account(**payload.model_dump())
    session.add(item)
    session.commit()
    session.refresh(item)
    return account_out(session, item)


@router.get("/{account_id}")
def get_account(account_id: int, session: Session = Depends(get_session)):
    item = session.get(Account, account_id)
    if not item:
        raise HTTPException(404, "账户不存在")
    return account_out(session, item)


@router.put("/{account_id}")
def update_account(account_id: int, payload: AccountUpdate, session: Session = Depends(get_session)):
    item = session.get(Account, account_id)
    if not item:
        raise HTTPException(404, "账户不存在")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        other = session.exec(
            select(Account).where(Account.provider_id == item.provider_id, Account.name == data["name"])
        ).first()
        if other and other.id != account_id:
            raise HTTPException(400, "同一平台下账户名已存在")
    for k, v in data.items():
        setattr(item, k, v)
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return account_out(session, item)


@router.delete("/{account_id}")
def delete_account(account_id: int, session: Session = Depends(get_session)):
    item = session.get(Account, account_id)
    if not item:
        raise HTTPException(404, "账户不存在")
    active = session.exec(
        select(Asset).where(Asset.account_id == account_id, Asset.status != "archived")
    ).first()
    if active:
        raise HTTPException(400, "请先转移或删除该账户下未归档资产")
    leftovers = session.exec(select(Asset).where(Asset.account_id == account_id)).all()
    if leftovers:
        raise HTTPException(400, "仍有归档资产挂在该账户，请先删除或转移")
    session.delete(item)
    session.commit()
    return {"ok": True}


@router.get("/{account_id}/txns")
def list_txns(account_id: int, session: Session = Depends(get_session)):
    if not session.get(Account, account_id):
        raise HTTPException(404, "账户不存在")
    items = session.exec(
        select(BalanceTxn).where(BalanceTxn.account_id == account_id).order_by(BalanceTxn.id.desc())
    ).all()
    return items


@router.post("/{account_id}/recharge")
def recharge(account_id: int, payload: AmountIn, session: Session = Depends(get_session)):
    item = session.get(Account, account_id)
    if not item:
        raise HTTPException(404, "账户不存在")
    if payload.amount <= 0:
        raise HTTPException(400, "充值金额必须为正")
    create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=item.id,
            amount=money(payload.amount),
            currency=item.currency,
            paid_date=payload.date or date.today(),
            notes=payload.notes,
            title="充值平台账户",
        ),
    )
    session.refresh(item)
    return account_out(session, item)


@router.post("/{account_id}/adjust")
def adjust(account_id: int, payload: AmountIn, session: Session = Depends(get_session)):
    item = session.get(Account, account_id)
    if not item:
        raise HTTPException(404, "账户不存在")
    if payload.amount == 0:
        raise HTTPException(400, "调整金额不能为 0")
    write_txn(session, item, "adjust", money(payload.amount), None, payload.date or date.today(), payload.notes)
    session.commit()
    session.refresh(item)
    return account_out(session, item)
