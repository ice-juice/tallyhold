from collections.abc import Generator

from sqlalchemy import event, inspect, text
from sqlmodel import Session, SQLModel, create_engine

from backend.app.config import DATA_DIR, DB_PATH, PAY_ACCOUNT_UPLOAD_DIR, PAYMENT_UPLOAD_DIR
from backend.app import models as _models  # noqa: F401  注册全部表

DATA_DIR.mkdir(parents=True, exist_ok=True)
PAYMENT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
PAY_ACCOUNT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}",
    echo=False,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def _add_column_if_missing(table: str, column: str, ddl: str, bind=None) -> None:
    bind = bind or engine
    insp = inspect(bind)
    names = {t.lower() for t in insp.get_table_names()}
    if table.lower() not in names:
        return
    actual = next(t for t in insp.get_table_names() if t.lower() == table.lower())
    cols = {c["name"] for c in insp.get_columns(actual)}
    if column not in cols:
        with bind.begin() as conn:
            conn.execute(text(f"ALTER TABLE {actual} ADD COLUMN {ddl}"))


def _sqlite_columns(bind, table: str) -> set[str]:
    with bind.connect() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return {row[1] for row in rows}


def ensure_payment_fee_columns(bind=None) -> None:
    """给已有 payment 表补手续费列。只加列、回填空值，不改金额和余额。"""
    bind = bind or engine
    insp = inspect(bind)
    names = {t.lower(): t for t in insp.get_table_names()}
    if "payment" not in names:
        return
    actual = names["payment"]
    _add_column_if_missing(actual, "fee", "fee NUMERIC(18, 4) NOT NULL DEFAULT 0", bind)
    _add_column_if_missing(actual, "fee_currency", "fee_currency VARCHAR(8)", bind)
    _add_column_if_missing(actual, "fee_fx_rate", "fee_fx_rate NUMERIC(18, 8) NOT NULL DEFAULT 1", bind)
    cols = _sqlite_columns(bind, actual)
    if "fee" not in cols or "currency" not in cols:
        return
    with bind.begin() as conn:
        conn.execute(text(f"UPDATE {actual} SET fee = 0 WHERE fee IS NULL"))
        if "fee_currency" in cols:
            conn.execute(
                text(
                    f"UPDATE {actual} SET fee_currency = currency "
                    "WHERE fee_currency IS NULL OR fee_currency = ''"
                )
            )
        if "fee_fx_rate" in cols and "fx_rate" in cols:
            conn.execute(
                text(
                    f"UPDATE {actual} SET fee_fx_rate = fx_rate "
                    "WHERE fee_fx_rate IS NULL OR ((fee IS NULL OR fee = 0) AND fee_currency = currency)"
                )
            )


def _backfill_billing_cycle() -> None:
    from sqlmodel import Session, select

    from backend.app.models import Asset
    from backend.app.services.billing import BILLING_CYCLES, sync_asset_cycle_fields

    with Session(engine) as session:
        changed = False
        for asset in session.exec(select(Asset)).all():
            before = (asset.billing_cycle, asset.cycle_months, asset.billing_start)
            if asset.billing_cycle not in BILLING_CYCLES:
                asset.billing_cycle = None
            sync_asset_cycle_fields(asset)
            after = (asset.billing_cycle, asset.cycle_months, asset.billing_start)
            if before != after:
                session.add(asset)
                changed = True
        if changed:
            session.commit()


def migrate() -> None:
    _add_column_if_missing("bill", "payment_id", "payment_id INTEGER")
    _add_column_if_missing("balancetxn", "payment_id", "payment_id INTEGER")
    _add_column_if_missing("payment", "pay_account_id", "pay_account_id INTEGER")
    ensure_payment_fee_columns()
    _add_column_if_missing("asset", "bandwidth", "bandwidth VARCHAR(200)")
    _add_column_if_missing("asset", "billing_cycle", "billing_cycle VARCHAR(16)")
    _add_column_if_missing("asset", "billing_start", "billing_start DATE")
    _add_column_if_missing("creditcard", "alias", "alias VARCHAR(100)")
    _add_column_if_missing("creditcard", "balance_updated_at", "balance_updated_at DATETIME")
    _add_column_if_missing(
        "cardaccount", "balance_mode", "balance_mode VARCHAR(16) NOT NULL DEFAULT 'card'"
    )
    _add_column_if_missing("cardaccount", "currency", "currency VARCHAR(8) NOT NULL DEFAULT 'USD'")
    _add_column_if_missing(
        "cardaccount", "balance", "balance NUMERIC(18, 4) NOT NULL DEFAULT 0"
    )
    _add_column_if_missing("cardaccount", "balance_updated_at", "balance_updated_at DATETIME")
    _backfill_billing_cycle()


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    migrate()


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
