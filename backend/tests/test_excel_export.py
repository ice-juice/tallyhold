"""出账报表 Excel 导出接口：返回 xlsx，且与当月报表口径一致。"""

import json
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app.db import get_session
from backend.app.models import Account, Asset, Provider, Settings
from backend.app.routers.excel import router
from backend.app.schemas import PaymentIn
from backend.app.services.finance import money
from backend.app.services.payment import create_payment
from backend.app.services.reports import cash_report
from backend.app.services.settings_svc import ensure_defaults

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def _client(session: Session) -> TestClient:
    app = FastAPI()
    app.include_router(router)

    def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    return TestClient(app)


def _account(session: Session) -> tuple[Account, Asset]:
    provider = Provider(name="测试平台")
    session.add(provider)
    session.flush()
    account = Account(
        provider_id=provider.id,
        name="主号",
        currency="USD",
        balance=Decimal("0"),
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


def _set_rates(session: Session, rates: dict) -> None:
    row = session.get(Settings, "rates")
    row.value = json.dumps(rates)
    session.add(row)
    session.commit()


def _data_rows(sheet):
    return list(sheet.iter_rows(min_row=2, values_only=True))


def test_export_cash_returns_xlsx_with_separate_fee_row():
    session = _session()
    _set_rates(session, {"USD": 1, "CNY": 0.14})
    account, _ = _account(session)
    create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=account.id,
            amount=Decimal("100"),
            currency="USD",
            fee=Decimal("2"),
            fee_currency="CNY",
            paid_date=date(2026, 10, 8),
            title="十月充值",
        ),
    )
    create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=account.id,
            amount=Decimal("50"),
            currency="USD",
            fee=Decimal("1"),
            fee_currency="CNY",
            paid_date=date(2026, 9, 1),
            title="九月充值",
        ),
    )
    report = cash_report(session, 2026, 10)
    res = _client(session).get("/api/excel/export/cash", params={"year": 2026, "month": 10})

    assert res.status_code == 200
    assert XLSX_TYPE in res.headers["content-type"]
    assert res.content[:2] == b"PK"

    wb = load_workbook(BytesIO(res.content))
    rows = _data_rows(wb["实付交易"])
    assert len(rows) == len(report["items"]) == 2
    principal = next(row for row in rows if row[2] == "十月充值")
    fee_rows = [row for row in rows if row[2] and "手续费" in str(row[2])]
    assert len(fee_rows) == 1
    fee = fee_rows[0]
    assert principal[3] == "测试平台"
    assert principal[4] == "主号"
    assert money(principal[6]) == Decimal("100.00")
    assert principal[7] == "USD"
    assert money(principal[8]) == Decimal("100.00")
    assert money(fee[6]) == Decimal("2.00")
    assert fee[7] == "CNY"
    assert money(fee[8]) == Decimal("0.28")
    assert all(money(row[6]) != Decimal("102.00") for row in rows)
    assert all("九月" not in str(row[2] or "") for row in rows)

    summary = _data_rows(wb["汇总"])
    assert summary[0][0] == "实付合计"
    assert money(summary[0][1]) == report["total_base"] == Decimal("100.28")


def test_export_cash_omits_zero_fee_row():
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
            title="普通充值",
        ),
    )
    res = _client(session).get("/api/excel/export/cash", params={"year": 2026, "month": 10})
    assert res.status_code == 200
    assert res.content[:2] == b"PK"
    rows = _data_rows(load_workbook(BytesIO(res.content))["实付交易"])
    assert len(rows) == 1
    assert rows[0][2] == "普通充值"
    assert money(rows[0][6]) == Decimal("100.00")


def test_bill_report_export_endpoints_return_xlsx():
    session = _session()
    client = _client(session)
    for path in (
        "/api/excel/export/cash",
        "/api/excel/export/accrual",
        "/api/excel/export/reconcile",
        "/api/excel/export/bills",
    ):
        res = client.get(path, params={"year": 2026, "month": 10})
        assert res.status_code == 200, path
        assert "spreadsheet" in res.headers["content-type"]
        assert res.content[:2] == b"PK"
