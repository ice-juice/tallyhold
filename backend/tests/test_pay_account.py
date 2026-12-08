from datetime import date
from decimal import Decimal
from io import BytesIO

from fastapi import UploadFile
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.models import Account, PayAccount, Payment, Provider
from backend.app.schemas import PayAccountIn, PaymentIn
from backend.app.services.pay_account import create_pay_account, delete_pay_account, save_icon
from backend.app.services.payment import create_payment
from backend.app.services.settings_svc import ensure_defaults


def _session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    ensure_defaults(session)
    return session


def test_create_pay_account_and_link_payment(tmp_path, monkeypatch):
    from backend.app import config
    from backend.app.services import pay_account as svc

    monkeypatch.setattr(config, "PAY_ACCOUNT_UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(svc, "PAY_ACCOUNT_UPLOAD_DIR", tmp_path)

    session = _session()
    provider = Provider(name="P")
    session.add(provider)
    session.flush()
    acc = Account(provider_id=provider.id, name="A", currency="USD", balance=Decimal("0"))
    session.add(acc)
    session.commit()

    wallet = create_pay_account(
        session,
        PayAccountIn(name="OKX-1", platform="OKX", email="a@b.com", phone="13800000000", identifier="UID-1"),
    )
    assert wallet.platform == "OKX"
    upload = UploadFile(filename="okx.png", file=BytesIO(b"\x89PNG\r\n\x1a\nicon"))
    wallet = save_icon(session, wallet, upload)
    assert wallet.icon_name.endswith(".png")
    assert (tmp_path / str(wallet.id) / wallet.icon_name).exists()

    payment = create_payment(
        session,
        PaymentIn(
            kind="recharge",
            account_id=acc.id,
            pay_account_id=wallet.id,
            amount=Decimal("20"),
            paid_date=date(2026, 10, 1),
        ),
    )
    assert payment.pay_account_id == wallet.id

    delete_pay_account(session, wallet)
    session.refresh(payment)
    assert payment.pay_account_id is None
    assert session.exec(select(PayAccount)).all() == []
    assert session.exec(select(Payment)).all()
