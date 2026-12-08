from fastapi import APIRouter, Depends
from sqlmodel import Session

from backend.app.db import get_session
from backend.app.schemas import SettingsIn
from backend.app.services.settings_svc import read_settings, write_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(session: Session = Depends(get_session)):
    return read_settings(session)


@router.put("")
def put_settings(payload: SettingsIn, session: Session = Depends(get_session)):
    return write_settings(session, payload)
