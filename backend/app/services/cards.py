"""信用卡模块的展示层与基础计算：展示名、余额充足判断、CRUD 校验。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlmodel import Session, select

from backend.app.models import CardAccount, CardCharge, CardSubscription, CreditCard
from backend.app.services.billing import (
    cycle_label,
    normalize_billing_cycle,
    stored_cycle_months,
    subtract_billing_cycles,
)
from backend.app.services.card_vault import clear_number, mask_number, set_number, validate_number
from backend.app.services.finance import convert_via_base, money, to_base
from backend.app.services.settings_svc import rates_decimal, read_settings

CARD_BRANDS = ("visa", "mastercard", "unionpay", "amex", "jcb", "discover", "other")
CARD_STATUSES = ("active", "archived")
BALANCE_MODES = ("account", "card")
SUBSCRIPTION_STATUSES = ("active", "paused", "cancelled")
CHARGE_STATUSES = ("pending", "paid", "unpaid", "skipped")

BRAND_LABELS = {
    "visa": "Visa",
    "mastercard": "Mastercard",
    "unionpay": "银联",
    "amex": "American Express",
    "jcb": "JCB",
    "discover": "Discover",
    "other": "其他",
}
SUBSCRIPTION_STATUS_LABELS = {"active": "在用", "paused": "已暂停", "cancelled": "已取消"}
CHARGE_STATUS_LABELS = {
    "pending": "待扣费",
    "awaiting": "待确认",
    "paid": "已扣费",
    "unpaid": "未扣费",
    "skipped": "已跳过",
}


def card_display(card: CreditCard | None) -> str:
    """全局统一的卡展示名：卡名 · 别名 ·末四位。"""
    if card is None:
        return ""
    parts = [(card.name or "").strip()]
    alias = (card.alias or "").strip()
    if alias:
        parts.append(alias)
    text = " · ".join(part for part in parts if part)
    tail = (card.last4 or "").strip()
    return f"{text} ·{tail}" if tail else text


def effective_remind_days(
    subscription: CardSubscription | None, card: CreditCard | None, settings
) -> int:
    for value in (
        getattr(subscription, "remind_days", None),
        getattr(card, "remind_days", None),
        getattr(settings, "card_remind_days", None),
    ):
        if value is not None:
            return max(int(value), 0)
    return 7


def card_window_days(session: Session, card: CreditCard, settings) -> int:
    subs = session.exec(
        select(CardSubscription).where(
            CardSubscription.card_id == card.id,
            CardSubscription.status == "active",
        )
    ).all()
    days = [effective_remind_days(sub, card, settings) for sub in subs]
    if not days:
        return effective_remind_days(None, card, settings)
    return max(days)


def normalize_balance_mode(value: str | None) -> str:
    mode = (value or "card").strip().lower()
    if mode not in BALANCE_MODES:
        raise HTTPException(400, "余额模式只能是跟随账户或各卡独立")
    return mode


def balance_mode_of(account: CardAccount | None) -> str:
    if account is None:
        return "card"
    mode = (account.balance_mode or "card").strip().lower()
    return mode if mode in BALANCE_MODES else "card"


def _judge_balance(balance, due, updated_at) -> tuple[str, Decimal]:
    """从未维护过余额时不判断缺口。"""
    if updated_at is None:
        return "unknown", Decimal("0")
    balance = money(balance)
    due = money(due)
    if balance >= due:
        return "sufficient", Decimal("0")
    return "short", money(due - balance)


def _charge_due(
    session: Session,
    card: CreditCard,
    *,
    today: date,
    settings,
) -> dict:
    """这张卡在自己提醒窗口内的待扣，金额折成卡币种。不含余额判断。"""
    rates = rates_decimal(settings)
    days = card_window_days(session, card, settings)
    window_end = today + timedelta(days=days)
    charges = session.exec(
        select(CardCharge).where(
            CardCharge.card_id == card.id,
            CardCharge.status == "pending",
            CardCharge.planned_date >= today,
            CardCharge.planned_date <= window_end,
        )
    ).all()
    charges.sort(key=lambda item: (item.planned_date, item.id or 0))

    items: list[dict] = []
    due = Decimal("0")
    for charge in charges:
        sub = (
            session.get(CardSubscription, charge.subscription_id)
            if charge.subscription_id
            else None
        )
        in_card_ccy = convert_via_base(
            charge.amount, charge.currency, card.currency, rates, settings.base_currency
        )
        due += in_card_ccy
        items.append(
            {
                "charge_id": charge.id,
                "planned_date": charge.planned_date,
                "name": (sub.name if sub else None) or (charge.notes or "手工补录"),
                "amount": money(charge.amount),
                "currency": charge.currency,
                "amount_card_ccy": in_card_ccy,
            }
        )
    return {
        "days": days,
        "window_end": window_end,
        "items": items,
        "due": money(due),
        "count": len(items),
    }


def account_balance_view(
    session: Session,
    account: CardAccount,
    *,
    today: date | None = None,
    settings=None,
) -> dict:
    """账户共用余额：名下在用卡的待扣加总后，和账户余额比。"""
    today = today or date.today()
    settings = settings or read_settings(session)
    rates = rates_decimal(settings)
    currency = (account.currency or "USD").upper()
    cards = session.exec(
        select(CreditCard).where(
            CreditCard.card_account_id == account.id,
            CreditCard.status == "active",
        )
    ).all()
    due = Decimal("0")
    count = 0
    days = 0
    for card in cards:
        part = _charge_due(session, card, today=today, settings=settings)
        due += convert_via_base(part["due"], card.currency, currency, rates, settings.base_currency)
        count += part["count"]
        days = max(days, part["days"])
    due = money(due)
    state, gap = _judge_balance(account.balance, due, account.balance_updated_at)
    return {
        "currency": currency,
        "balance": money(account.balance),
        "balance_updated_at": account.balance_updated_at,
        "due": due,
        "count": count,
        "days": days,
        "balance_state": state,
        "gap": gap,
    }


def card_due_window(
    session: Session,
    card: CreditCard,
    *,
    today: date | None = None,
    settings=None,
) -> dict:
    """窗口内待扣合计与余额是否充足。余额从未维护时返回 unknown。

    跟随账户时，这张卡自己的待扣仍按卡展示，够不够用账户那一笔余额判断。
    """
    today = today or date.today()
    settings = settings or read_settings(session)
    own = _charge_due(session, card, today=today, settings=settings)
    account = session.get(CardAccount, card.card_account_id)
    mode = balance_mode_of(account)
    if mode == "account" and account is not None:
        shared = account_balance_view(session, account, today=today, settings=settings)
        return {
            **own,
            "balance_mode": "account",
            "balance_currency": shared["currency"],
            "balance": shared["balance"],
            "balance_updated_at": shared["balance_updated_at"],
            "balance_state": shared["balance_state"],
            "gap": shared["gap"],
            "account_due": shared["due"],
            "account_due_days": shared["days"],
        }

    state, gap = _judge_balance(card.balance, own["due"], card.balance_updated_at)
    return {
        **own,
        "balance_mode": "card",
        "balance_currency": (card.currency or "USD").upper(),
        "balance": money(card.balance),
        "balance_updated_at": card.balance_updated_at,
        "balance_state": state,
        "gap": gap,
        "account_due": own["due"],
        "account_due_days": own["days"],
    }


def pending_confirm_charges(
    session: Session, *, card_id: int | None = None, today: date | None = None
) -> list[CardCharge]:
    """已到扣费日但结果未确认的扣费。"""
    today = today or date.today()
    stmt = select(CardCharge).where(
        CardCharge.status == "pending", CardCharge.planned_date <= today
    )
    if card_id is not None:
        stmt = stmt.where(CardCharge.card_id == card_id)
    rows = session.exec(stmt).all()
    rows.sort(key=lambda item: (item.planned_date, item.id or 0))
    return rows


def card_account_out(session: Session, item: CardAccount, *, today: date | None = None, settings=None) -> dict:
    count = len(
        session.exec(select(CreditCard).where(CreditCard.card_account_id == item.id)).all()
    )
    mode = balance_mode_of(item)
    shared = (
        account_balance_view(session, item, today=today, settings=settings)
        if mode == "account"
        else None
    )
    return {
        "id": item.id,
        "name": item.name,
        "issuer": item.issuer,
        "holder": item.holder,
        "balance_mode": mode,
        "currency": (item.currency or "USD").upper(),
        "balance": money(item.balance),
        "balance_updated_at": item.balance_updated_at,
        "due_total": shared["due"] if shared else money(0),
        "due_count": shared["count"] if shared else 0,
        "due_days": shared["days"] if shared else 0,
        "balance_state": shared["balance_state"] if shared else "card",
        "gap": shared["gap"] if shared else money(0),
        "notes": item.notes,
        "card_count": count,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _card_out_window_stub(session: Session, card: CreditCard, account: CardAccount | None, settings) -> dict:
    mode = balance_mode_of(account)
    if mode == "account" and account is not None:
        balance = money(account.balance)
        currency = (account.currency or "USD").upper()
        updated = account.balance_updated_at
    else:
        balance = money(card.balance)
        currency = (card.currency or "USD").upper()
        updated = card.balance_updated_at
    return {
        "days": card_window_days(session, card, settings),
        "due": money(0),
        "count": 0,
        "balance_mode": mode,
        "balance_currency": currency,
        "balance": balance,
        "balance_updated_at": updated,
        "balance_state": "unknown",
        "gap": money(0),
        "account_due": money(0),
        "account_due_days": 0,
        "items": [],
    }


def card_out(
    session: Session,
    card: CreditCard,
    *,
    today: date | None = None,
    settings=None,
    with_window: bool = True,
) -> dict:
    today = today or date.today()
    settings = settings or read_settings(session)
    account = session.get(CardAccount, card.card_account_id)
    subs = session.exec(
        select(CardSubscription).where(
            CardSubscription.card_id == card.id,
            CardSubscription.status == "active",
        )
    ).all()
    window = (
        card_due_window(session, card, today=today, settings=settings)
        if with_window
        else _card_out_window_stub(session, card, account, settings)
    )
    next_item = window["items"][0] if window["items"] else None
    if next_item is None and subs:
        upcoming = sorted(subs, key=lambda s: s.next_charge)[0]
        next_item = {"planned_date": upcoming.next_charge, "name": upcoming.name}
    return {
        "id": card.id,
        "card_account_id": card.card_account_id,
        "card_account_name": account.name if account else None,
        "card_account_issuer": account.issuer if account else None,
        "name": card.name,
        "alias": card.alias,
        "display_name": card_display(card),
        "brand": card.brand,
        "last4": card.last4,
        "pan_stored": bool(card.pan_stored),
        "masked_number": mask_number(card.last4),
        "currency": card.currency,
        "balance_mode": window["balance_mode"],
        "balance_currency": window["balance_currency"],
        "balance": window["balance"],
        "balance_updated_at": window["balance_updated_at"],
        "account_due_total": window["account_due"],
        "account_due_days": window["account_due_days"],
        "remind_days": card.remind_days,
        "effective_remind_days": effective_remind_days(None, card, settings),
        "status": card.status,
        "notes": card.notes,
        "subscription_count": len(subs),
        "due_days": window["days"],
        "due_total": window["due"],
        "due_count": window["count"],
        "balance_state": window["balance_state"],
        "gap": window["gap"],
        "next_charge_date": next_item["planned_date"] if next_item else None,
        "next_charge_name": next_item["name"] if next_item else None,
        "pending_confirm_count": len(
            pending_confirm_charges(session, card_id=card.id, today=today)
        ),
        "created_at": card.created_at,
        "updated_at": card.updated_at,
    }


def subscription_out(
    session: Session,
    sub: CardSubscription,
    *,
    today: date | None = None,
    settings=None,
) -> dict:
    today = today or date.today()
    settings = settings or read_settings(session)
    rates = rates_decimal(settings)
    card = session.get(CreditCard, sub.card_id)
    account = session.get(CardAccount, card.card_account_id) if card else None
    return {
        "id": sub.id,
        "card_id": sub.card_id,
        "card_display_name": card_display(card),
        "card_account_name": account.name if account else None,
        "name": sub.name,
        "merchant": sub.merchant,
        "amount": money(sub.amount),
        "currency": sub.currency,
        "amount_base": to_base(sub.amount, sub.currency, rates, settings.base_currency),
        "billing_cycle": sub.billing_cycle,
        "billing_cycle_label": cycle_label(sub.billing_cycle),
        "cycle_months": sub.cycle_months,
        "billing_start": sub.billing_start,
        "next_charge": sub.next_charge,
        "days_left": (sub.next_charge - today).days,
        "remind_days": sub.remind_days,
        "effective_remind_days": effective_remind_days(sub, card, settings),
        "status": sub.status,
        "cancelled_at": sub.cancelled_at,
        "notes": sub.notes,
        "created_at": sub.created_at,
        "updated_at": sub.updated_at,
    }


def charge_out(
    session: Session,
    charge: CardCharge,
    *,
    today: date | None = None,
    settings=None,
) -> dict:
    today = today or date.today()
    settings = settings or read_settings(session)
    card = session.get(CreditCard, charge.card_id)
    account = session.get(CardAccount, card.card_account_id) if card else None
    sub = (
        session.get(CardSubscription, charge.subscription_id) if charge.subscription_id else None
    )
    awaiting = charge.status == "pending" and charge.planned_date <= today
    label_key = "awaiting" if awaiting else charge.status
    overdue = (today - charge.planned_date).days if awaiting else 0
    return {
        "id": charge.id,
        "subscription_id": charge.subscription_id,
        "subscription_name": sub.name if sub else None,
        "merchant": sub.merchant if sub else None,
        "card_id": charge.card_id,
        "card_display_name": card_display(card),
        "card_account_name": account.name if account else None,
        "planned_date": charge.planned_date,
        "amount": money(charge.amount),
        "currency": charge.currency,
        "fx_rate": charge.fx_rate,
        "amount_base": money(Decimal(str(charge.amount)) * Decimal(str(charge.fx_rate))),
        "status": charge.status,
        "status_label": CHARGE_STATUS_LABELS.get(label_key, charge.status),
        "awaiting": awaiting,
        "overdue_days": max(overdue, 0),
        "charged_date": charge.charged_date,
        "notes": charge.notes,
        "created_at": charge.created_at,
    }


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def create_card_account(session: Session, payload) -> CardAccount:
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(400, "请填写账户名称")
    exists = session.exec(select(CardAccount).where(CardAccount.name == name)).first()
    if exists:
        raise HTTPException(400, "该持卡账户已存在")
    mode = normalize_balance_mode(getattr(payload, "balance_mode", None))
    item = CardAccount(
        name=name,
        issuer=_clean(payload.issuer),
        holder=_clean(payload.holder),
        balance_mode=mode,
        currency=(getattr(payload, "currency", None) or "USD").strip().upper() or "USD",
        notes=payload.notes,
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def update_card_account(session: Session, item: CardAccount, payload) -> CardAccount:
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        name = (data.pop("name") or "").strip()
        if not name:
            raise HTTPException(400, "请填写账户名称")
        clash = session.exec(
            select(CardAccount).where(CardAccount.name == name, CardAccount.id != item.id)
        ).first()
        if clash:
            raise HTTPException(400, "该持卡账户已存在")
        item.name = name
    if "balance_mode" in data:
        item.balance_mode = normalize_balance_mode(data.pop("balance_mode"))
    if "currency" in data:
        item.currency = (data.pop("currency") or "USD").strip().upper() or "USD"
    for key, value in data.items():
        setattr(item, key, _clean(value) if key != "notes" else value)
    item.updated_at = datetime.now()
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def delete_card_account(session: Session, item: CardAccount) -> None:
    cards = session.exec(select(CreditCard).where(CreditCard.card_account_id == item.id)).all()
    if cards:
        raise HTTPException(400, f"该账户下还有 {len(cards)} 张信用卡，请先删除或转移")
    session.delete(item)
    session.commit()


def _check_card_name(session: Session, account_id: int, name: str, card_id: int | None) -> None:
    stmt = select(CreditCard).where(
        CreditCard.card_account_id == account_id, CreditCard.name == name
    )
    if card_id is not None:
        stmt = stmt.where(CreditCard.id != card_id)
    if session.exec(stmt).first():
        raise HTTPException(400, "同一账户下已有同名信用卡")


def create_card(session: Session, payload) -> CreditCard:
    account = session.get(CardAccount, payload.card_account_id)
    if not account:
        raise HTTPException(400, "持卡账户不存在")
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(400, "请填写卡名称")
    _check_card_name(session, account.id, name, None)
    brand = (payload.brand or "other").strip().lower()
    if brand not in CARD_BRANDS:
        raise HTTPException(400, "卡组织不在可选范围")
    status = (payload.status or "active").strip()
    if status not in CARD_STATUSES:
        raise HTTPException(400, "卡状态只能是 active 或 archived")
    number = _clean(payload.number)
    last4 = None
    if number:
        try:
            last4 = validate_number(number)[-4:]
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    follows_account = balance_mode_of(account) == "account"
    balance = Decimal("0") if follows_account else money(payload.balance or 0)
    card = CreditCard(
        card_account_id=account.id,
        name=name,
        alias=_clean(payload.alias),
        brand=brand,
        last4=last4,
        pan_stored=False,
        currency=(payload.currency or "USD").upper(),
        balance=balance,
        balance_updated_at=None if follows_account else (datetime.now() if balance else None),
        remind_days=payload.remind_days,
        status=status,
        notes=payload.notes,
    )
    session.add(card)
    session.commit()
    session.refresh(card)
    if number:
        try:
            set_number(card.id, number)
        except ValueError as exc:
            session.delete(card)
            session.commit()
            raise HTTPException(400, str(exc)) from exc
        card.pan_stored = True
        session.add(card)
        session.commit()
        session.refresh(card)
    return card


def update_card(session: Session, card: CreditCard, payload) -> CreditCard:
    data = payload.model_dump(exclude_unset=True)
    account_id = data.pop("card_account_id", None)
    if account_id is not None and account_id != card.card_account_id:
        if not session.get(CardAccount, account_id):
            raise HTTPException(400, "持卡账户不存在")
        card.card_account_id = account_id
    if "name" in data:
        name = (data.pop("name") or "").strip()
        if not name:
            raise HTTPException(400, "请填写卡名称")
        _check_card_name(session, card.card_account_id, name, card.id)
        card.name = name
    if "brand" in data:
        brand = (data.pop("brand") or "other").strip().lower()
        if brand not in CARD_BRANDS:
            raise HTTPException(400, "卡组织不在可选范围")
        card.brand = brand
    if "status" in data:
        status = (data.pop("status") or "active").strip()
        if status not in CARD_STATUSES:
            raise HTTPException(400, "卡状态只能是 active 或 archived")
        card.status = status
    if "currency" in data:
        card.currency = (data.pop("currency") or "USD").upper()
    if "alias" in data:
        card.alias = _clean(data.pop("alias"))
    if "notes" in data:
        card.notes = data.pop("notes")
    if "remind_days" in data:
        card.remind_days = data.pop("remind_days")
    card.updated_at = datetime.now()
    session.add(card)
    session.commit()
    session.refresh(card)
    return card


def set_account_balance(session: Session, account: CardAccount, balance) -> CardAccount:
    """覆盖式更新账户余额，不记流水。名下「跟随账户」的卡都用这笔判断。"""
    if balance_mode_of(account) != "account":
        raise HTTPException(400, "这个账户是各卡独立余额，请到对应信用卡上更新")
    account.balance = money(balance)
    account.balance_updated_at = datetime.now()
    account.updated_at = account.balance_updated_at
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


def set_card_balance(session: Session, card: CreditCard, balance) -> CreditCard:
    """覆盖式更新卡余额，不记流水。跟随账户的卡不能在这里改。"""
    account = session.get(CardAccount, card.card_account_id)
    if balance_mode_of(account) == "account":
        raise HTTPException(400, "这张卡跟随账户余额，请在持卡账户上更新")
    card.balance = money(balance)
    card.balance_updated_at = datetime.now()
    card.updated_at = card.balance_updated_at
    session.add(card)
    session.commit()
    session.refresh(card)
    return card


def delete_card(session: Session, card: CreditCard) -> dict:
    subs = session.exec(
        select(CardSubscription).where(CardSubscription.card_id == card.id)
    ).all()
    charges = session.exec(select(CardCharge).where(CardCharge.card_id == card.id)).all()
    for charge in charges:
        session.delete(charge)
    for sub in subs:
        session.delete(sub)
    card_id = card.id
    session.delete(card)
    session.commit()
    clear_number(card_id)
    return {"subscriptions": len(subs), "charges": len(charges)}


def prepare_subscription_payload(data: dict, *, today: date | None = None) -> dict:
    """补齐周期字段与首次/下次扣费日，复用资产那套周期推进。"""
    from backend.app.services.billing import add_billing_cycles

    today = today or date.today()
    cycle = normalize_billing_cycle(data.get("billing_cycle"), data.get("cycle_months"))
    data["billing_cycle"] = cycle
    data["cycle_months"] = stored_cycle_months(cycle)
    start = data.get("billing_start")
    due = data.get("next_charge")
    if start is None and due is not None:
        data["billing_start"] = subtract_billing_cycles(due, cycle, 1)
    elif start is not None and due is None:
        data["next_charge"] = add_billing_cycles(start, cycle, 1)
    elif start is None and due is None:
        data["billing_start"] = today
        data["next_charge"] = add_billing_cycles(today, cycle, 1)
    return data
