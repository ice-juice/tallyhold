from datetime import date
from decimal import Decimal

from sqlmodel import Session, select

from backend.app.models import Account, Asset, Provider
from backend.app.services.billing import sync_asset_cycle_fields
from backend.app.services.pay_account import seed_pay_accounts
from backend.app.services.settings_svc import ensure_defaults


def seed_if_empty(session: Session) -> bool:
    ensure_defaults(session)
    seed_pay_accounts(session)
    existing = session.exec(select(Provider)).first()
    if existing is not None:
        return False

    dedicated = Provider(name="独立服务器商", website="", notes="种子数据：独立服务器")
    bytevirt = Provider(name="ByteVirt", website="https://bytevirt.com", notes="种子数据：VPS")
    session.add(dedicated)
    session.add(bytevirt)
    session.flush()

    ded_acc = Account(
        provider_id=dedicated.id,
        name="默认账户",
        login_id="",
        currency="USD",
        balance=Decimal("0"),
        low_balance_threshold=Decimal("0"),
        notes="独立服务器商默认账户",
    )
    bv_acc = Account(
        provider_id=bytevirt.id,
        name="账户1",
        login_id="",
        currency="USD",
        balance=Decimal("80"),
        low_balance_threshold=Decimal("100"),
        notes="ByteVirt 账户1",
    )
    session.add(ded_acc)
    session.add(bv_acc)
    session.flush()

    dedicated_assets = [
        Asset(
            account_id=ded_acc.id,
            type="dedicated",
            service_id="305182",
            nickname="upload A04",
            product_name="Instant Dedicated",
            plan_name="",
            region="",
            ip="173.208.146.42/29",
            spec="Xeon E3-1240v2 480GB SSD + 4TB",
            price=Decimal("40"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 1),
            renew_policy="manual",
            pay_method="external",
            status="active",
        ),
        Asset(
            account_id=ded_acc.id,
            type="dedicated",
            service_id="304819",
            nickname="upload A03",
            product_name="",
            spec="I7-3700 120gb SSD + 2TB",
            ip="173.208.246.186/29",
            price=Decimal("42"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 27),
            renew_policy="manual",
            pay_method="external",
            status="active",
        ),
        Asset(
            account_id=ded_acc.id,
            type="dedicated",
            service_id="304537",
            nickname="upload A02",
            spec="I7-2600 120GB + 1TB",
            ip="69.30.212.58/29",
            price=Decimal("35"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 24),
            renew_policy="manual",
            pay_method="external",
            status="active",
        ),
        Asset(
            account_id=ded_acc.id,
            type="dedicated",
            service_id="304243",
            nickname="Download D01",
            product_name="Dedicated",
            spec="i9-9900K Custom",
            ip="173.208.157.234/29\nIPv6",
            price=Decimal("174"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 20),
            renew_policy="manual",
            pay_method="external",
            status="active",
        ),
        Asset(
            account_id=ded_acc.id,
            type="dedicated",
            service_id="302521",
            nickname="upload A01",
            spec="I7-3700 120gb SSD + 2TB",
            ip="69.197.149.138/29",
            price=Decimal("40") - Decimal("3"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 4),
            renew_policy="manual",
            pay_method="external",
            status="active",
        ),
    ]
    # 302521 is $37 - I wrote 40-3 which is 37. Good.

    vps_assets = [
        Asset(
            account_id=bv_acc.id,
            type="vps",
            nickname="HK-ISP VPS",
            product_name="HK-ISP VPS",
            plan_name="VPS-1024-KVM-ISP-HK",
            region="HK",
            ip="222.167.138.239",
            hostname="l4w5uajwmz.bytevirt.com",
            notes="SSH 18979",
            price=Decimal("10"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 21),
            renew_policy="manual",
            pay_method="balance",
            status="active",
        ),
        Asset(
            account_id=bv_acc.id,
            type="vps",
            nickname="LA-China Optimized CN2 GIA",
            product_name="LA-China Optimized CN2 GIA",
            plan_name="VPS-1024-KVM-CN2-GIA-LA",
            region="LA",
            ip="131.143.251.229",
            hostname="heo6zooyra7.bytevirt.com",
            price=Decimal("30"),
            currency="USD",
            cycle_months=3,
            next_renewal=date(2026, 10, 31),
            renew_policy="manual",
            pay_method="balance",
            status="active",
        ),
        Asset(
            account_id=bv_acc.id,
            type="vps",
            nickname="SG-China Optimized",
            product_name="SG-China Optimized",
            plan_name="VPS-1024-KVM-Premium-SG",
            region="SG",
            ip="185.115.207.13",
            hostname="54ozr4d70tu.bytevirt.com",
            price=Decimal("10"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 27),
            renew_policy="manual",
            pay_method="balance",
            status="active",
        ),
        Asset(
            account_id=bv_acc.id,
            type="vps",
            nickname="SG-China Optimized",
            product_name="SG-China Optimized",
            plan_name="VPS-1024-KVM-Premium-SG",
            region="SG",
            ip="185.115.207.144",
            hostname="0svnqlo6t13.bytevirt.com",
            price=Decimal("10"),
            currency="USD",
            cycle_months=1,
            next_renewal=date(2026, 10, 7),
            renew_policy="manual",
            pay_method="balance",
            status="active",
        ),
    ]
    for item in dedicated_assets + vps_assets:
        sync_asset_cycle_fields(item)
        session.add(item)
    session.commit()
    return True
