from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.models import Account, Asset, BalanceTxn, Bill, Payment, Provider
from backend.app.services.notify import build_plan_change_notice, build_traffic_pack_notice
from backend.app.services.renewal import NeedConfirm, purchase_new_asset, renew_asset, run_auto_renewals
from backend.app.services.settings_svc import ensure_defaults
from backend.app.services.finance import monthly_amount


def _session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def _asset(session: Session, **kwargs) -> Asset:
    provider = Provider(name="测试平台")
    session.add(provider)
    session.flush()
    account = Account(
        provider_id=provider.id,
        name="测试账户",
        currency="USD",
        balance=kwargs.pop("balance", Decimal("100")),
        low_balance_threshold=Decimal("0"),
    )
    session.add(account)
    session.flush()
    defaults = dict(
        account_id=account.id,
        type="vps",
        nickname="测试机",
        price=Decimal("30"),
        currency="USD",
        cycle_months=3,
        next_renewal=date(2026, 10, 31),
        renew_policy="manual",
        pay_method="balance",
        status="active",
    )
    defaults.update(kwargs)
    asset = Asset(**defaults)
    session.add(asset)
    session.commit()
    session.refresh(asset)
    session.refresh(account)
    return asset


def test_quarterly_monthly_via_asset():
    assert monthly_amount(Decimal("30"), 3) == Decimal("10.00")


def test_multi_cycle_updates_next_renewal_and_bill():
    session = _session()
    asset = _asset(session, cycle_months=1, price=Decimal("10"), next_renewal=date(2026, 1, 31))
    result = renew_asset(session, asset, cycles=2, pay_method="external")
    assert result["ok"] is True
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 3, 31)
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1
    assert bills[0].amount == Decimal("20.00")
    assert bills[0].category == "renewal"
    txns = session.exec(select(BalanceTxn)).all()
    assert txns == []


def test_external_renew_records_payment_once():
    session = _session()
    asset = _asset(
        session,
        cycle_months=1,
        billing_cycle="monthly",
        price=Decimal("10"),
        next_renewal=date(2026, 10, 20),
        pay_method="external",
    )
    result = renew_asset(session, asset, cycles=1, pay_method="external", record_payment=True)
    assert result["ok"] is True
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 20)
    bills = session.exec(select(Bill)).all()
    payments = session.exec(select(Payment)).all()
    assert len(bills) == 1
    assert len(payments) == 1
    assert payments[0].kind == "renewal"
    assert payments[0].asset_id == asset.id
    assert payments[0].amount == Decimal("10.00")
    assert bills[0].payment_id == payments[0].id


def test_external_renew_without_switch_has_no_payment():
    session = _session()
    asset = _asset(session, cycle_months=1, price=Decimal("10"), next_renewal=date(2026, 10, 20), pay_method="external")
    renew_asset(session, asset, cycles=1, pay_method="external", record_payment=False)
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 20)
    assert session.exec(select(Payment)).all() == []


def test_balance_renew_ignores_payment_switch():
    session = _session()
    asset = _asset(session, balance=Decimal("50"), price=Decimal("10"), cycle_months=1, pay_method="balance")
    renew_asset(session, asset, cycles=1, pay_method="balance", record_payment=True)
    assert session.exec(select(Payment)).all() == []


def test_balance_pay_writes_txn_and_bill():
    session = _session()
    asset = _asset(session, balance=Decimal("50"), price=Decimal("10"), cycle_months=1)
    renew_asset(session, asset, cycles=1, pay_method="balance")
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("40.00")
    txns = session.exec(select(BalanceTxn)).all()
    assert len(txns) == 1
    assert txns[0].type == "renewal_debit"
    assert txns[0].amount == Decimal("-10.00")


def test_manual_renew_need_confirm_then_allow_negative():
    session = _session()
    asset = _asset(session, balance=Decimal("5"), price=Decimal("10"), cycle_months=1)
    try:
        renew_asset(session, asset, cycles=1, pay_method="balance", confirm=False)
        raise AssertionError("应当要求确认")
    except NeedConfirm as exc:
        assert exc.status_code == 409
        assert exc.detail["code"] == "NEED_CONFIRM"
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 10, 31)
    assert session.exec(select(Bill)).all() == []

    renew_asset(session, asset, cycles=1, pay_method="balance", confirm=True)
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("-5.00")
    session.refresh(asset)
    assert asset.next_renewal == date(2026, 11, 30)


def test_auto_renew_insufficient_keeps_due_date():
    session = _session()
    asset = _asset(
        session,
        balance=Decimal("3"),
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 9, 1),
        renew_policy="auto",
        pay_method="balance",
    )
    due = asset.next_renewal
    results = run_auto_renewals(session, today=date(2026, 9, 28))
    session.refresh(asset)
    assert asset.next_renewal == due
    assert asset.last_renewal_error == "余额不足"
    assert session.exec(select(Bill)).all() == []
    assert any(not r["ok"] for r in results)


def test_auto_renew_success_extends():
    session = _session()
    asset = _asset(
        session,
        balance=Decimal("100"),
        price=Decimal("10"),
        cycle_months=1,
        next_renewal=date(2026, 9, 1),
        renew_policy="auto",
        pay_method="balance",
    )
    run_auto_renewals(session, today=date(2026, 9, 28))
    session.refresh(asset)
    assert asset.next_renewal > date(2026, 9, 28)
    assert asset.last_renewal_error is None
    assert session.exec(select(Bill)).all()


def test_plan_change_charges_manual_amount_and_keeps_due_date():
    session = _session()
    asset = _asset(
        session,
        price=Decimal("15"),
        cycle_months=1,
        next_renewal=date(2026, 10, 26),
        pay_method="external",
        plan_name="VPS-2048",
        bandwidth="100Mbps",
        traffic_quota="1TB",
    )
    result = renew_asset(
        session,
        asset,
        mode="plan_change",
        amount=Decimal("6.78"),
        new_price=Decimal("20"),
        plan_name="VPS-4096",
        set_plan_name=True,
        bandwidth="200Mbps",
        set_bandwidth=True,
        traffic_quota="2TB",
        set_traffic_quota=True,
        pay_method="external",
    )
    assert result["ok"] is True
    session.refresh(asset)
    assert asset.price == Decimal("20.00")
    assert asset.plan_name == "VPS-4096"
    assert asset.bandwidth == "200Mbps"
    assert asset.traffic_quota == "2TB"
    assert asset.next_renewal == date(2026, 10, 26)
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1
    assert bills[0].category == "plan_change"
    assert bills[0].amount == Decimal("6.78")
    assert "15.00" in bills[0].notes
    assert "20.00" in bills[0].notes
    assert "100Mbps" in bills[0].notes and "200Mbps" in bills[0].notes
    assert "1TB" in bills[0].notes and "2TB" in bills[0].notes
    assert session.exec(select(BalanceTxn)).all() == []
    title, body = build_plan_change_notice(
        asset,
        amount=Decimal("6.78"),
        currency="USD",
        old_price=Decimal("15"),
        new_price=Decimal("20"),
        old_plan="VPS-2048",
        old_bandwidth="100Mbps",
        old_traffic="1TB",
    )
    assert "套餐已调整" in title
    assert "6.78" in body
    assert "15.00" in body and "20.00" in body
    assert "2026-10-26" in body
    assert "VPS-2048" in body and "VPS-4096" in body
    assert "100Mbps" in body and "200Mbps" in body
    assert "1TB" in body and "2TB" in body


def test_plan_change_keeps_plan_name_when_not_set():
    session = _session()
    asset = _asset(session, price=Decimal("15"), plan_name="保持原套餐", pay_method="balance", balance=Decimal("30"))
    renew_asset(
        session,
        asset,
        mode="plan_change",
        amount=Decimal("1.25"),
        new_price=Decimal("18"),
        pay_method="balance",
    )
    session.refresh(asset)
    assert asset.plan_name == "保持原套餐"
    assert asset.price == Decimal("18.00")
    assert asset.next_renewal == date(2026, 10, 31)
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("28.75")
    txn = session.exec(select(BalanceTxn)).one()
    assert txn.type == "renewal_debit"
    assert txn.amount == Decimal("-1.25")


def test_plan_change_need_confirm_does_not_rewrite_price():
    session = _session()
    asset = _asset(session, balance=Decimal("2"), price=Decimal("15"), pay_method="balance")
    with pytest.raises(NeedConfirm):
        renew_asset(
            session,
            asset,
            mode="plan_change",
            amount=Decimal("6.78"),
            new_price=Decimal("20"),
            pay_method="balance",
            confirm=False,
        )
    session.refresh(asset)
    assert asset.price == Decimal("15")
    assert asset.next_renewal == date(2026, 10, 31)
    assert session.exec(select(Bill)).all() == []

    renew_asset(
        session,
        asset,
        mode="plan_change",
        amount=Decimal("6.78"),
        new_price=Decimal("20"),
        pay_method="balance",
        confirm=True,
    )
    session.refresh(asset)
    account = session.get(Account, asset.account_id)
    assert asset.price == Decimal("20.00")
    assert asset.next_renewal == date(2026, 10, 31)
    assert account.balance == Decimal("-4.78")


def test_plan_change_requires_manual_amount_and_new_price():
    session = _session()
    asset = _asset(session, pay_method="external")
    with pytest.raises(HTTPException) as missing_amount:
        renew_asset(session, asset, mode="plan_change", new_price=Decimal("20"))
    assert missing_amount.value.status_code == 400
    with pytest.raises(HTTPException) as missing_price:
        renew_asset(session, asset, mode="plan_change", amount=Decimal("1"))
    assert missing_price.value.status_code == 400
    session.refresh(asset)
    assert asset.price == Decimal("30")
    assert session.exec(select(Bill)).all() == []


def test_traffic_pack_records_extra_charge_without_changing_plan():
    session = _session()
    asset = _asset(
        session,
        nickname="SG-VPS",
        price=Decimal("15"),
        next_renewal=date(2026, 10, 26),
        pay_method="external",
        traffic_quota="1TB",
        bandwidth="100Mbps",
    )
    result = renew_asset(
        session,
        asset,
        mode="traffic_pack",
        amount=Decimal("5"),
        traffic_size="1TB",
        pay_method="external",
    )
    assert result["ok"] is True
    session.refresh(asset)
    assert asset.price == Decimal("15")
    assert asset.next_renewal == date(2026, 10, 26)
    assert asset.traffic_quota == "1TB"
    assert asset.bandwidth == "100Mbps"
    bill = session.exec(select(Bill)).one()
    assert bill.category == "traffic_pack"
    assert bill.amount == Decimal("5.00")
    assert "SG-VPS购买 1TB流量，花费 USD 5.00" in bill.notes
    title, body = build_traffic_pack_notice(asset, amount=Decimal("5"), currency="USD", traffic_size="1TB")
    assert "流量包" in title
    assert "1TB" in body
    assert "5.00" in body
    assert "2026-10-26" in body


def test_traffic_pack_need_confirm_writes_nothing():
    session = _session()
    asset = _asset(session, balance=Decimal("1"), price=Decimal("15"), pay_method="balance")
    with pytest.raises(NeedConfirm):
        renew_asset(
            session,
            asset,
            mode="traffic_pack",
            amount=Decimal("5"),
            traffic_size="1TB",
            pay_method="balance",
        )
    session.refresh(asset)
    assert asset.price == Decimal("15")
    assert session.exec(select(Bill)).all() == []
    renew_asset(
        session,
        asset,
        mode="traffic_pack",
        amount=Decimal("5"),
        traffic_size="1TB流量",
        pay_method="balance",
        confirm=True,
    )
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("-4.00")
    assert session.exec(select(Bill)).one().notes.endswith("花费 USD 5.00")


def test_traffic_pack_requires_size():
    session = _session()
    asset = _asset(session, pay_method="external")
    with pytest.raises(HTTPException) as exc:
        renew_asset(session, asset, mode="traffic_pack", amount=Decimal("5"), traffic_size="  ")
    assert exc.value.status_code == 400


def test_purchase_balance_debits_and_records_payment():
    session = _session()
    asset = _asset(session, nickname="新机", balance=Decimal("50"), price=Decimal("10"), pay_method="balance")
    result = purchase_new_asset(session, asset)
    session.commit()
    assert result["payment"].kind == "new_order"
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("40.00")
    payment = session.exec(select(Payment)).one()
    assert payment.amount == Decimal("10.00")
    assert payment.asset_id == asset.id
    bill = session.exec(select(Bill)).one()
    assert bill.category == "new_order"
    assert bill.pay_method == "balance"
    txn = session.exec(select(BalanceTxn)).one()
    assert txn.type == "purchase_debit"
    assert txn.amount == Decimal("-10.00")
    assert txn.payment_id == payment.id


def test_purchase_external_records_payment_without_debit():
    session = _session()
    asset = _asset(session, nickname="外付机", balance=Decimal("50"), price=Decimal("12"), pay_method="external")
    purchase_new_asset(session, asset)
    session.commit()
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("50.00")
    bill = session.exec(select(Bill)).one()
    assert bill.category == "new_order"
    assert bill.pay_method == "external"
    assert bill.amount == Decimal("12.00")
    assert session.exec(select(BalanceTxn)).all() == []
    assert session.exec(select(Payment)).one().kind == "new_order"


def test_purchase_need_confirm_then_allows_negative():
    session = _session()
    asset = _asset(session, balance=Decimal("3"), price=Decimal("10"), pay_method="balance")
    with pytest.raises(NeedConfirm):
        purchase_new_asset(session, asset, confirm=False)
    assert session.exec(select(Payment)).all() == []
    assert session.exec(select(Bill)).all() == []
    purchase_new_asset(session, asset, confirm=True)
    session.commit()
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("-7.00")


def test_purchase_zero_price_skips_records():
    session = _session()
    asset = _asset(session, price=Decimal("0"), pay_method="balance", balance=Decimal("20"))
    assert purchase_new_asset(session, asset) is None
    session.commit()
    account = session.get(Account, asset.account_id)
    assert account.balance == Decimal("20.00")
    assert session.exec(select(Payment)).all() == []
    assert session.exec(select(Bill)).all() == []
