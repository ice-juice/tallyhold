"""持卡账户与信用卡。静态路径必须声明在 /cards/{card_id} 之前，否则会被当成 int 解析。"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from backend.app.db import get_session
from backend.app.models import CardAccount, CreditCard
from backend.app.schemas import (
    CardAccountIn,
    CardAccountUpdate,
    CardBalanceIn,
    CardIn,
    CardNumberIn,
    CardUpdate,
)
from backend.app.services.card_alerts import scan_card_notifications
from backend.app.services.card_schedule import ensure_charges
from backend.app.services.card_stats import card_stats
from backend.app.services.card_vault import clear_number, get_number, set_number
from backend.app.services.cards import (
    card_account_out,
    card_display,
    card_due_window,
    card_out,
    create_card,
    create_card_account,
    delete_card,
    delete_card_account,
    set_account_balance,
    set_card_balance,
    update_card,
    update_card_account,
)
from backend.app.services.settings_svc import read_settings

router = APIRouter(prefix="/api", tags=["cards"])


def _get_account(session: Session, item_id: int) -> CardAccount:
    item = session.get(CardAccount, item_id)
    if not item:
        raise HTTPException(404, "持卡账户不存在")
    return item


def _get_card(session: Session, card_id: int) -> CreditCard:
    card = session.get(CreditCard, card_id)
    if not card:
        raise HTTPException(404, "信用卡不存在")
    return card


@router.get("/card-accounts")
def list_card_accounts(session: Session = Depends(get_session)):
    items = session.exec(select(CardAccount).order_by(CardAccount.name)).all()
    return [card_account_out(session, item) for item in items]


@router.post("/card-accounts")
def create_account(payload: CardAccountIn, session: Session = Depends(get_session)):
    return card_account_out(session, create_card_account(session, payload))


@router.get("/card-accounts/{item_id}")
def get_card_account(item_id: int, session: Session = Depends(get_session)):
    return card_account_out(session, _get_account(session, item_id))


@router.put("/card-accounts/{item_id}")
def put_card_account(
    item_id: int, payload: CardAccountUpdate, session: Session = Depends(get_session)
):
    item = _get_account(session, item_id)
    return card_account_out(session, update_card_account(session, item, payload))


@router.put("/card-accounts/{item_id}/balance")
def put_account_balance(
    item_id: int, payload: CardBalanceIn, session: Session = Depends(get_session)
):
    item = _get_account(session, item_id)
    return card_account_out(session, set_account_balance(session, item, payload.balance))


@router.delete("/card-accounts/{item_id}")
def remove_card_account(item_id: int, session: Session = Depends(get_session)):
    delete_card_account(session, _get_account(session, item_id))
    return {"ok": True}


@router.get("/cards/stats")
def get_card_stats(
    granularity: str = Query("month"),
    start: date | None = None,
    end: date | None = None,
    card_id: int | None = None,
    basis: str = Query("both"),
    session: Session = Depends(get_session),
):
    return card_stats(
        session,
        granularity=granularity,
        start=start,
        end=end,
        card_id=card_id,
        basis=basis,
    )


@router.get("/cards/upcoming")
def cards_upcoming(session: Session = Depends(get_session)):
    """每张在用卡的窗口内待扣与余额充足判断，供仪表盘用。"""
    today = date.today()
    settings = read_settings(session)
    cards = session.exec(select(CreditCard).where(CreditCard.status == "active")).all()
    rows = []
    total_due = 0
    short_keys: set[tuple] = set()
    for card in sorted(cards, key=lambda c: (c.card_account_id, (c.name or "").lower())):
        window = card_due_window(session, card, today=today, settings=settings)
        if window["balance_state"] == "short":
            if window["balance_mode"] == "account":
                short_keys.add(("account", card.card_account_id))
            else:
                short_keys.add(("card", card.id))
        total_due += float(window["due"])
        account = session.get(CardAccount, card.card_account_id)
        rows.append(
            {
                "card_id": card.id,
                "card_account_id": card.card_account_id,
                "card_account_name": account.name if account else None,
                "display_name": card_display(card),
                "currency": card.currency,
                "balance_mode": window["balance_mode"],
                "balance_currency": window["balance_currency"],
                "days": window["days"],
                "due_total": window["due"],
                "due_count": window["count"],
                "account_due_total": window["account_due"],
                "account_due_days": window["account_due_days"],
                "balance": window["balance"],
                "balance_state": window["balance_state"],
                "gap": window["gap"],
                "items": [
                    {
                        "charge_id": item["charge_id"],
                        "planned_date": item["planned_date"],
                        "name": item["name"],
                        "amount": item["amount"],
                        "currency": item["currency"],
                    }
                    for item in window["items"]
                ],
            }
        )
    return {"cards": rows, "short_count": len(short_keys), "card_count": len(rows)}


@router.post("/cards/scan")
def scan_cards(session: Session = Depends(get_session)):
    created = ensure_charges(session)
    result = scan_card_notifications(session)
    return {"created": created, **result}


@router.get("/cards")
def list_cards(
    card_account_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
):
    stmt = select(CreditCard)
    if card_account_id is not None:
        stmt = stmt.where(CreditCard.card_account_id == card_account_id)
    if status:
        stmt = stmt.where(CreditCard.status == status)
    cards = session.exec(stmt).all()
    keyword = (q or "").strip().lower()
    if keyword:
        cards = [
            card
            for card in cards
            if keyword in (card.name or "").lower()
            or keyword in (card.alias or "").lower()
            or keyword in (card.last4 or "").lower()
            or keyword in (card.notes or "").lower()
        ]
    cards.sort(key=lambda c: (c.card_account_id, (c.name or "").lower()))
    today = date.today()
    settings = read_settings(session)
    return [card_out(session, card, today=today, settings=settings) for card in cards]


@router.post("/cards")
def post_card(payload: CardIn, session: Session = Depends(get_session)):
    return card_out(session, create_card(session, payload))


@router.get("/cards/{card_id}")
def get_card(card_id: int, session: Session = Depends(get_session)):
    return card_out(session, _get_card(session, card_id))


@router.put("/cards/{card_id}")
def put_card(card_id: int, payload: CardUpdate, session: Session = Depends(get_session)):
    card = _get_card(session, card_id)
    return card_out(session, update_card(session, card, payload))


@router.delete("/cards/{card_id}")
def remove_card(
    card_id: int, confirm: bool = False, session: Session = Depends(get_session)
):
    card = _get_card(session, card_id)
    if not confirm:
        raise HTTPException(400, "删除信用卡会连带删除其订阅与扣费记录，请确认后重试")
    return {"ok": True, **delete_card(session, card)}


@router.put("/cards/{card_id}/balance")
def put_card_balance(
    card_id: int, payload: CardBalanceIn, session: Session = Depends(get_session)
):
    card = _get_card(session, card_id)
    return card_out(session, set_card_balance(session, card, payload.balance))


@router.get("/cards/{card_id}/number")
def read_card_number(card_id: int, session: Session = Depends(get_session)):
    card = _get_card(session, card_id)
    number = get_number(card.id)
    if not number:
        raise HTTPException(404, "该卡尚未保存完整卡号")
    return {"card_id": card.id, "number": number}


@router.post("/cards/{card_id}/number")
def write_card_number(
    card_id: int, payload: CardNumberIn, session: Session = Depends(get_session)
):
    card = _get_card(session, card_id)
    try:
        last4 = set_number(card.id, payload.number)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    card.last4 = last4
    card.pan_stored = True
    session.add(card)
    session.commit()
    session.refresh(card)
    return card_out(session, card)


@router.delete("/cards/{card_id}/number")
def remove_card_number(card_id: int, session: Session = Depends(get_session)):
    card = _get_card(session, card_id)
    clear_number(card.id)
    card.pan_stored = False
    session.add(card)
    session.commit()
    session.refresh(card)
    return card_out(session, card)
