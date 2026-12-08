from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlmodel import Session

from backend.app.db import get_session

from backend.app.services.excel_io import (
    build_template,
    export_accrual_report,
    export_assets,
    export_bills,
    export_card_charges,
    export_cash_report,
    export_reconcile_report,
    export_txns,
    import_workbook,
    preview_workbook,
)

router = APIRouter(prefix="/api/excel", tags=["excel"])


def _xlsx(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/template")
def template():
    return _xlsx(build_template(), "asset-import-template.xlsx")


@router.post("/preview")
async def preview(file: UploadFile = File(...), session: Session = Depends(get_session)):
    content = await file.read()
    if not content:
        raise HTTPException(400, "空文件")
    return preview_workbook(session, content)


@router.post("/import")
async def do_import(
    file: UploadFile = File(...),
    mode: str = Query("skip"),
    session: Session = Depends(get_session),
):
    if mode not in ("skip", "update"):
        raise HTTPException(400, "mode 只能是 skip 或 update")
    content = await file.read()
    return import_workbook(session, content, mode=mode)


@router.get("/export/assets")
def exp_assets(session: Session = Depends(get_session)):
    return _xlsx(export_assets(session), "assets.xlsx")


@router.get("/export/bills")
def exp_bills(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    return _xlsx(export_bills(session, year, month), "bills.xlsx")


@router.get("/export/card-charges")
def exp_card_charges(
    date_from: date | None = None,
    date_to: date | None = None,
    card_id: int | None = None,
    session: Session = Depends(get_session),
):
    content = export_card_charges(
        session, date_from=date_from, date_to=date_to, card_id=card_id
    )
    return _xlsx(content, "card-charges.xlsx")


@router.get("/export/txns")
def exp_txns(session: Session = Depends(get_session)):
    return _xlsx(export_txns(session), "txns.xlsx")


def _ym(year: int | None, month: int | None) -> tuple[int, int]:
    today = date.today()
    return year or today.year, month or today.month


@router.get("/export/cash")
def exp_cash(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return _xlsx(export_cash_report(session, y, m), f"cash-{y:04d}-{m:02d}.xlsx")


@router.get("/export/accrual")
def exp_accrual(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return _xlsx(export_accrual_report(session, y, m), f"accrual-{y:04d}-{m:02d}.xlsx")


@router.get("/export/reconcile")
def exp_reconcile(year: int | None = None, month: int | None = None, session: Session = Depends(get_session)):
    y, m = _ym(year, month)
    return _xlsx(export_reconcile_report(session, y, m), f"reconcile-{y:04d}-{m:02d}.xlsx")
