from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


class ProviderIn(BaseModel):
    name: str
    website: Optional[str] = None
    notes: Optional[str] = None


class ProviderOut(ProviderIn):
    id: int
    created_at: datetime
    updated_at: datetime


class AccountIn(BaseModel):
    provider_id: int
    name: str
    login_id: Optional[str] = None
    currency: str = "USD"
    balance: Decimal = Decimal("0")
    low_balance_threshold: Decimal = Decimal("0")
    notes: Optional[str] = None


class AccountUpdate(BaseModel):
    name: Optional[str] = None
    login_id: Optional[str] = None
    currency: Optional[str] = None
    low_balance_threshold: Optional[Decimal] = None
    notes: Optional[str] = None


class AccountOut(BaseModel):
    id: int
    provider_id: int
    provider_name: Optional[str] = None
    name: str
    login_id: Optional[str] = None
    currency: str
    balance: Decimal
    low_balance_threshold: Decimal
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class AssetIn(BaseModel):
    account_id: int
    type: str = "other"
    service_id: Optional[str] = None
    nickname: str
    product_name: Optional[str] = None
    plan_name: Optional[str] = None
    region: Optional[str] = None
    ip: Optional[str] = None
    hostname: Optional[str] = None
    spec: Optional[str] = None
    bandwidth: Optional[str] = None
    traffic_quota: Optional[str] = None
    price: Decimal
    currency: str = "USD"
    billing_cycle: Optional[str] = None
    cycle_months: Optional[int] = Field(default=None, ge=1)
    billing_start: Optional[date] = None
    next_renewal: Optional[date] = None
    renew_policy: str = "manual"
    pay_method: str = "external"
    remind_days: Optional[int] = None
    status: str = "active"
    notes: Optional[str] = None
    record_purchase: bool = True
    deduct_balance: bool = False
    confirm: bool = False


class AssetUpdate(BaseModel):
    account_id: Optional[int] = None
    type: Optional[str] = None
    service_id: Optional[str] = None
    nickname: Optional[str] = None
    product_name: Optional[str] = None
    plan_name: Optional[str] = None
    region: Optional[str] = None
    ip: Optional[str] = None
    hostname: Optional[str] = None
    spec: Optional[str] = None
    bandwidth: Optional[str] = None
    traffic_quota: Optional[str] = None
    price: Optional[Decimal] = None
    currency: Optional[str] = None
    billing_cycle: Optional[str] = None
    cycle_months: Optional[int] = Field(default=None, ge=1)
    billing_start: Optional[date] = None
    next_renewal: Optional[date] = None
    renew_policy: Optional[str] = None
    pay_method: Optional[str] = None
    remind_days: Optional[int] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class AssetOut(AssetIn):
    id: int
    billing_cycle: str
    billing_cycle_label: str
    billing_start: Optional[date] = None
    next_renewal: date
    last_renewal_error: Optional[str] = None
    provider_id: Optional[int] = None
    provider_name: Optional[str] = None
    account_name: Optional[str] = None
    days_left: Optional[int] = None
    monthly_cost: Optional[Decimal] = None
    monthly_cost_base: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime


class RenewIn(BaseModel):
    mode: Literal["renew", "plan_change", "traffic_pack"] = "renew"
    cycles: int = Field(default=1, ge=1)
    amount: Optional[Decimal] = None
    new_price: Optional[Decimal] = None
    traffic_size: Optional[str] = None
    plan_name: Optional[str] = None
    bandwidth: Optional[str] = None
    traffic_quota: Optional[str] = None
    pay_method: Optional[str] = None
    confirm: bool = False
    date: Optional[date] = None
    notes: Optional[str] = None
    record_payment: bool = False


class TransferIn(BaseModel):
    account_id: int


class AmountIn(BaseModel):
    amount: Decimal
    notes: Optional[str] = None
    date: Optional[date] = None


class BillIn(BaseModel):
    asset_id: Optional[int] = None
    account_id: int
    category: str = "other"
    amount: Decimal
    currency: Optional[str] = None
    pay_method: str = "external"
    date: Optional[date] = None
    notes: Optional[str] = None


class BillOut(BaseModel):
    id: int
    asset_id: Optional[int] = None
    account_id: int
    category: str
    amount: Decimal
    currency: str
    fx_rate: Decimal
    amount_base: Decimal
    pay_method: str
    date: date
    notes: Optional[str] = None
    asset_nickname: Optional[str] = None
    account_name: Optional[str] = None
    provider_name: Optional[str] = None
    created_at: datetime


class TxnOut(BaseModel):
    id: int
    account_id: int
    type: str
    amount: Decimal
    balance_after: Decimal
    bill_id: Optional[int] = None
    date: date
    notes: Optional[str] = None
    created_at: datetime


class PayAccountIn(BaseModel):
    name: str
    platform: str
    email: Optional[str] = None
    phone: Optional[str] = None
    identifier: Optional[str] = None
    notes: Optional[str] = None


class PayAccountUpdate(BaseModel):
    name: Optional[str] = None
    platform: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    identifier: Optional[str] = None
    notes: Optional[str] = None


class PayAccountOut(BaseModel):
    id: int
    name: str
    platform: str
    email: Optional[str] = None
    phone: Optional[str] = None
    identifier: Optional[str] = None
    notes: Optional[str] = None
    icon_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class PaymentIn(BaseModel):
    kind: str
    title: Optional[str] = None
    account_id: Optional[int] = None
    asset_id: Optional[int] = None
    pay_account_id: Optional[int] = None
    amount: Decimal
    currency: Optional[str] = None
    fee: Decimal = Decimal("0")
    fee_currency: Optional[str] = None
    paid_date: Optional[date] = None
    channel: str = "other"
    reference: Optional[str] = None
    notes: Optional[str] = None
    apply_renew: bool = False
    create_bill: bool = True
    cycles: int = Field(default=1, ge=1)


class PaymentFileOut(BaseModel):
    id: int
    original_name: str
    mime: Optional[str] = None
    size: int
    url: str
    created_at: datetime


class PaymentOut(BaseModel):
    id: int
    kind: str
    title: Optional[str] = None
    account_id: Optional[int] = None
    asset_id: Optional[int] = None
    pay_account_id: Optional[int] = None
    pay_account_name: Optional[str] = None
    pay_account_platform: Optional[str] = None
    pay_account_icon_url: Optional[str] = None
    amount: Decimal
    currency: str
    fx_rate: Decimal
    amount_base: Decimal
    fee: Decimal = Decimal("0")
    fee_currency: Optional[str] = None
    fee_fx_rate: Decimal = Decimal("1")
    fee_base: Decimal = Decimal("0")
    paid_date: date
    channel: str
    reference: Optional[str] = None
    notes: Optional[str] = None
    provider_name: Optional[str] = None
    account_name: Optional[str] = None
    asset_nickname: Optional[str] = None
    file_count: int = 0
    files: list[PaymentFileOut] = []
    created_at: datetime


class PaymentUpdate(BaseModel):
    title: Optional[str] = None
    channel: Optional[str] = None
    pay_account_id: Optional[int] = None
    reference: Optional[str] = None
    notes: Optional[str] = None
    paid_date: Optional[date] = None
    fee: Optional[Decimal] = None
    fee_currency: Optional[str] = None


class SettingsOut(BaseModel):
    base_currency: str
    rates: dict[str, float]
    remind_days: int
    forecast_horizon_days: int
    notify_telegram_enabled: bool = False
    notify_telegram_chat_id: str = ""
    notify_email_enabled: bool = False
    notify_email_to: str = ""
    notify_bark_enabled: bool = False
    card_remind_days: int = 7
    notify_card_enabled: bool = True
    card_telegram_reuse: bool = True
    card_email_reuse: bool = True
    card_bark_reuse: bool = True
    card_telegram_chat_id: str = ""


class SettingsIn(BaseModel):
    base_currency: Optional[str] = None
    rates: Optional[dict[str, float]] = None
    remind_days: Optional[int] = None
    forecast_horizon_days: Optional[int] = None
    notify_telegram_enabled: Optional[bool] = None
    notify_telegram_chat_id: Optional[str] = None
    notify_email_enabled: Optional[bool] = None
    notify_email_to: Optional[str] = None
    notify_bark_enabled: Optional[bool] = None
    card_remind_days: Optional[int] = None
    notify_card_enabled: Optional[bool] = None
    card_telegram_reuse: Optional[bool] = None
    card_email_reuse: Optional[bool] = None
    card_bark_reuse: Optional[bool] = None
    card_telegram_chat_id: Optional[str] = None


# 开机自启动是系统状态而非业务设置，所以不并进 SettingsIn/Out。
class AutostartIn(BaseModel):
    enabled: bool


class CardAccountIn(BaseModel):
    name: str
    issuer: Optional[str] = None
    holder: Optional[str] = None
    balance_mode: str = "card"
    currency: str = "USD"
    notes: Optional[str] = None


class CardAccountUpdate(BaseModel):
    name: Optional[str] = None
    issuer: Optional[str] = None
    holder: Optional[str] = None
    balance_mode: Optional[str] = None
    currency: Optional[str] = None
    notes: Optional[str] = None


class CardAccountOut(BaseModel):
    id: int
    name: str
    issuer: Optional[str] = None
    holder: Optional[str] = None
    balance_mode: str = "card"
    currency: str = "USD"
    balance: Decimal = Decimal("0")
    balance_updated_at: Optional[datetime] = None
    due_total: Decimal = Decimal("0")
    due_count: int = 0
    due_days: int = 0
    balance_state: str = "card"
    gap: Decimal = Decimal("0")
    notes: Optional[str] = None
    card_count: int = 0
    created_at: datetime
    updated_at: datetime


class CardIn(BaseModel):
    card_account_id: int
    name: str
    alias: Optional[str] = None
    brand: str = "other"
    number: Optional[str] = None
    currency: str = "USD"
    balance: Decimal = Decimal("0")
    remind_days: Optional[int] = Field(default=None, ge=0, le=365)
    status: str = "active"
    notes: Optional[str] = None


class CardUpdate(BaseModel):
    card_account_id: Optional[int] = None
    name: Optional[str] = None
    alias: Optional[str] = None
    brand: Optional[str] = None
    currency: Optional[str] = None
    remind_days: Optional[int] = Field(default=None, ge=0, le=365)
    status: Optional[str] = None
    notes: Optional[str] = None


class CardOut(BaseModel):
    id: int
    card_account_id: int
    card_account_name: Optional[str] = None
    card_account_issuer: Optional[str] = None
    name: str
    alias: Optional[str] = None
    display_name: str
    brand: str
    last4: Optional[str] = None
    pan_stored: bool = False
    masked_number: Optional[str] = None
    currency: str
    balance_mode: str = "card"
    balance_currency: str = "USD"
    balance: Decimal
    balance_updated_at: Optional[datetime] = None
    account_due_total: Decimal = Decimal("0")
    account_due_days: int = 0
    remind_days: Optional[int] = None
    effective_remind_days: int = 7
    status: str
    notes: Optional[str] = None
    subscription_count: int = 0
    due_days: int = 7
    due_total: Decimal = Decimal("0")
    due_count: int = 0
    balance_state: str = "unknown"
    gap: Decimal = Decimal("0")
    next_charge_date: Optional[date] = None
    next_charge_name: Optional[str] = None
    pending_confirm_count: int = 0
    created_at: datetime
    updated_at: datetime


class CardNumberIn(BaseModel):
    number: str


class CardBalanceIn(BaseModel):
    balance: Decimal


class CardSubscriptionIn(BaseModel):
    card_id: int
    name: str
    merchant: Optional[str] = None
    amount: Decimal
    currency: Optional[str] = None
    billing_cycle: Optional[str] = None
    cycle_months: Optional[int] = Field(default=None, ge=1)
    billing_start: Optional[date] = None
    next_charge: Optional[date] = None
    remind_days: Optional[int] = Field(default=None, ge=0, le=365)
    status: str = "active"
    notes: Optional[str] = None


class CardSubscriptionUpdate(BaseModel):
    card_id: Optional[int] = None
    name: Optional[str] = None
    merchant: Optional[str] = None
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    billing_cycle: Optional[str] = None
    billing_start: Optional[date] = None
    next_charge: Optional[date] = None
    remind_days: Optional[int] = Field(default=None, ge=0, le=365)
    status: Optional[str] = None
    notes: Optional[str] = None


class CardSubscriptionOut(BaseModel):
    id: int
    card_id: int
    card_display_name: Optional[str] = None
    card_account_name: Optional[str] = None
    name: str
    merchant: Optional[str] = None
    amount: Decimal
    currency: str
    amount_base: Decimal = Decimal("0")
    billing_cycle: str
    billing_cycle_label: str
    cycle_months: int
    billing_start: date
    next_charge: date
    days_left: Optional[int] = None
    remind_days: Optional[int] = None
    effective_remind_days: int = 7
    status: str
    cancelled_at: Optional[date] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class CardSubscriptionCancelIn(BaseModel):
    cancel_date: Optional[date] = None


class CardChargeIn(BaseModel):
    card_id: int
    subscription_id: Optional[int] = None
    planned_date: date
    amount: Decimal
    currency: Optional[str] = None
    status: str = "pending"
    charged_date: Optional[date] = None
    notes: Optional[str] = None


class CardChargeConfirmIn(BaseModel):
    result: Literal["paid", "unpaid", "skipped"]
    charged_date: Optional[date] = None
    amount: Optional[Decimal] = None
    notes: Optional[str] = None


class CardChargeConfirmBatchIn(BaseModel):
    ids: list[int]
    result: Literal["paid", "unpaid", "skipped"]
    charged_date: Optional[date] = None


class CardChargeOut(BaseModel):
    id: int
    subscription_id: Optional[int] = None
    subscription_name: Optional[str] = None
    merchant: Optional[str] = None
    card_id: int
    card_display_name: Optional[str] = None
    card_account_name: Optional[str] = None
    planned_date: date
    amount: Decimal
    currency: str
    fx_rate: Decimal
    amount_base: Decimal
    status: str
    status_label: str
    awaiting: bool = False
    overdue_days: int = 0
    charged_date: Optional[date] = None
    notes: Optional[str] = None
    created_at: datetime
