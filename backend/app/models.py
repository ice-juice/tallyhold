from datetime import date as Date
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Column, Numeric, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


def _now() -> datetime:
    return datetime.now()


class Provider(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True, max_length=200)
    website: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    accounts: list["Account"] = Relationship(back_populates="provider")


class Account(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("provider_id", "name", name="uq_account_provider_name"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    provider_id: int = Field(foreign_key="provider.id", index=True)
    name: str = Field(max_length=200)
    login_id: Optional[str] = Field(default=None, max_length=300)
    currency: str = Field(default="USD", max_length=8)
    balance: Decimal = Field(default=Decimal("0"), sa_column=Column(Numeric(18, 4), nullable=False))
    low_balance_threshold: Decimal = Field(
        default=Decimal("0"), sa_column=Column(Numeric(18, 4), nullable=False)
    )
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    provider: Optional[Provider] = Relationship(back_populates="accounts")
    assets: list["Asset"] = Relationship(back_populates="account")
    txns: list["BalanceTxn"] = Relationship(back_populates="account")
    bills: list["Bill"] = Relationship(back_populates="account")
    payments: list["Payment"] = Relationship(
        back_populates="account",
        sa_relationship_kwargs={"foreign_keys": "[Payment.account_id]"},
    )


class Asset(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    type: str = Field(default="other", max_length=32, index=True)
    service_id: Optional[str] = Field(default=None, max_length=200, index=True)
    nickname: str = Field(max_length=200)
    product_name: Optional[str] = Field(default=None, max_length=300)
    plan_name: Optional[str] = Field(default=None, max_length=300)
    region: Optional[str] = Field(default=None, max_length=200)
    ip: Optional[str] = None
    hostname: Optional[str] = Field(default=None, max_length=300)
    spec: Optional[str] = None
    bandwidth: Optional[str] = Field(default=None, max_length=200)
    traffic_quota: Optional[str] = Field(default=None, max_length=200)
    price: Decimal = Field(default=Decimal("0"), sa_column=Column(Numeric(18, 4), nullable=False))
    currency: str = Field(default="USD", max_length=8)
    billing_cycle: Optional[str] = Field(default=None, max_length=16)
    cycle_months: int = Field(default=1)
    billing_start: Optional[Date] = None
    next_renewal: Date
    renew_policy: str = Field(default="manual", max_length=16)
    pay_method: str = Field(default="external", max_length=16)
    remind_days: Optional[int] = None
    status: str = Field(default="active", max_length=16, index=True)
    last_renewal_error: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    account: Optional[Account] = Relationship(back_populates="assets")
    bills: list["Bill"] = Relationship(back_populates="asset")
    payments: list["Payment"] = Relationship(back_populates="asset")


class Bill(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    asset_id: Optional[int] = Field(default=None, foreign_key="asset.id", index=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    category: str = Field(default="other", max_length=32)
    amount: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    currency: str = Field(default="USD", max_length=8)
    fx_rate: Decimal = Field(default=Decimal("1"), sa_column=Column(Numeric(18, 8), nullable=False))
    pay_method: str = Field(default="external", max_length=16)
    date: Date = Field(index=True)
    notes: Optional[str] = None
    payment_id: Optional[int] = Field(default=None, foreign_key="payment.id", index=True)
    created_at: datetime = Field(default_factory=_now)
    asset: Optional[Asset] = Relationship(back_populates="bills")
    account: Optional[Account] = Relationship(back_populates="bills")
    payment: Optional["Payment"] = Relationship(back_populates="bills")


class BalanceTxn(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="account.id", index=True)
    type: str = Field(max_length=32, index=True)
    amount: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    balance_after: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    bill_id: Optional[int] = Field(default=None, foreign_key="bill.id")
    payment_id: Optional[int] = Field(default=None, foreign_key="payment.id", index=True)
    date: Date = Field(index=True)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    account: Optional[Account] = Relationship(back_populates="txns")
    payment: Optional["Payment"] = Relationship(back_populates="txns")


class PayAccount(SQLModel, table=True):
    """真实打款用的缴费账户：支付宝、USDT 钱包、交易所等。"""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=200)
    platform: str = Field(max_length=200, index=True)
    email: Optional[str] = Field(default=None, max_length=300)
    phone: Optional[str] = Field(default=None, max_length=80)
    identifier: Optional[str] = Field(default=None, max_length=400)
    icon_name: Optional[str] = Field(default=None, max_length=400)
    icon_mime: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    payments: list["Payment"] = Relationship(back_populates="pay_account")


class Payment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str = Field(max_length=32, index=True)
    title: Optional[str] = Field(default=None, max_length=300)
    account_id: Optional[int] = Field(default=None, foreign_key="account.id", index=True)
    asset_id: Optional[int] = Field(default=None, foreign_key="asset.id", index=True)
    pay_account_id: Optional[int] = Field(default=None, foreign_key="payaccount.id", index=True)
    amount: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    currency: str = Field(default="USD", max_length=8)
    fx_rate: Decimal = Field(default=Decimal("1"), sa_column=Column(Numeric(18, 8), nullable=False))
    fee: Decimal = Field(
        default=Decimal("0"),
        sa_column=Column(Numeric(18, 4), nullable=False, server_default="0"),
    )
    fee_currency: Optional[str] = Field(default=None, max_length=8)
    fee_fx_rate: Decimal = Field(
        default=Decimal("1"),
        sa_column=Column(Numeric(18, 8), nullable=False, server_default="1"),
    )
    paid_date: Date = Field(index=True)
    channel: str = Field(default="other", max_length=32)
    reference: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    account: Optional[Account] = Relationship(
        back_populates="payments",
        sa_relationship_kwargs={"foreign_keys": "[Payment.account_id]"},
    )
    asset: Optional[Asset] = Relationship(back_populates="payments")
    pay_account: Optional[PayAccount] = Relationship(back_populates="payments")
    files: list["PaymentFile"] = Relationship(back_populates="payment")
    bills: list["Bill"] = Relationship(back_populates="payment")
    txns: list["BalanceTxn"] = Relationship(back_populates="payment")


class PaymentFile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    payment_id: int = Field(foreign_key="payment.id", index=True)
    original_name: str = Field(max_length=400)
    stored_name: str = Field(max_length=400)
    mime: Optional[str] = Field(default=None, max_length=120)
    size: int = Field(default=0)
    created_at: datetime = Field(default_factory=_now)
    payment: Optional[Payment] = Relationship(back_populates="files")


class Settings(SQLModel, table=True):
    key: str = Field(primary_key=True, max_length=64)
    value: str


class NotifyLog(SQLModel, table=True):
    """实际发出的通知留痕；不存 Bot Token / SMTP 密码。"""

    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=_now, index=True)
    kind: str = Field(max_length=32, index=True)
    channel: str = Field(max_length=16, index=True)
    title: str = Field(max_length=500)
    body: Optional[str] = None
    ok: bool = Field(default=False, index=True)
    error: Optional[str] = None
    target_summary: Optional[str] = Field(default=None, max_length=400)


class CardAccount(SQLModel, table=True):
    """持卡账户：一个账户下可挂多张信用卡。

    balance_mode=account 时，余额记在账户上，名下卡的待扣一起和这笔比较。
    balance_mode=card 时，每张卡各自记余额，账户余额不参与判断。
    """

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True, max_length=200)
    issuer: Optional[str] = Field(default=None, max_length=200)
    holder: Optional[str] = Field(default=None, max_length=200)
    balance_mode: str = Field(default="card", max_length=16)
    currency: str = Field(default="USD", max_length=8)
    balance: Decimal = Field(default=Decimal("0"), sa_column=Column(Numeric(18, 4), nullable=False))
    balance_updated_at: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    cards: list["CreditCard"] = Relationship(back_populates="card_account")


class CreditCard(SQLModel, table=True):
    """信用卡。完整卡号不入库，存在本机加密保险库 data/cards.enc。"""

    __table_args__ = (UniqueConstraint("card_account_id", "name", name="uq_card_account_name"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    card_account_id: int = Field(foreign_key="cardaccount.id", index=True)
    name: str = Field(max_length=200)
    alias: Optional[str] = Field(default=None, max_length=100)
    brand: str = Field(default="other", max_length=16)
    last4: Optional[str] = Field(default=None, max_length=4)
    pan_stored: bool = Field(default=False)
    currency: str = Field(default="USD", max_length=8)
    balance: Decimal = Field(default=Decimal("0"), sa_column=Column(Numeric(18, 4), nullable=False))
    balance_updated_at: Optional[datetime] = None
    remind_days: Optional[int] = None
    status: str = Field(default="active", max_length=16, index=True)
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    card_account: Optional[CardAccount] = Relationship(back_populates="cards")
    subscriptions: list["CardSubscription"] = Relationship(back_populates="card")
    charges: list["CardCharge"] = Relationship(back_populates="card")


class CardSubscription(SQLModel, table=True):
    """挂在某张卡上的订阅付费项。"""

    id: Optional[int] = Field(default=None, primary_key=True)
    card_id: int = Field(foreign_key="creditcard.id", index=True)
    name: str = Field(max_length=200)
    merchant: Optional[str] = Field(default=None, max_length=200)
    amount: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    currency: str = Field(default="USD", max_length=8)
    billing_cycle: str = Field(default="monthly", max_length=16)
    cycle_months: int = Field(default=1)
    billing_start: Date
    next_charge: Date = Field(index=True)
    remind_days: Optional[int] = None
    status: str = Field(default="active", max_length=16, index=True)
    cancelled_at: Optional[Date] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    card: Optional[CreditCard] = Relationship(back_populates="subscriptions")
    charges: list["CardCharge"] = Relationship(back_populates="subscription")


class CardCharge(SQLModel, table=True):
    """一期扣费：计划日生成 pending，结果由用户确认。"""

    __table_args__ = (
        UniqueConstraint("subscription_id", "planned_date", name="uq_card_charge_period"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    subscription_id: Optional[int] = Field(
        default=None, foreign_key="cardsubscription.id", index=True
    )
    card_id: int = Field(foreign_key="creditcard.id", index=True)
    planned_date: Date = Field(index=True)
    amount: Decimal = Field(sa_column=Column(Numeric(18, 4), nullable=False))
    currency: str = Field(default="USD", max_length=8)
    fx_rate: Decimal = Field(default=Decimal("1"), sa_column=Column(Numeric(18, 8), nullable=False))
    status: str = Field(default="pending", max_length=16, index=True)
    charged_date: Optional[Date] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    subscription: Optional[CardSubscription] = Relationship(back_populates="charges")
    card: Optional[CreditCard] = Relationship(back_populates="charges")
