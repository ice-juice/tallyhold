from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from backend.app.services.finance import D, add_months, money

BILLING_CYCLES = ("weekly", "monthly", "quarterly", "yearly")

CYCLE_LABELS = {
    "weekly": "周缴",
    "monthly": "月缴",
    "quarterly": "季缴",
    "yearly": "年缴",
}

CYCLE_ALIASES = {
    "weekly": "weekly",
    "week": "weekly",
    "周": "weekly",
    "周缴": "weekly",
    "monthly": "monthly",
    "month": "monthly",
    "月": "monthly",
    "月缴": "monthly",
    "每月": "monthly",
    "quarterly": "quarterly",
    "quarter": "quarterly",
    "季": "quarterly",
    "季缴": "quarterly",
    "yearly": "yearly",
    "year": "yearly",
    "年": "yearly",
    "年缴": "yearly",
}

CYCLE_MONTHS = {
    "monthly": 1,
    "quarterly": 3,
    "yearly": 12,
}


def cycle_label(cycle: str | None) -> str:
    if not cycle:
        return CYCLE_LABELS["monthly"]
    return CYCLE_LABELS.get(cycle, cycle)


def parse_billing_cycle(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in CYCLE_ALIASES:
        return CYCLE_ALIASES[text]
    key = text.lower()
    return CYCLE_ALIASES.get(key)


def map_cycle_months(months: int | None) -> str:
    try:
        n = int(months or 0)
    except (TypeError, ValueError):
        return "monthly"
    if n < 1:
        return "monthly"
    exact = {1: "monthly", 3: "quarterly", 12: "yearly"}
    if n in exact:
        return exact[n]
    candidates = (("monthly", 1), ("quarterly", 3), ("yearly", 12))
    return min(candidates, key=lambda item: (abs(n - item[1]), item[1]))[0]


def stored_cycle_months(cycle: str) -> int:
    return CYCLE_MONTHS.get(cycle, 1)


def normalize_billing_cycle(billing_cycle=None, cycle_months=None) -> str:
    parsed = parse_billing_cycle(billing_cycle)
    if parsed:
        return parsed
    return map_cycle_months(cycle_months)


def asset_billing_cycle(asset) -> str:
    parsed = parse_billing_cycle(getattr(asset, "billing_cycle", None))
    if parsed:
        return parsed
    return map_cycle_months(getattr(asset, "cycle_months", 1))


def add_billing_cycles(d: date, billing_cycle: str, cycles: int = 1) -> date:
    cycle = normalize_billing_cycle(billing_cycle)
    if cycles < 1:
        raise ValueError("续费期数必须为正整数")
    if cycle == "weekly":
        return d + timedelta(days=7 * cycles)
    return add_months(d, stored_cycle_months(cycle) * cycles)


def subtract_billing_cycles(d: date, billing_cycle: str, cycles: int = 1) -> date:
    cycle = normalize_billing_cycle(billing_cycle)
    if cycles < 1:
        raise ValueError("期数必须为正整数")
    if cycle == "weekly":
        return d - timedelta(days=7 * cycles)
    return add_months(d, -stored_cycle_months(cycle) * cycles)


def monthly_amount_for_cycle(price, billing_cycle: str):
    cycle = normalize_billing_cycle(billing_cycle)
    if cycle == "weekly":
        return money(D(price) * Decimal("52") / Decimal("12"))
    return money(D(price) / Decimal(stored_cycle_months(cycle)))


def asset_monthly_amount(asset):
    return monthly_amount_for_cycle(asset.price, asset_billing_cycle(asset))


def sync_asset_cycle_fields(asset) -> None:
    cycle = asset_billing_cycle(asset)
    asset.billing_cycle = cycle
    asset.cycle_months = stored_cycle_months(cycle)
    if getattr(asset, "billing_start", None) is None and getattr(asset, "next_renewal", None) is not None:
        asset.billing_start = subtract_billing_cycles(asset.next_renewal, cycle, 1)


def prepare_asset_payload(data: dict, *, today: date | None = None) -> dict:
    today = today or date.today()
    cycle = normalize_billing_cycle(data.get("billing_cycle"), data.get("cycle_months"))
    data["billing_cycle"] = cycle
    data["cycle_months"] = stored_cycle_months(cycle)
    start = data.get("billing_start")
    due = data.get("next_renewal")
    if start is None and due is not None:
        data["billing_start"] = subtract_billing_cycles(due, cycle, 1)
    elif start is not None and due is None:
        data["next_renewal"] = add_billing_cycles(start, cycle, 1)
    elif start is None and due is None:
        data["billing_start"] = today
        data["next_renewal"] = add_billing_cycles(today, cycle, 1)
    return data


def apply_new_order_due(asset, paid: date) -> None:
    if getattr(asset, "billing_start", None) is None:
        asset.billing_start = paid
        asset.next_renewal = add_billing_cycles(paid, asset_billing_cycle(asset), 1)


def extend_asset_due(asset, cycles: int = 1) -> date:
    asset.next_renewal = add_billing_cycles(asset.next_renewal, asset_billing_cycle(asset), cycles)
    return asset.next_renewal
