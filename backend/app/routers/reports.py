"""Module 5 – Transactions, refunds and reports (FR-PY-02, FR-PY-03). Owner only."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.services import report_service as rs

router = APIRouter(tags=["reports"])
owner = require_role("Owner")


# FR-PY-02 – history; voided rows included, never hidden
@router.get("/api/transactions", dependencies=[Depends(owner)])
def history(frm: date | None = Query(None, alias="from"), to: date | None = None, method: str | None = None,
            status: str | None = None, db: Session = Depends(get_db)):
    return rs.history(db, frm, to, method, status)


# FR-PY-03 → "Refund recorded"
@router.post("/api/transactions/{txn_id}/refund")
def refund(txn_id: int, body: rs.RefundIn, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return rs.refund(db, txn_id, body, me)


# FR-PY-02 – daily sales; empty range → {empty: true}
@router.get("/api/reports/daily-sales", dependencies=[Depends(owner)])
def daily_sales(frm: date | None = Query(None, alias="from"), to: date | None = None, method: str | None = None,
                db: Session = Depends(get_db)):
    return rs.daily_sales(db, frm, to, method)


@router.get("/api/reports/analytics", dependencies=[Depends(owner)])
def analytics(mode: str = Query("week"), offset: int = Query(0), method: str | None = None,
              db: Session = Depends(get_db)):
    return rs.analytics(db, mode, offset, method)
