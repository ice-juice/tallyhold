import json
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from fastapi import HTTPException, UploadFile
from openpyxl import load_workbook
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.models import Account, Asset, BalanceTxn, Bill, Payment, Provider, Settings
from backend.app.schemas import PaymentIn
from backend.app.services.excel_io import export_cash_report
from backend.app.services.finance import money, to_base
from backend.app.services.payment import create_payment, save_receipt
from backend.app.services.reports import accrual_report, cash_report, reconcile_report
from backend.app.services.settings_svc import ensure_defaults, get_fx_rate, rates_decimal, read_settings


def _session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def _account(session: Session, balance=Decimal("0")) -> tuple[Account, Asset]:
    provider = Provider(name="测试平台")
    session.add(provider)
    session.flush()
    account = Account(
        provider_id=provider.id,
        name="主号",
        currency="USD",
        balance=balance,
        low_balance_threshold=Decimal("0"),
    )
    session.add(account)
    session.flush()
    asset = Asset(
        account_id=account.id,
        type="vps",
        nickname="季缴机",
        price=Decimal("30"),
        currency="USD",
        cycle_months=3,
        next_renewal=date(2026, 10, 31),
        renew_policy="manual",
        pay_method="balance",
        status="active",
        created_at=datetime(2026, 1, 1),
    )
    session.add(asset)
    session.commit()
    session.refresh(account)
    session.refresh(asset)
    return account, asset


def test_recharge_payment_increases_balance_and_is_cash():
    session = _session()
    account, _ = _account(session)
    payment = create_payment(
        session,
        PaymentIn(kind="recharge", account_id=account.id, amount=Decimal("100"), paid_date=date(2026, 10, 5)),
    )
    session.refresh(account)
    assert account.balance == Decimal("100.00")
    txns = session.exec(select(BalanceTxn)).all()
    assert len(txns) == 1
    assert txns[0].type == "recharge"
    assert txns[0].payment_id == payment.id
    assert session.exec(select(Bill)).all() == []
    cash = cash_report(session, 2026, 10)
    assert cash["total_base"] == Decimal("100.00")
    assert cash["items"][0]["kind"] == "recharge"


def test_new_order_creates_bill_not_balance():
    session = _session()
    account, asset = _account(session, Decimal("20"))
    create_payment(
        session,
        PaymentIn(
            kind="new_order",
            account_id=account.id,
            asset_id=asset.id,
            amount=Decimal("174"),
            paid_date=date(2026, 10, 8),
            channel="alipay",
        ),
    )
    session.refresh(account)
    assert account.balance == Decimal("20.00")
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1
    assert bills[0].category == "new_order"
    cash = cash_report(session, 2026, 10)
    assert cash["total_base"] == Decimal("174.00")


def test_renewal_apply_extends_due_date():
    session = _session()
    account, asset = _account(session)
    create_payment(
        session,
        PaymentIn(
            kind="renewal",
            account_id=account.id,
            asset_id=asset.id,
            amount=Decimal("30"),
            paid_date=date(2026, 10, 31),
            apply_renew=True,
            create_bill=True,
        ),
    )
    session.refresh(asset)
    assert asset.next_renewal == date(2027, 1, 31)
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1
    assert bills[0].category == "renewal"
    assert bills[0].payment_id is not None


def test_accrual_quarterly_is_ten_and_archived_excluded():
    session = _session()
    account, asset = _account(session)
    monthly = Asset(
        account_id=account.id,
        type="dedicated",
        nickname="月缴机",
        price=Decimal("40"),
        currency="USD",
        cycle_months=1,
        next_renewal=date(2026, 10, 1),
        status="active",
        created_at=datetime(2026, 1, 1),
    )
    archived = Asset(
        account_id=account.id,
        type="vps",
        nickname="已归档",
        price=Decimal("99"),
        currency="USD",
        cycle_months=1,
        next_renewal=date(2026, 10, 1),
        status="archived",
        created_at=datetime(2026, 1, 1),
    )
    session.add(monthly)
    session.add(archived)
    session.commit()
    data = accrual_report(session, 2026, 10)
    names = {r["nickname"] for r in data["items"]}
    assert names == {"季缴机", "月缴机"}
    assert data["total_base"] == Decimal("50.00")
    by_name = {r["nickname"]: r["monthly_cost_base"] for r in data["items"]}
    assert by_name["季缴机"] == Decimal("10.00")
    assert by_name["月缴机"] == Decimal("40.00")


def test_reconcile_difference_is_cash_minus_accrual():
    session = _session()
    account, _ = _account(session)
    create_payment(
        session,
        PaymentIn(kind="recharge", account_id=account.id, amount=Decimal("100"), paid_date=date(2026, 10, 1)),
    )
    rec = reconcile_report(session, 2026, 10)
    assert rec["cash_total"] == Decimal("100.00")
    assert rec["accrual_total"] == Decimal("10.00")
    assert rec["difference"] == Decimal("90.00")


def test_save_receipt_png(tmp_path, monkeypatch):
    from backend.app import config
    from backend.app.services import payment as payment_svc

    monkeypatch.setattr(config, "PAYMENT_UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(payment_svc, "PAYMENT_UPLOAD_DIR", tmp_path)
    session = _session()
    account, _ = _account(session)
    pay = create_payment(
        session,
        PaymentIn(kind="recharge", account_id=account.id, amount=Decimal("10"), paid_date=date(2026, 10, 1)),
    )
    upload = UploadFile(filename="凭证.png", file=BytesIO(b"\x89PNG\r\n\x1a\nfake"))
    rec = save_receipt(session, pay, upload)
    assert rec.original_name == "凭证.png"
    assert rec.size > 0
    assert (tmp_path / str(pay.id) / rec.stored_name).exists()


def test_recharge_requires_platform_account():
    session = _session()
    try:
        create_payment(session, PaymentIn(kind="recharge", amount=Decimal("10"), paid_date=date(2026, 10, 1)))
        raise AssertionError("应当要求平台账户")
    except HTTPException as exc:
        assert exc.status_code == 400


def test_renewal_requires_asset():
    session = _session()
    account, _ = _account(session)
    try:
        create_payment(
            session,
            PaymentIn(kind="renewal", account_id=account.id, amount=Decimal("10"), paid_date=date(2026, 10, 1)),
        )
        raise AssertionError("应当要求关联资产")
    except HTTPException as exc:
        assert exc.status_code == 400
        assert "资产" in str(exc.detail)


def _set_usdt_rate(session: Session, rate: str = "7.2") -> None:
    row = session.get(Settings, "rates")
    row.value = json.dumps({"USD": 1, "USDT": rate})
    session.add(row)
    session.commit()


def _expected_base(session: Session, amount: Decimal, currency: str) -> Decimal:
    settings = read_settings(session)
    return to_base(amount, currency, rates_decimal(settings), settings.base_currency)


def test_recharge_fee_counts_as_cash_not_balance():
    session = _session()
    account, _ = _account(session)
    account.currency = "USDT"
    session.add(account)
    session.commit()
    _set_usdt_rate(session, "7.2")

    payment = create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=account.id,
            amount=Decimal("100"),
            fee=Decimal("0.5"),
            currency="USDT",
            paid_date=date(2026, 10, 8),
            notes="链上充值",
        ),
    )
    session.refresh(account)
    assert account.balance == Decimal("100.00")
    assert payment.fee == Decimal("0.50")
    assert payment.fee_currency == "USDT"
    assert payment.fee_fx_rate == get_fx_rate(session, "USDT")

    txns = session.exec(select(BalanceTxn)).all()
    assert len(txns) == 1
    assert txns[0].type == "recharge"
    assert txns[0].amount == Decimal("100.00")
    assert txns[0].payment_id == payment.id
    assert "手续费" not in (txns[0].notes or "")
    assert session.exec(select(Bill)).all() == []

    principal = _expected_base(session, Decimal("100"), "USDT")
    fee_base = _expected_base(session, Decimal("0.5"), "USDT")
    expected = money(principal + fee_base)
    cash = cash_report(session, 2026, 10)
    assert cash["total_base"] == expected
    assert cash["by_kind"] == [{"kind": "recharge", "amount_base": expected}]
    assert cash["by_account"][0]["amount_base"] == expected
    kinds = [row["line_type"] for row in cash["items"]]
    assert kinds == ["principal", "fee"]
    body = cash["items"][0]
    fee_line = cash["items"][1]
    assert body["amount"] == Decimal("100.00")
    assert body["amount_base"] == principal
    assert fee_line["amount"] == Decimal("0.50")
    assert fee_line["currency"] == "USDT"
    assert fee_line["amount_base"] == fee_base
    assert "手续费" in fee_line["title"]
    assert "手续费" in (fee_line["notes"] or "")
    assert fee_line["kind"] == "recharge"

    raw = export_cash_report(session, 2026, 10)
    wb = load_workbook(BytesIO(raw))
    sheet = wb["实付交易"]
    exported = list(sheet.iter_rows(min_row=2, values_only=True))
    fee_rows = [row for row in exported if row[2] and "手续费" in str(row[2])]
    assert len(fee_rows) == 1
    assert money(fee_rows[0][6]) == Decimal("0.50")
    assert money(fee_rows[0][8]) == fee_base
    summary = wb["汇总"]
    assert summary.cell(2, 1).value == "实付合计"
    assert money(summary.cell(2, 2).value) == expected


def test_zero_fee_keeps_cash_report_unchanged():
    session = _session()
    account, _ = _account(session)
    create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=account.id,
            amount=Decimal("100"),
            fee=Decimal("0"),
            paid_date=date(2026, 10, 5),
        ),
    )
    session.refresh(account)
    assert account.balance == Decimal("100.00")
    cash = cash_report(session, 2026, 10)
    assert len(cash["items"]) == 1
    assert cash["items"][0]["line_type"] == "principal"
    assert cash["items"][0]["fee"] == Decimal("0.00")
    assert cash["total_base"] == Decimal("100.00")
    assert cash["by_kind"] == [{"kind": "recharge", "amount_base": Decimal("100.00")}]


def test_new_order_fee_does_not_change_balance_or_bill_amount():
    session = _session()
    account, asset = _account(session, Decimal("20"))
    create_payment(
        session,
        PaymentIn(
            kind="new_order",
            account_id=account.id,
            asset_id=asset.id,
            amount=Decimal("174"),
            fee=Decimal("0.5"),
            paid_date=date(2026, 10, 8),
        ),
    )
    session.refresh(account)
    assert account.balance == Decimal("20.00")
    assert session.exec(select(BalanceTxn)).all() == []
    bills = session.exec(select(Bill)).all()
    assert len(bills) == 1
    assert bills[0].amount == Decimal("174.00")
    cash = cash_report(session, 2026, 10)
    assert cash["total_base"] == Decimal("174.50")
    assert any(row["line_type"] == "fee" and row["amount"] == Decimal("0.50") for row in cash["items"])


def test_negative_fee_rejected():
    session = _session()
    account, _ = _account(session)
    try:
        create_payment(
            session,
            PaymentIn(
                kind="recharge",
                account_id=account.id,
                amount=Decimal("10"),
                fee=Decimal("-1"),
                paid_date=date(2026, 10, 1),
            ),
        )
        raise AssertionError("手续费不能为负")
    except HTTPException as exc:
        assert exc.status_code == 400
        assert "手续费" in str(exc.detail)
    session.refresh(account)
    assert account.balance == Decimal("0.00")


def test_payment_fee_migration_keeps_existing_rows(tmp_path):
    from sqlalchemy import create_engine, text

    from backend.app.db import ensure_payment_fee_columns

    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE payment ("
                "id INTEGER PRIMARY KEY, kind VARCHAR(32), amount NUMERIC(18, 4) NOT NULL, "
                "currency VARCHAR(8), fx_rate NUMERIC(18, 8) NOT NULL, paid_date DATE, title VARCHAR(300))"
            )
        )
        conn.execute(
            text(
                "INSERT INTO payment (id, kind, amount, currency, fx_rate, paid_date, title) "
                "VALUES (1, 'recharge', 25.01, 'USDT', 1, '2026-10-08', '余额充值')"
            )
        )
    ensure_payment_fee_columns(eng)
    ensure_payment_fee_columns(eng)
    with eng.connect() as conn:
        row = conn.execute(text("SELECT amount, title, fee, fee_currency FROM payment WHERE id = 1")).one()
    assert float(row.amount) == 25.01
    assert row.title == "余额充值"
    assert float(row.fee) == 0
    assert row.fee_currency == "USDT"
