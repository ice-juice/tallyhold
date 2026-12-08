import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from backend.app.config import APP_VERSION, FRONTEND_DIST
from backend.app.db import engine, init_db
from backend.app.routers import (
    accounts,
    assets,
    bills,
    card_charges,
    card_subscriptions,
    cards,
    dashboard,
    excel,
    notify,
    pay_accounts,
    payments,
    providers,
    reports,
    settings,
)
from backend.app.seed import seed_if_empty
from backend.app.services.renewal import run_auto_renewals

logger = logging.getLogger(__name__)

app = FastAPI(title="TallyHold", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(providers.router)
app.include_router(accounts.router)
app.include_router(assets.router)
app.include_router(bills.router)
app.include_router(payments.router)
app.include_router(pay_accounts.router)
app.include_router(cards.router)
app.include_router(card_subscriptions.router)
app.include_router(card_charges.router)
app.include_router(reports.router)
app.include_router(dashboard.router)
app.include_router(settings.router)
app.include_router(excel.router)
app.include_router(notify.router)


@app.on_event("startup")
def on_startup() -> None:
    try:
        from backend.app.services.local_secrets import load_secrets

        load_secrets()
        logger.info("已加载本机加密通知配置")
    except Exception:
        logger.exception("加载本机加密配置失败，已忽略")
    init_db()
    with Session(engine) as session:
        seed_if_empty(session)
        run_auto_renewals(session)
        try:
            from backend.app.services.card_schedule import ensure_charges

            ensure_charges(session)
        except Exception:
            logger.exception("生成信用卡扣费计划失败，已忽略")
        try:
            from backend.app.services.notify import scan_notifications
            from backend.app.services.notify_scheduler import start_daily_scan

            scan_notifications(session)
            start_daily_scan()
        except Exception:
            logger.exception("启动提醒扫描失败，已忽略")


if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="static-assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api"):
            from fastapi import HTTPException

            raise HTTPException(404, "接口不存在")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
