from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlmodel import Session, select

from backend.app.models import Account, Asset, Provider
from backend.app.services.finance import convert_via_base, money
from backend.app.services.settings_svc import rates_decimal, read_settings


def build_alerts(session: Session, today: date | None = None) -> list[dict]:
    today = today or date.today()
    settings = read_settings(session)
    rates = rates_decimal(settings)
    horizon = timedelta(days=settings.forecast_horizon_days)
    alerts: list[dict] = []

    accounts = session.exec(select(Account)).all()
    for account in accounts:
        provider = session.get(Provider, account.provider_id)
        if money(account.balance) < money(account.low_balance_threshold):
            alerts.append(
                {
                    "kind": "threshold",
                    "account_id": account.id,
                    "provider_name": provider.name if provider else "",
                    "account_name": account.name,
                    "currency": account.currency,
                    "balance": str(money(account.balance)),
                    "threshold": str(money(account.low_balance_threshold)),
                    "message": f"{provider.name if provider else ''} / {account.name} 余额低于阈值",
                }
            )

        due_assets = session.exec(
            select(Asset).where(
                Asset.account_id == account.id,
                Asset.status == "active",
                Asset.pay_method == "balance",
                Asset.renew_policy != "stop",
                Asset.next_renewal <= today + horizon,
            )
        ).all()
        needed = Decimal("0")
        for asset in due_assets:
            needed += convert_via_base(
                asset.price, asset.currency, account.currency, rates, settings.base_currency
            )
        needed = money(needed)
        if due_assets and money(account.balance) < needed:
            gap = money(needed - money(account.balance))
            alerts.append(
                {
                    "kind": "gap",
                    "account_id": account.id,
                    "provider_name": provider.name if provider else "",
                    "account_name": account.name,
                    "currency": account.currency,
                    "balance": str(money(account.balance)),
                    "needed": str(needed),
                    "gap": str(gap),
                    "days": settings.forecast_horizon_days,
                    "message": f"{provider.name if provider else ''} / {account.name} 未来 {settings.forecast_horizon_days} 天续费缺口 {account.currency} {gap}",
                }
            )

    failed = session.exec(
        select(Asset).where(Asset.status == "active", Asset.last_renewal_error != None)  # noqa: E711
    ).all()
    for asset in failed:
        if not asset.last_renewal_error:
            continue
        account = session.get(Account, asset.account_id)
        provider = session.get(Provider, account.provider_id) if account else None
        alerts.append(
            {
                "kind": "renewal_failed",
                "asset_id": asset.id,
                "account_id": asset.account_id,
                "nickname": asset.nickname,
                "message": f"{asset.nickname} 自动续费失败：{asset.last_renewal_error}",
            }
        )
    return alerts
