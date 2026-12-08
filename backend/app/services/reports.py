from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlmodel import Session, select

from backend.app.models import Account, Asset, Payment, Provider
from backend.app.services.finance import last_day_of_month, money, to_base
from backend.app.services.present import payment_out
from backend.app.services.settings_svc import rates_decimal, read_settings


def month_end(year: int, month: int) -> date:
    return date(year, month, last_day_of_month(year, month))


def month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def expand_cash_items(rows: list[dict]) -> list[dict]:
    """实付明细把手续费拆成独立一行。金额用 fee，折算用手续费币种汇率，分类仍归原缴费。"""
    expanded: list[dict] = []
    for row in rows:
        principal = dict(row)
        principal["line_type"] = "principal"
        expanded.append(principal)
        fee = money(row.get("fee") or 0)
        if fee <= 0:
            continue
        title = (row.get("title") or "").strip()
        notes = (row.get("notes") or "").strip()
        expanded.append(
            {
                **row,
                "line_type": "fee",
                "title": f"{title} · 手续费" if title else "手续费",
                "amount": fee,
                "currency": row.get("fee_currency") or row.get("currency"),
                "fx_rate": row.get("fee_fx_rate") or row.get("fx_rate"),
                "amount_base": money(row.get("fee_base") or 0),
                "notes": f"{notes}；手续费" if notes else "手续费",
                "fee": money(0),
                "fee_base": money(0),
            }
        )
    return expanded


def cash_report(session: Session, year: int, month: int) -> dict:
    settings = read_settings(session)
    items = session.exec(select(Payment)).all()
    items = [p for p in items if p.paid_date.year == year and p.paid_date.month == month]
    items.sort(key=lambda p: (p.paid_date, p.id or 0))
    rows = expand_cash_items([payment_out(session, p) for p in items])
    total = money(sum((Decimal(str(r["amount_base"])) for r in rows), Decimal("0")))
    by_kind: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    by_account: dict[tuple, Decimal] = defaultdict(lambda: Decimal("0"))
    for r in rows:
        by_kind[r["kind"]] += Decimal(str(r["amount_base"]))
        by_account[(r["provider_name"] or "", r["account_name"] or "")] += Decimal(str(r["amount_base"]))
    return {
        "year": year,
        "month": month,
        "base_currency": settings.base_currency,
        "items": rows,
        "total_base": total,
        "by_kind": [{"kind": k, "amount_base": money(v)} for k, v in sorted(by_kind.items())],
        "by_account": [
            {"provider_name": k[0], "account_name": k[1], "amount_base": money(v)}
            for k, v in sorted(by_account.items())
        ],
    }


def _in_service(asset: Asset, start: date, end: date) -> bool:
    if asset.status == "archived":
        return False
    created = asset.created_at.date() if asset.created_at else start
    return created <= end


def accrual_report(session: Session, year: int, month: int) -> dict:
    settings = read_settings(session)
    rates = rates_decimal(settings)
    start = month_start(year, month)
    end = month_end(year, month)
    assets = session.exec(select(Asset)).all()
    rows = []
    for asset in assets:
        if not _in_service(asset, start, end):
            continue
        acc = session.get(Account, asset.account_id)
        prov = session.get(Provider, acc.provider_id) if acc else None
        from backend.app.services.billing import asset_billing_cycle, asset_monthly_amount, cycle_label

        cycle = asset_billing_cycle(asset)
        monthly = asset_monthly_amount(asset)
        base = to_base(monthly, asset.currency, rates, settings.base_currency)
        rows.append(
            {
                "asset_id": asset.id,
                "nickname": asset.nickname,
                "type": asset.type,
                "provider_name": prov.name if prov else None,
                "account_name": acc.name if acc else None,
                "account_id": asset.account_id,
                "price": money(asset.price),
                "currency": asset.currency,
                "billing_cycle": cycle,
                "billing_cycle_label": cycle_label(cycle),
                "cycle_months": asset.cycle_months,
                "monthly_cost": monthly,
                "monthly_cost_base": base,
                "status": asset.status,
            }
        )
    rows.sort(key=lambda r: (r["provider_name"] or "", r["account_name"] or "", r["nickname"] or ""))
    total = money(sum((Decimal(str(r["monthly_cost_base"])) for r in rows), Decimal("0")))
    by_account: dict[tuple, Decimal] = defaultdict(lambda: Decimal("0"))
    by_type: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for r in rows:
        by_account[(r["provider_name"] or "", r["account_name"] or "")] += Decimal(str(r["monthly_cost_base"]))
        by_type[r["type"]] += Decimal(str(r["monthly_cost_base"]))
    return {
        "year": year,
        "month": month,
        "base_currency": settings.base_currency,
        "items": rows,
        "total_base": total,
        "by_account": [
            {"provider_name": k[0], "account_name": k[1], "amount_base": money(v)}
            for k, v in sorted(by_account.items())
        ],
        "by_type": [{"type": k, "amount_base": money(v)} for k, v in sorted(by_type.items())],
    }


def reconcile_report(session: Session, year: int, month: int) -> dict:
    cash = cash_report(session, year, month)
    accrual = accrual_report(session, year, month)
    cash_map = {(x["provider_name"], x["account_name"]): Decimal(str(x["amount_base"])) for x in cash["by_account"]}
    acc_map = {(x["provider_name"], x["account_name"]): Decimal(str(x["amount_base"])) for x in accrual["by_account"]}
    keys = sorted(set(cash_map) | set(acc_map))
    by_account = []
    for key in keys:
        c = money(cash_map.get(key, Decimal("0")))
        a = money(acc_map.get(key, Decimal("0")))
        by_account.append(
            {
                "provider_name": key[0],
                "account_name": key[1],
                "cash_base": c,
                "accrual_base": a,
                "difference": money(c - a),
            }
        )
    cash_total = Decimal(str(cash["total_base"]))
    accrual_total = Decimal(str(accrual["total_base"]))
    return {
        "year": year,
        "month": month,
        "base_currency": cash["base_currency"],
        "cash_total": money(cash_total),
        "accrual_total": money(accrual_total),
        "difference": money(cash_total - accrual_total),
        "by_account": by_account,
        "cash": cash,
        "accrual": accrual,
    }
