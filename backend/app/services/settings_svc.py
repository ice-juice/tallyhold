from __future__ import annotations

import json
from decimal import Decimal

from sqlmodel import Session, select

from backend.app.config import (
    DEFAULT_BASE_CURRENCY,
    DEFAULT_CARD_REMIND_DAYS,
    DEFAULT_FORECAST_HORIZON_DAYS,
    DEFAULT_RATES,
    DEFAULT_REMIND_DAYS,
)
from backend.app.models import Settings
from backend.app.schemas import SettingsIn, SettingsOut
from backend.app.services.channels.telegram import normalize_telegram_chat_ids

DEFAULTS = {
    "base_currency": DEFAULT_BASE_CURRENCY,
    "rates": json.dumps(DEFAULT_RATES, ensure_ascii=False),
    "remind_days": str(DEFAULT_REMIND_DAYS),
    "forecast_horizon_days": str(DEFAULT_FORECAST_HORIZON_DAYS),
    "notify_telegram_enabled": "false",
    "notify_telegram_chat_id": "",
    "notify_email_enabled": "false",
    "notify_email_to": "",
    "notify_bark_enabled": "false",
    "card_remind_days": str(DEFAULT_CARD_REMIND_DAYS),
    "notify_card_enabled": "true",
    "card_telegram_reuse": "true",
    "card_email_reuse": "true",
    "card_bark_reuse": "true",
    "card_telegram_chat_id": "",
}


def ensure_defaults(session: Session) -> None:
    missing = [
        Settings(key=key, value=value)
        for key, value in DEFAULTS.items()
        if session.get(Settings, key) is None
    ]
    if not missing:
        return
    session.add_all(missing)
    session.commit()


def _get(session: Session, key: str, fallback: str) -> str:
    row = session.get(Settings, key)
    return row.value if row else fallback


def _set(session: Session, key: str, value: str) -> None:
    row = session.get(Settings, key)
    if row is None:
        session.add(Settings(key=key, value=value))
    else:
        row.value = value
        session.add(row)


def read_settings(session: Session) -> SettingsOut:
    ensure_defaults(session)
    rates_raw = _get(session, "rates", DEFAULTS["rates"])
    try:
        rates = json.loads(rates_raw)
    except json.JSONDecodeError:
        rates = dict(DEFAULT_RATES)
    return SettingsOut(
        base_currency=_get(session, "base_currency", DEFAULT_BASE_CURRENCY),
        rates={k.upper(): float(v) for k, v in rates.items()},
        remind_days=int(_get(session, "remind_days", str(DEFAULT_REMIND_DAYS))),
        forecast_horizon_days=int(
            _get(session, "forecast_horizon_days", str(DEFAULT_FORECAST_HORIZON_DAYS))
        ),
        notify_telegram_enabled=_get(session, "notify_telegram_enabled", "false") == "true",
        notify_telegram_chat_id=_get(session, "notify_telegram_chat_id", ""),
        notify_email_enabled=_get(session, "notify_email_enabled", "false") == "true",
        notify_email_to=_get(session, "notify_email_to", ""),
        notify_bark_enabled=_get(session, "notify_bark_enabled", "false") == "true",
        card_remind_days=int(_get(session, "card_remind_days", str(DEFAULT_CARD_REMIND_DAYS))),
        notify_card_enabled=_get(session, "notify_card_enabled", "true") == "true",
        card_telegram_reuse=_get(session, "card_telegram_reuse", "true") == "true",
        card_email_reuse=_get(session, "card_email_reuse", "true") == "true",
        card_bark_reuse=_get(session, "card_bark_reuse", "true") == "true",
        card_telegram_chat_id=_get(session, "card_telegram_chat_id", ""),
    )


def rates_decimal(settings: SettingsOut) -> dict[str, Decimal]:
    return {k.upper(): Decimal(str(v)) for k, v in settings.rates.items()}


def write_settings(session: Session, payload: SettingsIn) -> SettingsOut:
    current = read_settings(session)
    data = current.model_dump()
    patch = payload.model_dump(exclude_unset=True)
    data.update(patch)
    _set(session, "base_currency", str(data["base_currency"]).upper())
    rates = {str(k).upper(): float(v) for k, v in (data["rates"] or {}).items()}
    if data["base_currency"].upper() not in rates:
        rates[data["base_currency"].upper()] = 1.0
    _set(session, "rates", json.dumps(rates, ensure_ascii=False))
    _set(session, "remind_days", str(int(data["remind_days"])))
    _set(session, "forecast_horizon_days", str(int(data["forecast_horizon_days"])))
    _set(session, "notify_telegram_enabled", "true" if data["notify_telegram_enabled"] else "false")
    _set(
        session,
        "notify_telegram_chat_id",
        normalize_telegram_chat_ids(data.get("notify_telegram_chat_id")),
    )
    _set(session, "notify_email_enabled", "true" if data["notify_email_enabled"] else "false")
    _set(session, "notify_email_to", str(data["notify_email_to"] or ""))
    _set(session, "notify_bark_enabled", "true" if data.get("notify_bark_enabled") else "false")
    _set(session, "card_remind_days", str(max(int(data.get("card_remind_days") or 0), 0)))
    _set(session, "notify_card_enabled", "true" if data.get("notify_card_enabled") else "false")
    _set(session, "card_telegram_reuse", "true" if data.get("card_telegram_reuse", True) else "false")
    _set(session, "card_email_reuse", "true" if data.get("card_email_reuse", True) else "false")
    _set(session, "card_bark_reuse", "true" if data.get("card_bark_reuse", True) else "false")
    _set(
        session,
        "card_telegram_chat_id",
        normalize_telegram_chat_ids(data.get("card_telegram_chat_id")),
    )
    session.commit()
    return read_settings(session)


def get_fx_rate(session: Session, currency: str) -> Decimal:
    settings = read_settings(session)
    rates = rates_decimal(settings)
    ccy = (currency or settings.base_currency).upper()
    if ccy == settings.base_currency.upper():
        return Decimal(str(rates.get(ccy, Decimal("1"))))
    return Decimal(str(rates.get(ccy, Decimal("1"))))
