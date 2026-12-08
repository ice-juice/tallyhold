from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from backend.app.db import get_session
from backend.app.schemas import AutostartIn, SettingsIn
from backend.app.services import autostart
from backend.app.services.settings_svc import read_settings, write_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(session: Session = Depends(get_session)):
    return read_settings(session)


@router.put("")
def put_settings(payload: SettingsIn, session: Session = Depends(get_session)):
    return write_settings(session, payload)


# 开机自启动不入库：状态直接读注册表，避免和系统实际状态漂移。
@router.get("/autostart")
def get_autostart():
    return autostart.status()


@router.put("/autostart")
def put_autostart(payload: AutostartIn):
    try:
        return autostart.set_enabled(payload.enabled)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
