from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

TWOPLACE = Decimal("0.01")
EIGHTPLACE = Decimal("0.00000001")


def D(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def money(value) -> Decimal:
    return D(value).quantize(TWOPLACE, rounding=ROUND_HALF_UP)


def last_day_of_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def is_month_end(d: date) -> bool:
    return d.day == last_day_of_month(d.year, d.month)


def add_months(d: date, months: int) -> date:
    """按自然月加减。起始日为月末，或目标月无对应日时，取目标月最后一天。"""
    if months == 0:
        return d
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    target_last = last_day_of_month(year, month)
    if is_month_end(d) or d.day > target_last:
        return date(year, month, target_last)
    return date(year, month, d.day)


def add_cycles(d: date, cycle_months: int, cycles: int = 1) -> date:
    if cycle_months < 1:
        raise ValueError("周期月数必须为正整数")
    if cycles < 1:
        raise ValueError("续费期数必须为正整数")
    return add_months(d, cycle_months * cycles)


def monthly_amount(price, cycle_months: int) -> Decimal:
    if cycle_months < 1:
        raise ValueError("周期月数必须为正整数")
    return money(D(price) / Decimal(cycle_months))


def rate_for(currency: str, rates: dict, base_currency: str) -> Decimal:
    if not currency:
        currency = base_currency
    if currency == base_currency:
        raw = rates.get(currency, 1)
        return D(raw) if raw not in (None, "") else Decimal("1")
    raw = rates.get(currency)
    if raw in (None, ""):
        return Decimal("1")
    return D(raw)


def to_base(amount, currency: str, rates: dict, base_currency: str) -> Decimal:
    return money(D(amount) * rate_for(currency, rates, base_currency))


def convert_via_base(amount, from_ccy: str, to_ccy: str, rates: dict, base_currency: str) -> Decimal:
    if from_ccy == to_ccy:
        return money(amount)
    base_amt = to_base(amount, from_ccy, rates, base_currency)
    dest_rate = rate_for(to_ccy, rates, base_currency)
    if dest_rate == 0:
        dest_rate = Decimal("1")
    return money(base_amt / dest_rate)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_range(start: date, months: int) -> list[str]:
    keys = []
    cursor = date(start.year, start.month, 1)
    for _ in range(months):
        keys.append(month_key(cursor))
        cursor = add_months(cursor, 1)
    return keys


def iter_forecast_dates(
    next_renewal: date,
    cycle_months: int,
    renew_policy: str,
    window_start: date,
    window_end: date,
    billing_cycle: str | None = None,
) -> list[date]:
    """生成窗口内的续费日。stop 策略返回空列表。"""
    if renew_policy == "stop":
        return []
    dates: list[date] = []
    cursor = next_renewal
    guard = 0
    limit = 400 if billing_cycle == "weekly" else 120
    while cursor <= window_end and guard < limit:
        if cursor >= window_start:
            dates.append(cursor)
        if billing_cycle:
            from backend.app.services.billing import add_billing_cycles

            cursor = add_billing_cycles(cursor, billing_cycle, 1)
        else:
            if cycle_months < 1:
                break
            cursor = add_cycles(cursor, cycle_months, 1)
        guard += 1
    return dates


def sum_forecast_by_month(
    assets: Iterable,
    rates: dict,
    base_currency: str,
    window_start: date,
    window_end: date,
) -> dict[str, Decimal]:
    buckets: dict[str, Decimal] = {}
    for asset in assets:
        if getattr(asset, "status", "active") != "active":
            continue
        from backend.app.services.billing import asset_billing_cycle

        for d in iter_forecast_dates(
            asset.next_renewal,
            int(asset.cycle_months or 1),
            asset.renew_policy,
            window_start,
            window_end,
            billing_cycle=asset_billing_cycle(asset),
        ):
            key = month_key(d)
            buckets[key] = buckets.get(key, Decimal("0")) + to_base(
                asset.price, asset.currency, rates, base_currency
            )
    return buckets
