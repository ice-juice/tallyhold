"""按周 / 月 / 年统计每张卡的扣费，并汇总全部卡。

actual 口径只算已扣费（按实际扣费日落桶），planned 口径只算待扣费（按计划日落桶）。
未扣费与已跳过两边都不计入。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.models import CardAccount, CardCharge, CardSubscription, CreditCard
from backend.app.services.cards import card_display
from backend.app.services.finance import add_months, last_day_of_month, money
from backend.app.services.settings_svc import read_settings

GRANULARITIES = ("week", "month", "year")
DEFAULT_SPAN = {"week": 12, "month": 12, "year": 5}
# 默认区间留出未来几期，否则 planned 口径默认看不到任何数据。
DEFAULT_FUTURE = {"week": 3, "month": 3, "year": 1}


def bucket_key(day: date, granularity: str) -> str:
    if granularity == "week":
        iso = day.isocalendar()
        return f"{iso[0]:04d}-W{iso[1]:02d}"
    if granularity == "year":
        return f"{day.year:04d}"
    return f"{day.year:04d}-{day.month:02d}"


def bucket_label(key: str, granularity: str) -> str:
    if granularity == "week":
        year, week = key.split("-W")
        return f"{year} 年第 {int(week)} 周"
    if granularity == "year":
        return f"{key} 年"
    year, month = key.split("-")
    return f"{year} 年 {int(month)} 月"


def default_range(granularity: str, today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    span = DEFAULT_SPAN[granularity]
    ahead = DEFAULT_FUTURE[granularity]
    if granularity == "week":
        end = today + timedelta(days=6 - today.weekday() + 7 * ahead)
        start = end - timedelta(days=7 * span - 1)
        return start, end
    if granularity == "year":
        return date(today.year - (span - 1 - ahead), 1, 1), date(today.year + ahead, 12, 31)
    first = date(today.year, today.month, 1)
    start = add_months(first, -(span - 1 - ahead))
    last = add_months(first, ahead)
    return start, date(last.year, last.month, last_day_of_month(last.year, last.month))


def iter_bucket_keys(start: date, end: date, granularity: str) -> list[str]:
    keys: list[str] = []
    if granularity == "week":
        cursor = start - timedelta(days=start.weekday())
        while cursor <= end:
            keys.append(bucket_key(cursor, granularity))
            cursor += timedelta(days=7)
        return keys
    if granularity == "year":
        for year in range(start.year, end.year + 1):
            keys.append(f"{year:04d}")
        return keys
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        keys.append(bucket_key(cursor, granularity))
        cursor = add_months(cursor, 1)
    return keys


def _charge_base(charge: CardCharge) -> Decimal:
    return money(Decimal(str(charge.amount)) * Decimal(str(charge.fx_rate)))


def card_stats(
    session: Session,
    *,
    granularity: str = "month",
    start: date | None = None,
    end: date | None = None,
    card_id: int | None = None,
    basis: str = "both",
    today: date | None = None,
) -> dict:
    if granularity not in GRANULARITIES:
        raise HTTPException(400, "统计粒度只能是 week、month 或 year")
    if basis not in ("actual", "planned", "both"):
        raise HTTPException(400, "统计口径只能是 actual、planned 或 both")
    today = today or date.today()
    settings = read_settings(session)
    if start is None or end is None:
        d_start, d_end = default_range(granularity, today)
        start = start or d_start
        end = end or d_end
    if start > end:
        raise HTTPException(400, "开始日期不能晚于结束日期")

    stmt = select(CardCharge).where(CardCharge.status.in_(("paid", "pending")))
    if card_id is not None:
        stmt = stmt.where(CardCharge.card_id == card_id)
    charges = session.exec(stmt).all()

    want_actual = basis in ("actual", "both")
    want_planned = basis in ("planned", "both")

    keys = iter_bucket_keys(start, end, granularity)
    key_set = set(keys)
    cards: dict[int, CreditCard] = {}
    per_bucket: dict[str, dict[int, dict]] = defaultdict(dict)
    by_card: dict[int, dict] = {}
    by_sub: dict[str, dict] = {}
    by_merchant: dict[str, dict] = defaultdict(
        lambda: {"merchant": "", "actual_base": Decimal("0"), "planned_base": Decimal("0"), "count": 0}
    )
    totals = {"actual_base": Decimal("0"), "planned_base": Decimal("0"), "count": 0}

    for charge in charges:
        if charge.status == "paid":
            if not want_actual:
                continue
            anchor = charge.charged_date or charge.planned_date
            field = "actual_base"
        else:
            if not want_planned:
                continue
            anchor = charge.planned_date
            field = "planned_base"
        if anchor < start or anchor > end:
            continue
        key = bucket_key(anchor, granularity)
        if key not in key_set:
            continue

        card = cards.get(charge.card_id)
        if card is None:
            card = session.get(CreditCard, charge.card_id)
            if card is None:
                continue
            cards[charge.card_id] = card

        base = _charge_base(charge)
        slot = per_bucket[key].setdefault(
            charge.card_id,
            {
                "card_id": charge.card_id,
                "display_name": card_display(card),
                "actual_base": Decimal("0"),
                "planned_base": Decimal("0"),
                "count": 0,
            },
        )
        slot[field] += base
        slot["count"] += 1

        agg = by_card.setdefault(
            charge.card_id,
            {
                "card_id": charge.card_id,
                "display_name": card_display(card),
                "card_account_name": None,
                "actual_base": Decimal("0"),
                "planned_base": Decimal("0"),
                "count": 0,
            },
        )
        if agg["card_account_name"] is None:
            account = session.get(CardAccount, card.card_account_id)
            agg["card_account_name"] = account.name if account else ""
        agg[field] += base
        agg["count"] += 1

        sub = (
            session.get(CardSubscription, charge.subscription_id)
            if charge.subscription_id
            else None
        )
        sub_name = (sub.name if sub else None) or "手工补录"
        sub_key = f"{charge.card_id}:{sub_name}"
        sub_agg = by_sub.setdefault(
            sub_key,
            {
                "subscription_id": charge.subscription_id,
                "name": sub_name,
                "card_id": charge.card_id,
                "card_display_name": card_display(card),
                "actual_base": Decimal("0"),
                "planned_base": Decimal("0"),
                "count": 0,
            },
        )
        sub_agg[field] += base
        sub_agg["count"] += 1

        merchant = ((sub.merchant if sub else None) or sub_name).strip()
        m_agg = by_merchant[merchant]
        m_agg["merchant"] = merchant
        m_agg[field] += base
        m_agg["count"] += 1

        totals[field] += base
        totals["count"] += 1

    def _finish(row: dict) -> dict:
        out = dict(row)
        out["actual_base"] = money(row["actual_base"])
        out["planned_base"] = money(row["planned_base"])
        out["total_base"] = money(row["actual_base"] + row["planned_base"])
        return out

    buckets = []
    for key in keys:
        rows = [_finish(row) for row in per_bucket.get(key, {}).values()]
        rows.sort(key=lambda r: r["display_name"])
        actual = money(sum((Decimal(str(r["actual_base"])) for r in rows), Decimal("0")))
        planned = money(sum((Decimal(str(r["planned_base"])) for r in rows), Decimal("0")))
        buckets.append(
            {
                "key": key,
                "label": bucket_label(key, granularity),
                "per_card": rows,
                "actual_base": actual,
                "planned_base": planned,
                "total_base": money(actual + planned),
                "count": sum(int(r["count"]) for r in rows),
            }
        )

    card_rows = sorted(
        (_finish(row) for row in by_card.values()),
        key=lambda r: Decimal(str(r["total_base"])),
        reverse=True,
    )
    sub_rows = sorted(
        (_finish(row) for row in by_sub.values()),
        key=lambda r: Decimal(str(r["total_base"])),
        reverse=True,
    )
    merchant_rows = sorted(
        (_finish(row) for row in by_merchant.values()),
        key=lambda r: Decimal(str(r["total_base"])),
        reverse=True,
    )

    peak = max(buckets, key=lambda b: Decimal(str(b["total_base"]))) if buckets else None
    filled = [b for b in buckets if Decimal(str(b["total_base"])) > 0]
    average = (
        money(
            sum((Decimal(str(b["total_base"])) for b in filled), Decimal("0")) / len(filled)
        )
        if filled
        else money(0)
    )

    return {
        "granularity": granularity,
        "basis": basis,
        "start": start,
        "end": end,
        "base_currency": settings.base_currency,
        "buckets": buckets,
        "totals": _finish(totals),
        "average_base": average,
        "peak": {"key": peak["key"], "label": peak["label"], "total_base": peak["total_base"]}
        if peak
        else None,
        "card_count": len(card_rows),
        "by_card": card_rows,
        "by_subscription": sub_rows[:20],
        "by_merchant": merchant_rows[:20],
    }
