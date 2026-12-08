from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.models import Account, Asset, BalanceTxn, Bill, Payment
from backend.app.services.billing import extend_asset_due
from backend.app.services.finance import money
from backend.app.services.settings_svc import get_fx_rate

logger = logging.getLogger(__name__)


class NeedConfirm(HTTPException):
    def __init__(self, balance: Decimal, required: Decimal, currency: str) -> None:
        super().__init__(
            status_code=409,
            detail={
                "code": "NEED_CONFIRM",
                "detail": f"账户余额 {currency} {balance} 不足支付 {currency} {required}，确认后允许余额为负",
                "balance": str(balance),
                "required": str(required),
                "currency": currency,
            },
        )


def _today() -> date:
    return date.today()


def write_txn(
    session: Session,
    account: Account,
    txn_type: str,
    amount: Decimal,
    bill_id: int | None,
    txn_date: date,
    notes: str | None,
    payment_id: int | None = None,
) -> BalanceTxn:
    account.balance = money(Decimal(str(account.balance)) + money(amount))
    account.updated_at = datetime.now()
    session.add(account)
    txn = BalanceTxn(
        account_id=account.id,
        type=txn_type,
        amount=money(amount),
        balance_after=account.balance,
        bill_id=bill_id,
        payment_id=payment_id,
        date=txn_date,
        notes=notes,
    )
    session.add(txn)
    return txn


def create_bill(
    session: Session,
    *,
    asset: Asset | None,
    account: Account,
    category: str,
    amount: Decimal,
    currency: str,
    pay_method: str,
    bill_date: date,
    notes: str | None,
    payment_id: int | None = None,
) -> Bill:
    bill = Bill(
        asset_id=asset.id if asset else None,
        account_id=account.id,
        category=category,
        amount=money(amount),
        currency=currency,
        fx_rate=get_fx_rate(session, currency),
        pay_method=pay_method,
        date=bill_date,
        notes=notes,
        payment_id=payment_id,
    )
    session.add(bill)
    session.flush()
    return bill


def purchase_new_asset(
    session: Session,
    asset: Asset,
    *,
    confirm: bool = False,
    pay_method: str | None = None,
) -> dict | None:
    """新购入账。余额付款扣平台账户；外部付款只记缴费和账单。价格为 0 时不记账。

    pay_method 只决定这一笔怎么付，不改资产上保存的续费默认方式。
    """
    charge = money(asset.price)
    if charge <= 0:
        return None
    if asset.id is None:
        session.add(asset)
        session.flush()
    account = session.get(Account, asset.account_id)
    if account is None:
        raise HTTPException(404, "账户不存在")
    if pay_method in ("balance", "external"):
        method = pay_method
    elif asset.pay_method in ("balance", "external"):
        method = asset.pay_method
    else:
        method = "external"
    pay_date = asset.billing_start or _today()
    debit = charge
    if method == "balance":
        from backend.app.services.finance import convert_via_base
        from backend.app.services.settings_svc import rates_decimal, read_settings

        settings = read_settings(session)
        debit = convert_via_base(
            charge, asset.currency, account.currency, rates_decimal(settings), settings.base_currency
        )
        if money(account.balance) < debit and not confirm:
            raise NeedConfirm(money(account.balance), debit, account.currency)

    name = (asset.nickname or "").strip() or "未命名资产"
    note = f"购买新增：{name}"
    payment = Payment(
        kind="new_order",
        title=f"购买新增 {name}"[:300],
        account_id=account.id,
        asset_id=asset.id,
        amount=charge,
        currency=asset.currency,
        fx_rate=get_fx_rate(session, asset.currency),
        fee=Decimal("0"),
        fee_currency=asset.currency,
        fee_fx_rate=get_fx_rate(session, asset.currency),
        paid_date=pay_date,
        channel="other",
        notes=note,
    )
    session.add(payment)
    session.flush()
    bill = create_bill(
        session,
        asset=asset,
        account=account,
        category="new_order",
        amount=charge,
        currency=asset.currency,
        pay_method=method,
        bill_date=pay_date,
        notes=note,
        payment_id=payment.id,
    )
    if method == "balance":
        write_txn(session, account, "purchase_debit", -debit, bill.id, pay_date, note, payment_id=payment.id)
    return {
        "payment": payment,
        "bill": bill,
        "debited": method == "balance",
        "debited_amount": debit if method == "balance" else Decimal("0"),
        "debit_currency": account.currency,
        "balance_after": account.balance,
    }


def record_external_payment(
    session: Session,
    *,
    kind: str,
    title: str,
    asset: Asset,
    account: Account,
    amount: Decimal,
    currency: str,
    paid: date,
    notes: str | None,
    bill: Bill,
) -> Payment | None:
    """外部付款补记一笔缴费记录，并挂到已有账单上。不改到期日，也不动余额。"""
    charge = money(amount)
    if charge <= 0:
        return None
    payment = Payment(
        kind=kind,
        title=(title or "缴费")[:300],
        account_id=account.id,
        asset_id=asset.id,
        amount=charge,
        currency=currency,
        fx_rate=get_fx_rate(session, currency),
        fee=Decimal("0"),
        fee_currency=currency,
        fee_fx_rate=get_fx_rate(session, currency),
        paid_date=paid,
        channel="other",
        notes=notes,
    )
    session.add(payment)
    session.flush()
    bill.payment_id = payment.id
    session.add(bill)
    return payment


def apply_balance_payment(
    session: Session,
    account: Account,
    amount: Decimal,
    bill: Bill,
    pay_date: date,
    notes: str | None,
    confirm: bool,
) -> None:
    required = money(amount)
    balance = money(account.balance)
    if balance < required and not confirm:
        raise NeedConfirm(balance, required, account.currency)
    write_txn(session, account, "renewal_debit", -required, bill.id, pay_date, notes)


def _prepare_charge(
    session: Session,
    asset: Asset,
    account: Account,
    *,
    charge: Decimal,
    method: str,
    confirm: bool,
    skip_insufficient: bool,
) -> tuple[Decimal, dict | None]:
    debit = charge
    if method != "balance":
        return debit, None
    from backend.app.services.finance import convert_via_base
    from backend.app.services.settings_svc import rates_decimal, read_settings

    settings = read_settings(session)
    debit = convert_via_base(
        charge, asset.currency, account.currency, rates_decimal(settings), settings.base_currency
    )
    if money(account.balance) < debit:
        if skip_insufficient:
            asset.last_renewal_error = "余额不足"
            asset.updated_at = datetime.now()
            session.add(asset)
            session.commit()
            session.refresh(asset)
            return debit, {"ok": False, "reason": "余额不足", "asset_id": asset.id}
        if not confirm:
            raise NeedConfirm(money(account.balance), debit, account.currency)
    return debit, None


def renew_asset(
    session: Session,
    asset: Asset,
    *,
    cycles: int = 1,
    amount: Decimal | None = None,
    pay_method: str | None = None,
    confirm: bool = False,
    pay_date: date | None = None,
    notes: str | None = None,
    skip_insufficient: bool = False,
    mode: str = "renew",
    new_price: Decimal | None = None,
    plan_name: str | None = None,
    set_plan_name: bool = False,
    bandwidth: str | None = None,
    set_bandwidth: bool = False,
    traffic_quota: str | None = None,
    set_traffic_quota: bool = False,
    traffic_size: str | None = None,
    record_payment: bool = False,
) -> dict:
    if mode == "traffic_pack":
        return buy_traffic_pack(
            session,
            asset,
            amount=amount,
            traffic_size=traffic_size,
            pay_method=pay_method,
            confirm=confirm,
            pay_date=pay_date,
            notes=notes,
            record_payment=record_payment,
        )
    if mode == "plan_change":
        return change_plan(
            session,
            asset,
            amount=amount,
            new_price=new_price,
            plan_name=plan_name,
            set_plan_name=set_plan_name,
            bandwidth=bandwidth,
            set_bandwidth=set_bandwidth,
            traffic_quota=traffic_quota,
            set_traffic_quota=set_traffic_quota,
            pay_method=pay_method,
            confirm=confirm,
            pay_date=pay_date,
            notes=notes,
            record_payment=record_payment,
        )
    if mode != "renew":
        raise HTTPException(400, "续费方式无效")
    if asset.status == "archived":
        raise HTTPException(400, "归档资产不可续费")
    account = session.get(Account, asset.account_id)
    if account is None:
        raise HTTPException(404, "账户不存在")
    method = pay_method or asset.pay_method
    if method not in ("balance", "external"):
        raise HTTPException(400, "付款方式无效")
    pay_date = pay_date or _today()
    charge = money(amount if amount is not None else Decimal(str(asset.price)) * cycles)
    if charge < 0:
        raise HTTPException(400, "续费金额不能为负")

    debit, blocked = _prepare_charge(
        session,
        asset,
        account,
        charge=charge,
        method=method,
        confirm=confirm,
        skip_insufficient=skip_insufficient,
    )
    if blocked:
        return blocked

    bill = create_bill(
        session,
        asset=asset,
        account=account,
        category="renewal",
        amount=charge,
        currency=asset.currency,
        pay_method=method,
        bill_date=pay_date,
        notes=notes or f"续费 {cycles} 个周期",
    )
    if method == "balance":
        apply_balance_payment(session, account, debit, bill, pay_date, notes, confirm=True)

    extend_asset_due(asset, cycles)
    if asset.status == "expired":
        asset.status = "active"
    asset.last_renewal_error = None
    asset.updated_at = datetime.now()
    session.add(asset)
    if record_payment and method == "external":
        name = (asset.nickname or "").strip() or "未命名资产"
        record_external_payment(
            session,
            kind="renewal",
            title=f"续费 {name}",
            asset=asset,
            account=account,
            amount=charge,
            currency=asset.currency,
            paid=pay_date,
            notes=notes or f"续费 {cycles} 个周期",
            bill=bill,
        )
    session.commit()
    session.refresh(asset)
    session.refresh(bill)
    payload = {"ok": True, "asset": asset, "bill": bill}
    notice = _safe_renewed_notice(
        session,
        asset,
        amount=charge,
        currency=asset.currency,
        bill_id=bill.id,
    )
    if notice:
        payload["notice_message"] = notice
    return payload


def _safe_renewed_notice(
    session: Session,
    asset: Asset,
    *,
    amount: Decimal,
    currency: str,
    bill_id: int | None,
) -> str | None:
    """续费已落库后再发通知。失败只记日志并返回说明，不影响续费结果。"""
    try:
        from backend.app.services.notify import notify_renewed

        result = notify_renewed(
            session,
            asset,
            amount=amount,
            currency=currency,
            bill_id=bill_id,
        )
    except Exception:
        logger.exception("已续费通知发送失败")
        return "续费已成功，但已续费通知发送失败"
    if not isinstance(result, dict):
        return "续费已成功，但已续费通知发送失败"
    message = result.get("message")
    return str(message) if message else None


def change_plan(
    session: Session,
    asset: Asset,
    *,
    amount: Decimal | None,
    new_price: Decimal | None,
    plan_name: str | None = None,
    set_plan_name: bool = False,
    bandwidth: str | None = None,
    set_bandwidth: bool = False,
    traffic_quota: str | None = None,
    set_traffic_quota: bool = False,
    pay_method: str | None = None,
    confirm: bool = False,
    pay_date: date | None = None,
    notes: str | None = None,
    record_payment: bool = False,
) -> dict:
    """升级/降级：按手动金额扣费，并改写之后的套餐价格。到期日不变。"""
    if asset.status == "archived":
        raise HTTPException(400, "归档资产不可调整套餐")
    if amount is None:
        raise HTTPException(400, "请填写本次扣费金额")
    if new_price is None:
        raise HTTPException(400, "请填写新的套餐金额")
    account = session.get(Account, asset.account_id)
    if account is None:
        raise HTTPException(404, "账户不存在")
    method = pay_method or asset.pay_method
    if method not in ("balance", "external"):
        raise HTTPException(400, "付款方式无效")
    charge = money(amount)
    price = money(new_price)
    if charge < 0:
        raise HTTPException(400, "扣费金额不能为负")
    if price < 0:
        raise HTTPException(400, "套餐金额不能为负")

    pay_date = pay_date or _today()
    old_price = money(asset.price)
    old_plan = asset.plan_name
    old_bandwidth = (asset.bandwidth or "").strip()
    old_traffic = (asset.traffic_quota or "").strip()
    due = asset.next_renewal
    debit, _blocked = _prepare_charge(
        session,
        asset,
        account,
        charge=charge,
        method=method,
        confirm=confirm,
        skip_insufficient=False,
    )

    next_plan = old_plan
    if set_plan_name:
        text = (plan_name or "").strip()
        next_plan = text[:300] or None
    next_bandwidth = asset.bandwidth
    if set_bandwidth:
        text = (bandwidth or "").strip()
        next_bandwidth = text[:200] or None
    next_traffic = asset.traffic_quota
    if set_traffic_quota:
        text = (traffic_quota or "").strip()
        next_traffic = text[:200] or None
    parts = [f"升级/降级：{asset.currency} {old_price} → {asset.currency} {price}"]
    if set_bandwidth and (next_bandwidth or "") != old_bandwidth:
        parts.append(f"带宽 {old_bandwidth or '未填写'} → {next_bandwidth or '未填写'}")
    if set_traffic_quota and (next_traffic or "") != old_traffic:
        parts.append(f"流量 {old_traffic or '未填写'} → {next_traffic or '未填写'}")
    change = "；".join(parts)
    extra = (notes or "").strip()
    bill_notes = f"{change}；{extra}" if extra else change

    bill = create_bill(
        session,
        asset=asset,
        account=account,
        category="plan_change",
        amount=charge,
        currency=asset.currency,
        pay_method=method,
        bill_date=pay_date,
        notes=bill_notes,
    )
    if method == "balance":
        apply_balance_payment(session, account, debit, bill, pay_date, extra or change, confirm=True)

    asset.price = price
    if set_plan_name:
        asset.plan_name = next_plan
    if set_bandwidth:
        asset.bandwidth = next_bandwidth
    if set_traffic_quota:
        asset.traffic_quota = next_traffic
    asset.next_renewal = due
    asset.last_renewal_error = None
    asset.updated_at = datetime.now()
    session.add(asset)
    if record_payment and method == "external":
        name = (asset.nickname or "").strip() or "未命名资产"
        record_external_payment(
            session,
            kind="other",
            title=f"升级/降级 {name}",
            asset=asset,
            account=account,
            amount=charge,
            currency=asset.currency,
            paid=pay_date,
            notes=bill_notes,
            bill=bill,
        )
    session.commit()
    session.refresh(asset)
    session.refresh(bill)
    payload = {"ok": True, "asset": asset, "bill": bill}
    notice = _safe_plan_change_notice(
        session,
        asset,
        amount=charge,
        currency=asset.currency,
        old_price=old_price,
        new_price=price,
        old_plan=old_plan,
        old_bandwidth=old_bandwidth,
        old_traffic=old_traffic,
        bill_id=bill.id,
    )
    if notice:
        payload["notice_message"] = notice
    return payload


def _safe_plan_change_notice(
    session: Session,
    asset: Asset,
    *,
    amount: Decimal,
    currency: str,
    old_price: Decimal,
    new_price: Decimal,
    old_plan: str | None,
    old_bandwidth: str | None = None,
    old_traffic: str | None = None,
    bill_id: int | None,
) -> str | None:
    try:
        from backend.app.services.notify import notify_plan_changed

        result = notify_plan_changed(
            session,
            asset,
            amount=amount,
            currency=currency,
            old_price=old_price,
            new_price=new_price,
            old_plan=old_plan,
            old_bandwidth=old_bandwidth,
            old_traffic=old_traffic,
            bill_id=bill_id,
        )
    except Exception:
        logger.exception("套餐调整通知发送失败")
        return "套餐已调整，但通知发送失败"
    if not isinstance(result, dict):
        return "套餐已调整，但通知发送失败"
    message = result.get("message")
    return str(message) if message else None


def buy_traffic_pack(
    session: Session,
    asset: Asset,
    *,
    amount: Decimal | None,
    traffic_size: str | None,
    pay_method: str | None = None,
    confirm: bool = False,
    pay_date: date | None = None,
    notes: str | None = None,
    record_payment: bool = False,
) -> dict:
    """流量用完后另购流量包。只记扣费，不改套餐价格和到期日。"""
    if asset.status == "archived":
        raise HTTPException(400, "归档资产不可购买流量包")
    if amount is None:
        raise HTTPException(400, "请填写本次扣费金额")
    size = (traffic_size or "").strip()
    if size.endswith("流量"):
        size = size[: -len("流量")].strip()
    if not size:
        raise HTTPException(400, "请填写购买的流量")
    if len(size) > 80:
        raise HTTPException(400, "流量包规格过长")
    account = session.get(Account, asset.account_id)
    if account is None:
        raise HTTPException(404, "账户不存在")
    method = pay_method or asset.pay_method
    if method not in ("balance", "external"):
        raise HTTPException(400, "付款方式无效")
    charge = money(amount)
    if charge < 0:
        raise HTTPException(400, "扣费金额不能为负")

    pay_date = pay_date or _today()
    due = asset.next_renewal
    kept_price = asset.price
    name = (asset.nickname or "").strip() or "未命名资产"
    detail = f"{name}购买 {size}流量，花费 {asset.currency} {charge}"
    extra = (notes or "").strip()
    bill_notes = f"{detail}；{extra}" if extra else detail
    debit, _blocked = _prepare_charge(
        session,
        asset,
        account,
        charge=charge,
        method=method,
        confirm=confirm,
        skip_insufficient=False,
    )

    bill = create_bill(
        session,
        asset=asset,
        account=account,
        category="traffic_pack",
        amount=charge,
        currency=asset.currency,
        pay_method=method,
        bill_date=pay_date,
        notes=bill_notes,
    )
    if method == "balance":
        apply_balance_payment(session, account, debit, bill, pay_date, extra or detail, confirm=True)

    asset.next_renewal = due
    asset.price = kept_price
    asset.updated_at = datetime.now()
    session.add(asset)
    if record_payment and method == "external":
        name = (asset.nickname or "").strip() or "未命名资产"
        record_external_payment(
            session,
            kind="other",
            title=f"{name} 流量包",
            asset=asset,
            account=account,
            amount=charge,
            currency=asset.currency,
            paid=pay_date,
            notes=bill_notes,
            bill=bill,
        )
    session.commit()
    session.refresh(asset)
    session.refresh(bill)
    payload = {"ok": True, "asset": asset, "bill": bill}
    notice = _safe_traffic_pack_notice(
        session,
        asset,
        amount=charge,
        currency=asset.currency,
        traffic_size=size,
        bill_id=bill.id,
    )
    if notice:
        payload["notice_message"] = notice
    return payload


def _safe_traffic_pack_notice(
    session: Session,
    asset: Asset,
    *,
    amount: Decimal,
    currency: str,
    traffic_size: str,
    bill_id: int | None,
) -> str | None:
    try:
        from backend.app.services.notify import notify_traffic_pack

        result = notify_traffic_pack(
            session,
            asset,
            amount=amount,
            currency=currency,
            traffic_size=traffic_size,
            bill_id=bill_id,
        )
    except Exception:
        logger.exception("流量包通知发送失败")
        return "流量包已入账，但通知发送失败"
    if not isinstance(result, dict):
        return "流量包已入账，但通知发送失败"
    message = result.get("message")
    return str(message) if message else None


def run_auto_renewals(session: Session, today: date | None = None) -> list[dict]:
    today = today or _today()
    assets = session.exec(
        select(Asset).where(Asset.status == "active", Asset.renew_policy == "auto")
    ).all()
    results: list[dict] = []
    for asset in assets:
        loops = 0
        while asset.next_renewal <= today and loops < 24:
            loops += 1
            before = asset.next_renewal
            try:
                result = renew_asset(
                    session,
                    asset,
                    cycles=1,
                    confirm=False,
                    pay_date=before,
                    notes="自动续费",
                    skip_insufficient=True,
                )
            except NeedConfirm:
                asset.last_renewal_error = "余额不足"
                session.add(asset)
                session.commit()
                results.append({"asset_id": asset.id, "ok": False, "reason": "余额不足"})
                break
            if not result.get("ok"):
                results.append({"asset_id": asset.id, "ok": False, "reason": result.get("reason")})
                break
            item = {"asset_id": asset.id, "ok": True, "next_renewal": str(asset.next_renewal)}
            if result.get("notice_message"):
                item["notice_message"] = result["notice_message"]
            results.append(item)
            session.refresh(asset)
    return results
