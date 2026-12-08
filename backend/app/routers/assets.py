from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import Account, Asset, Bill
from backend.app.schemas import AssetIn, AssetUpdate, RenewIn, TransferIn
from backend.app.services.billing import (
    normalize_billing_cycle,
    parse_billing_cycle,
    prepare_asset_payload,
    stored_cycle_months,
)
from backend.app.services.present import asset_out
from backend.app.services.renewal import purchase_new_asset, renew_asset

router = APIRouter(prefix="/api/assets", tags=["assets"])


def _get(session: Session, asset_id: int) -> Asset:
    item = session.get(Asset, asset_id)
    if not item:
        raise HTTPException(404, "资产不存在")
    return item


_STATUS_LABEL = {"active": "在役", "expired": "过期", "archived": "已归档"}


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _key(value: str | None) -> str:
    return _clean(value).casefold()


def _ip_set(value: str | None) -> frozenset[str]:
    raw = (value or "").replace("，", ",").replace(";", ",").replace("\n", ",").replace("\r", ",")
    return frozenset(part.strip().casefold() for part in raw.split(",") if part.strip())


def _status_label(status: str | None) -> str:
    return _STATUS_LABEL.get(status or "", status or "未知")


def reject_duplicate_asset(
    session: Session,
    *,
    account_id: int,
    service_id: str | None,
    ip: str | None,
    nickname: str | None,
    exclude_id: int | None = None,
) -> None:
    """同一账户下，服务编号、整组 IP，或两者都空时的同名资产，不能再新增一条。"""
    items = session.exec(select(Asset).where(Asset.account_id == account_id)).all()
    sid = _key(service_id)
    tokens = _ip_set(ip)
    nick = _key(nickname)

    def others():
        for asset in items:
            if exclude_id is not None and asset.id == exclude_id:
                continue
            yield asset

    if sid:
        for asset in others():
            if _key(asset.service_id) == sid:
                shown = _clean(asset.service_id) or _clean(service_id)
                raise HTTPException(
                    409,
                    f"该账户下服务编号「{shown}」已有资产「{asset.nickname}」（{_status_label(asset.status)}）。请编辑原记录，不要重复新增。",
                )
    if tokens:
        for asset in others():
            if _ip_set(asset.ip) == tokens:
                shown = "、".join(sorted(tokens))
                raise HTTPException(
                    409,
                    f"该账户下 IP「{shown}」已有资产「{asset.nickname}」（{_status_label(asset.status)}）。请编辑原记录，不要重复新增。",
                )
    if not sid and not tokens and nick:
        for asset in others():
            if not _key(asset.service_id) and not _ip_set(asset.ip) and _key(asset.nickname) == nick:
                raise HTTPException(
                    409,
                    f"该账户下已有同名资产「{asset.nickname}」（{_status_label(asset.status)}），且都没有服务编号和 IP。请编辑原记录，或补上服务编号后再新增。",
                )


def _purchase_meta(deduct_balance: bool, record_purchase: bool, purchase: dict | None) -> dict:
    empty = {"debited_amount": None, "debit_currency": None, "balance_after": None}
    if not deduct_balance and not record_purchase:
        return {"balance_action": "none", **empty}
    if purchase is None:
        return {"balance_action": "skipped_zero", **empty}
    if deduct_balance and purchase.get("debited"):
        return {
            "balance_action": "deducted",
            "debited_amount": str(purchase["debited_amount"]),
            "debit_currency": purchase["debit_currency"],
            "balance_after": str(purchase["balance_after"]),
        }
    return {
        "balance_action": "recorded",
        "debited_amount": str(purchase.get("debited_amount") or "0"),
        "debit_currency": purchase.get("debit_currency"),
        "balance_after": str(purchase["balance_after"]) if purchase.get("balance_after") is not None else None,
    }


@router.get("")
def list_assets(
    q: str | None = None,
    provider_id: int | None = None,
    account_id: int | None = None,
    type: str | None = None,
    status: str | None = None,
    session: Session = Depends(get_session),
):
    items = session.exec(select(Asset)).all()
    result = []
    for asset in items:
        acc = session.get(Account, asset.account_id)
        if account_id and asset.account_id != account_id:
            continue
        if provider_id and (not acc or acc.provider_id != provider_id):
            continue
        if type and asset.type != type:
            continue
        if status and asset.status != status:
            continue
        if q:
            blob = " ".join(
                filter(
                    None,
                    [
                        asset.nickname,
                        asset.service_id,
                        asset.ip,
                        asset.hostname,
                        asset.product_name,
                        asset.plan_name,
                    ],
                )
            ).lower()
            if q.lower() not in blob:
                continue
        result.append(asset_out(session, asset))
    result.sort(key=lambda x: (x["next_renewal"], x["nickname"]))
    return result


@router.post("")
def create_asset(payload: AssetIn, session: Session = Depends(get_session)):
    if not session.get(Account, payload.account_id):
        raise HTTPException(404, "账户不存在")
    if payload.type not in ("dedicated", "vps", "other"):
        raise HTTPException(400, "资产类型无效")
    if payload.renew_policy not in ("manual", "auto", "stop"):
        raise HTTPException(400, "续费策略无效")
    if payload.pay_method not in ("balance", "external"):
        raise HTTPException(400, "付款方式无效")
    if payload.status not in ("active", "expired", "archived"):
        raise HTTPException(400, "状态无效")
    if payload.billing_cycle and not parse_billing_cycle(payload.billing_cycle):
        raise HTTPException(400, "缴费周期无效，请选择周缴、月缴、季缴或年缴")
    raw = payload.model_dump()
    record_purchase = bool(raw.pop("record_purchase", True))
    deduct_balance = bool(raw.pop("deduct_balance", False))
    confirm = bool(raw.pop("confirm", False))
    raw["nickname"] = _clean(raw.get("nickname"))
    raw["service_id"] = _clean(raw.get("service_id")) or None
    raw["ip"] = _clean(raw.get("ip")) or None
    if not raw["nickname"]:
        raise HTTPException(400, "资产昵称不能为空")
    reject_duplicate_asset(
        session,
        account_id=payload.account_id,
        service_id=raw["service_id"],
        ip=raw["ip"],
        nickname=raw["nickname"],
    )
    data = prepare_asset_payload(raw)
    item = Asset(**data)
    session.add(item)
    purchase = None
    try:
        if deduct_balance or record_purchase:
            session.flush()
            purchase = purchase_new_asset(
                session,
                item,
                confirm=confirm,
                pay_method="balance" if deduct_balance else None,
            )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(item)
    body = asset_out(session, item)
    body.update(_purchase_meta(deduct_balance, record_purchase, purchase))
    return body


@router.get("/{asset_id}")
def get_asset(asset_id: int, session: Session = Depends(get_session)):
    return asset_out(session, _get(session, asset_id))


@router.put("/{asset_id}")
def update_asset(asset_id: int, payload: AssetUpdate, session: Session = Depends(get_session)):
    item = _get(session, asset_id)
    data = payload.model_dump(exclude_unset=True)
    if "account_id" in data and not session.get(Account, data["account_id"]):
        raise HTTPException(404, "账户不存在")
    if "billing_cycle" in data:
        parsed = parse_billing_cycle(data["billing_cycle"])
        if not parsed:
            raise HTTPException(400, "缴费周期无效，请选择周缴、月缴、季缴或年缴")
        data["billing_cycle"] = parsed
        data["cycle_months"] = stored_cycle_months(parsed)
    elif "cycle_months" in data and data["cycle_months"] is not None:
        cycle = normalize_billing_cycle(item.billing_cycle, data["cycle_months"])
        data["billing_cycle"] = cycle
        data["cycle_months"] = stored_cycle_months(cycle)
    for k, v in data.items():
        setattr(item, k, v)
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return asset_out(session, item)


@router.delete("/{asset_id}")
def delete_asset(asset_id: int, confirm: bool = Query(False), session: Session = Depends(get_session)):
    item = _get(session, asset_id)
    if not confirm:
        raise HTTPException(400, "删除需要 confirm=true")
    bills = session.exec(select(Bill).where(Bill.asset_id == asset_id)).all()
    for bill in bills:
        bill.asset_id = None
        session.add(bill)
    session.delete(item)
    session.commit()
    return {"ok": True}


@router.post("/{asset_id}/renew")
def renew(asset_id: int, payload: RenewIn, session: Session = Depends(get_session)):
    item = _get(session, asset_id)
    result = renew_asset(
        session,
        item,
        cycles=payload.cycles,
        amount=payload.amount,
        pay_method=payload.pay_method,
        confirm=payload.confirm,
        pay_date=payload.date,
        notes=payload.notes,
        mode=payload.mode,
        new_price=payload.new_price,
        plan_name=payload.plan_name,
        set_plan_name="plan_name" in payload.model_fields_set,
        bandwidth=payload.bandwidth,
        set_bandwidth="bandwidth" in payload.model_fields_set,
        traffic_quota=payload.traffic_quota,
        set_traffic_quota="traffic_quota" in payload.model_fields_set,
        traffic_size=payload.traffic_size,
        record_payment=payload.record_payment,
    )
    body = {
        "ok": result["ok"],
        "asset": asset_out(session, result["asset"]) if result.get("asset") else None,
        "bill_id": result["bill"].id if result.get("bill") else None,
    }
    if result.get("notice_message"):
        body["notice_message"] = result["notice_message"]
    return body


@router.post("/{asset_id}/transfer")
def transfer(asset_id: int, payload: TransferIn, session: Session = Depends(get_session)):
    item = _get(session, asset_id)
    if not session.get(Account, payload.account_id):
        raise HTTPException(404, "目标账户不存在")
    item.account_id = payload.account_id
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return asset_out(session, item)


@router.post("/{asset_id}/archive")
def archive(asset_id: int, session: Session = Depends(get_session)):
    item = _get(session, asset_id)
    item.status = "archived"
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return asset_out(session, item)
