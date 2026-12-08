from datetime import date

from fastapi import APIRouter, Depends
from sqlmodel import Session

from backend.app.db import get_session
from backend.app.services.reports import accrual_report, cash_report, reconcile_report

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _ym(year: int | None, month: int | None) -> tuple[int, int]:
    today = date.today()
    return year or today.year, month or today.month


@router.get("/cash")
def cash(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return cash_report(session, y, m)


@router.get("/accrual")
def accrual(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return accrual_report(session, y, m)


@router.get("/reconcile")
def reconcile(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return reconcile_report(session, y, m)
