from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import Account, Provider
from backend.app.schemas import ProviderIn

router = APIRouter(prefix="/api/providers", tags=["providers"])


@router.get("")
def list_providers(session: Session = Depends(get_session)):
    items = session.exec(select(Provider).order_by(Provider.name)).all()
    return items


@router.post("")
def create_provider(payload: ProviderIn, session: Session = Depends(get_session)):
    exists = session.exec(select(Provider).where(Provider.name == payload.name)).first()
    if exists:
        raise HTTPException(400, "平台名称已存在")
    item = Provider(**payload.model_dump())
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.get("/{provider_id}")
def get_provider(provider_id: int, session: Session = Depends(get_session)):
    item = session.get(Provider, provider_id)
    if not item:
        raise HTTPException(404, "平台不存在")
    return item


@router.put("/{provider_id}")
def update_provider(provider_id: int, payload: ProviderIn, session: Session = Depends(get_session)):
    item = session.get(Provider, provider_id)
    if not item:
        raise HTTPException(404, "平台不存在")
    other = session.exec(select(Provider).where(Provider.name == payload.name)).first()
    if other and other.id != provider_id:
        raise HTTPException(400, "平台名称已存在")
    for k, v in payload.model_dump().items():
        setattr(item, k, v)
    from datetime import datetime

    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.delete("/{provider_id}")
def delete_provider(provider_id: int, session: Session = Depends(get_session)):
    item = session.get(Provider, provider_id)
    if not item:
        raise HTTPException(404, "平台不存在")
    acc = session.exec(select(Account).where(Account.provider_id == provider_id)).first()
    if acc:
        raise HTTPException(400, "请先删除或转移该平台下的账户")
    session.delete(item)
    session.commit()
    return {"ok": True}
