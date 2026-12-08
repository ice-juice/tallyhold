import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import Account, Asset, Bill, Provider
from backend.app.services.alerts import build_alerts
from backend.app.services.finance import (
    add_months,
    month_key,
    month_range,
    money,
    sum_forecast_by_month,
    to_base,
)
from backend.app.services.present import account_out, asset_out
from backend.app.services.renewal import run_auto_renewals
from backend.app.services.settings_svc import rates_decimal, read_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/alerts")
def alerts(session: Session = Depends(get_session)):
    return build_alerts(session)


@router.post("/renewals/auto-run")
def auto_run(session: Session = Depends(get_session)):
    results = run_auto_renewals(session)
    try:
        from backend.app.services.notify import scan_notifications

        scan_notifications(session)
    except Exception:
        logger.exception("自动续费后提醒扫描失败，已忽略")
    return {"results": results}


@router.get("/calendar")
def calendar_month(year: int, month: int, session: Session = Depends(get_session)):
    assets = session.exec(select(Asset).where(Asset.status != "archived")).all()
    days: dict[int, list] = defaultdict(list)
    for asset in assets:
        if asset.next_renewal.year == year and asset.next_renewal.month == month:
            days[asset.next_renewal.day].append(asset_out(session, asset))
    return {"year": year, "month": month, "days": {str(k): v for k, v in sorted(days.items())}}


@router.get("/dashboard")
def dashboard(session: Session = Depends(get_session)):
    today = date.today()
    settings = read_settings(session)
    rates = rates_decimal(settings)
    assets = session.exec(select(Asset)).all()
    active = [a for a in assets if a.status == "active"]
    bills = session.exec(select(Bill)).all()

    monthly_total = Decimal("0")
    by_provider: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_account: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_type: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for asset in active:
        acc = session.get(Account, asset.account_id)
        prov = session.get(Provider, acc.provider_id) if acc else None
        from backend.app.services.billing import asset_monthly_amount

        m = to_base(asset_monthly_amount(asset), asset.currency, rates, settings.base_currency)
        monthly_total += m
        by_provider[prov.name if prov else "未分组"] += m
        by_account[f"{prov.name if prov else ''}/{acc.name if acc else ''}"] += m
        by_type[asset.type] += m

    this_month_paid = Decimal("0")
    actual = defaultdict(lambda: Decimal("0"))
    start_hist = date(today.year, today.month, 1)
    start_hist = add_months(start_hist, -11)
    hist_keys = month_range(start_hist, 12)
    for bill in bills:
        base_amt = money(Decimal(str(bill.amount)) * Decimal(str(bill.fx_rate)))
        key = month_key(bill.date)
        if key in hist_keys:
            actual[key] += base_amt
        if bill.date.year == today.year and bill.date.month == today.month:
            this_month_paid += base_amt

    pending = Decimal("0")
    for asset in active:
        if asset.renew_policy == "stop":
            continue
        if asset.next_renewal.year == today.year and asset.next_renewal.month == today.month:
            pending += to_base(asset.price, asset.currency, rates, settings.base_currency)

    window_end = add_months(today, 12)
    forecast_map = sum_forecast_by_month(active, rates, settings.base_currency, today, window_end)
    future_start = date(today.year, today.month, 1)
    future_keys = month_range(future_start, 12)

    remind = settings.remind_days
    upcoming = []
    for asset in active:
        days_left = (asset.next_renewal - today).days
        use_remind = asset.remind_days if asset.remind_days is not None else remind
        if days_left <= use_remind:
            upcoming.append(asset_out(session, asset))
    upcoming.sort(key=lambda x: x["next_renewal"])

    alert_list = build_alerts(session, today)
    alert_accounts = {a.get("account_id") for a in alert_list if a.get("account_id")}

    def series(keys, bucket):
        return [{"month": k, "amount": money(bucket.get(k, Decimal("0")))} for k in keys]

    def pie(mapping):
        return [{"name": k, "value": money(v)} for k, v in sorted(mapping.items()) if v > 0]

    accounts = session.exec(select(Account)).all()
    balance_by_ccy: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for acc in accounts:
        balance_by_ccy[acc.currency] += money(acc.balance)

    return {
        "base_currency": settings.base_currency,
        "cards": {
            "asset_count": len(active),
            "monthly": money(monthly_total),
            "annual": money(monthly_total * 12),
            "paid_this_month": money(this_month_paid),
            "pending_this_month": money(pending),
            "upcoming_count": len(upcoming),
            "alert_count": len(alert_accounts) or len([a for a in alert_list if a.get("kind") in ("threshold", "gap")]),
            "account_count": len(accounts),
        },
        "balances": [account_out(session, a) for a in accounts],
        "balance_by_currency": [{"currency": k, "amount": money(v)} for k, v in sorted(balance_by_ccy.items())],
        "actual_12m": series(hist_keys, actual),
        "forecast_12m": series(future_keys, forecast_map),
        "by_provider": pie(by_provider),
        "by_account": pie(by_account),
        "by_type": pie(by_type),
        "upcoming": upcoming,
        "alerts": alert_list,
    }
