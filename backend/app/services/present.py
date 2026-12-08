from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlmodel import Session

from backend.app.models import Account, Asset, Bill, PayAccount, Payment, PaymentFile, Provider
from backend.app.services.billing import asset_billing_cycle, asset_monthly_amount, cycle_label
from backend.app.services.finance import money, to_base
from backend.app.services.settings_svc import rates_decimal, read_settings


def asset_out(session: Session, asset: Asset, today: date | None = None) -> dict:
    today = today or date.today()
    settings = read_settings(session)
    rates = rates_decimal(settings)
    acc = session.get(Account, asset.account_id)
    prov = session.get(Provider, acc.provider_id) if acc else None
    cycle = asset_billing_cycle(asset)
    monthly = asset_monthly_amount(asset)
    return {
        "id": asset.id,
        "account_id": asset.account_id,
        "type": asset.type,
        "service_id": asset.service_id,
        "nickname": asset.nickname,
        "product_name": asset.product_name,
        "plan_name": asset.plan_name,
        "region": asset.region,
        "ip": asset.ip,
        "hostname": asset.hostname,
        "spec": asset.spec,
        "bandwidth": asset.bandwidth,
        "traffic_quota": asset.traffic_quota,
        "price": money(asset.price),
        "currency": asset.currency,
        "billing_cycle": cycle,
        "billing_cycle_label": cycle_label(cycle),
        "cycle_months": asset.cycle_months,
        "billing_start": asset.billing_start.isoformat() if asset.billing_start else None,
        "next_renewal": asset.next_renewal.isoformat(),
        "renew_policy": asset.renew_policy,
        "pay_method": asset.pay_method,
        "remind_days": asset.remind_days,
        "status": asset.status,
        "last_renewal_error": asset.last_renewal_error,
        "notes": asset.notes,
        "provider_id": prov.id if prov else None,
        "provider_name": prov.name if prov else None,
        "account_name": acc.name if acc else None,
        "days_left": (asset.next_renewal - today).days,
        "monthly_cost": monthly,
        "monthly_cost_base": to_base(monthly, asset.currency, rates, settings.base_currency),
        "created_at": asset.created_at.isoformat(),
        "updated_at": asset.updated_at.isoformat(),
    }


def account_out(session: Session, account: Account) -> dict:
    prov = session.get(Provider, account.provider_id)
    return {
        "id": account.id,
        "provider_id": account.provider_id,
        "provider_name": prov.name if prov else None,
        "name": account.name,
        "login_id": account.login_id,
        "currency": account.currency,
        "balance": money(account.balance),
        "low_balance_threshold": money(account.low_balance_threshold),
        "notes": account.notes,
        "created_at": account.created_at.isoformat(),
        "updated_at": account.updated_at.isoformat(),
    }


def bill_out(session: Session, bill: Bill) -> dict:
    acc = session.get(Account, bill.account_id)
    prov = session.get(Provider, acc.provider_id) if acc else None
    asset = session.get(Asset, bill.asset_id) if bill.asset_id else None
    amount_base = money(Decimal(str(bill.amount)) * Decimal(str(bill.fx_rate)))
    return {
        "id": bill.id,
        "asset_id": bill.asset_id,
        "account_id": bill.account_id,
        "category": bill.category,
        "amount": money(bill.amount),
        "currency": bill.currency,
        "fx_rate": bill.fx_rate,
        "amount_base": amount_base,
        "pay_method": bill.pay_method,
        "date": bill.date.isoformat(),
        "notes": bill.notes,
        "asset_nickname": asset.nickname if asset else None,
        "account_name": acc.name if acc else None,
        "provider_name": prov.name if prov else None,
        "created_at": bill.created_at.isoformat(),
        "payment_id": bill.payment_id,
    }


def payment_file_out(rec: PaymentFile) -> dict:
    return {
        "id": rec.id,
        "original_name": rec.original_name,
        "mime": rec.mime,
        "size": rec.size,
        "url": f"/api/payments/{rec.payment_id}/files/{rec.id}",
        "created_at": rec.created_at.isoformat(),
    }


def payment_out(session: Session, payment: Payment) -> dict:
    acc = session.get(Account, payment.account_id) if payment.account_id else None
    prov = session.get(Provider, acc.provider_id) if acc else None
    asset = session.get(Asset, payment.asset_id) if payment.asset_id else None
    pay_acc = session.get(PayAccount, payment.pay_account_id) if getattr(payment, "pay_account_id", None) else None
    from sqlmodel import select

    files = session.exec(select(PaymentFile).where(PaymentFile.payment_id == payment.id)).all()
    files = sorted(files, key=lambda f: f.id or 0)
    amount_base = money(Decimal(str(payment.amount)) * Decimal(str(payment.fx_rate)))
    fee = money(getattr(payment, "fee", None) or 0)
    fee_currency = getattr(payment, "fee_currency", None) or payment.currency
    fee_fx = Decimal(str(getattr(payment, "fee_fx_rate", None) or payment.fx_rate or 1))
    fee_base = money(fee * fee_fx)
    return {
        "id": payment.id,
        "kind": payment.kind,
        "title": payment.title,
        "account_id": payment.account_id,
        "asset_id": payment.asset_id,
        "pay_account_id": payment.pay_account_id if getattr(payment, "pay_account_id", None) else None,
        "pay_account_name": pay_acc.name if pay_acc else None,
        "pay_account_platform": pay_acc.platform if pay_acc else None,
        "pay_account_icon_url": f"/api/pay-accounts/{pay_acc.id}/icon" if pay_acc and pay_acc.icon_name else None,
        "amount": money(payment.amount),
        "currency": payment.currency,
        "fx_rate": payment.fx_rate,
        "amount_base": amount_base,
        "fee": fee,
        "fee_currency": fee_currency,
        "fee_fx_rate": fee_fx,
        "fee_base": fee_base,
        "paid_date": payment.paid_date.isoformat(),
        "channel": payment.channel,
        "reference": payment.reference,
        "notes": payment.notes,
        "provider_name": prov.name if prov else None,
        "account_name": acc.name if acc else None,
        "asset_nickname": asset.nickname if asset else None,
        "file_count": len(files),
        "files": [payment_file_out(f) for f in files],
        "created_at": payment.created_at.isoformat(),
    }
