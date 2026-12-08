from __future__ import annotations

import os
import sys
from pathlib import Path


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def runtime_root() -> Path:
    override = (os.environ.get("ASSET_BASE_DIR") or "").strip()
    if override:
        return Path(override)
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def bundle_root() -> Path:
    override = (os.environ.get("ASSET_BUNDLE_DIR") or "").strip()
    if override:
        return Path(override)
    if _is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


BASE_DIR = runtime_root()
DATA_DIR = Path(os.environ.get("ASSET_DATA_DIR") or (BASE_DIR / "data"))
DB_PATH = DATA_DIR / "app.db"
UPLOAD_DIR = DATA_DIR / "uploads"
PAYMENT_UPLOAD_DIR = UPLOAD_DIR / "payments"
PAY_ACCOUNT_UPLOAD_DIR = UPLOAD_DIR / "pay-accounts"
ALLOWED_RECEIPT_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".pdf"}
ALLOWED_ICON_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_RECEIPT_BYTES = 12 * 1024 * 1024
MAX_ICON_BYTES = 2 * 1024 * 1024
FRONTEND_DIST = Path(os.environ.get("ASSET_FRONTEND_DIST") or (bundle_root() / "frontend" / "dist"))
# 版本号的唯一 Python 来源：main.py 和 desktop.spec 都从这里取。
# package.json / tallyhold.iss 读不到 Python，由 test_version.py 锁住一致性。
APP_VERSION = "0.5.0"
HOST = "127.0.0.1"
PORT = 8000
DEFAULT_BASE_CURRENCY = "USD"
DEFAULT_RATES = {"USD": 1}
DEFAULT_REMIND_DAYS = 7
DEFAULT_FORECAST_HORIZON_DAYS = 30
DEFAULT_CARD_REMIND_DAYS = 7
CARDS_VAULT_PATH = DATA_DIR / "cards.enc"
