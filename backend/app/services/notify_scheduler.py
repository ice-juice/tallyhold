"""进程内每日续费提醒扫描。启动已补跑当日后，本地 09:00 再扫一次。"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

_STOP = threading.Event()
_THREAD: threading.Thread | None = None
SCAN_HOUR = 9
SCAN_MINUTE = 0


def _seconds_until(hour: int, minute: int) -> float:
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return max(1.0, (target - now).total_seconds())


def _run_scan() -> None:
    from sqlmodel import Session

    from backend.app.db import engine
    from backend.app.services.notify import scan_notifications

    with Session(engine) as session:
        scan_notifications(session)


def _loop(hour: int, minute: int) -> None:
    while not _STOP.wait(_seconds_until(hour, minute)):
        try:
            _run_scan()
        except Exception:
            logger.exception("每日提醒扫描失败")


def start_daily_scan(*, hour: int = SCAN_HOUR, minute: int = SCAN_MINUTE) -> None:
    global _THREAD
    if _THREAD is not None and _THREAD.is_alive():
        return
    _STOP.clear()
    _THREAD = threading.Thread(
        target=_loop,
        args=(hour, minute),
        name="notify-daily-scan",
        daemon=True,
    )
    _THREAD.start()
    logger.info("已启动每日提醒扫描（本地 %02d:%02d）", hour, minute)
