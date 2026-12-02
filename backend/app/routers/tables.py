"""Tables and QR codes (FR-TB-01..04), the live table grid (FR-TB-02), waiter calls (FR-TB-05)."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import device_id, require_role
from app.models.shared import Staff
from app.schemas.common import Message
from app.schemas.tables import PublicTable, TableBill, TableIn, TableOut
from app.services import table_service


class TokenIn(BaseModel):
    table_token: str = ""

router = APIRouter(tags=["tables"])
tables_qr = require_role("Owner", "Cashier")   # Tables & QR: owner and cashier
staff = require_role("Owner", "Cashier")


# FR-TB-02 – polled every 5 s
@router.get("/api/tables/status", dependencies=[Depends(staff)])
def table_status(db: Session = Depends(get_db)):
    return table_service.status_grid(db)


# FR-TB-01
@router.get("/api/tables", response_model=list[TableOut], dependencies=[Depends(tables_qr)])
def list_tables(db: Session = Depends(get_db)):
    return table_service.list_tables(db)


# FR-PY-01 – table detail: unpaid orders and the calculated bill
@router.get("/api/tables/{table_id}/bill", response_model=TableBill, dependencies=[Depends(staff)])
def table_bill(table_id: int, db: Session = Depends(get_db)):
    return table_service.bill(db, table_id)


# FR-TB-05 – customer taps Call waiter; 409 while a call is open
@router.post("/api/public/service-requests")
def call_waiter(body: TokenIn, db: Session = Depends(get_db)):
    return table_service.call_waiter(db, body.table_token)


# FR-TB-05 – is a call open? (keeps the button disabled on every table page)
@router.get("/api/public/service-requests")
def call_status(table_token: str = Query(""), db: Session = Depends(get_db)):
    return table_service.call_status(db, table_token)


# FR-TB-05 – staff tap Done
@router.post("/api/service-requests/{request_id}/done")
def call_done(request_id: int, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return table_service.call_done(db, request_id, me)


# FR-TB-01
@router.post("/api/tables", response_model=TableOut, status_code=201, dependencies=[Depends(tables_qr)])
def create_table(body: TableIn, db: Session = Depends(get_db)):
    return table_service.create(db, body)


# FR-TB-03
@router.patch("/api/tables/{table_id}", response_model=TableOut, dependencies=[Depends(tables_qr)])
def update_table(table_id: int, body: TableIn, db: Session = Depends(get_db)):
    return table_service.update(db, table_id, body)


# FR-TB-04
@router.delete("/api/tables/{table_id}", response_model=Message, dependencies=[Depends(tables_qr)])
def remove_table(table_id: int, db: Session = Depends(get_db)):
    table_service.remove(db, table_id)
    return Message(message="Table removed")


# Customer: which table does this QR belong to? 410 "This QR code has expired" for an old token.
# #39: an old (expired) table link: why it stopped working, and this phone's receipt for that sitting
@router.get("/api/public/qr-status")
def qr_status(table_token: str = Query(""), device=Depends(device_id), db: Session = Depends(get_db)):
    return table_service.qr_status(db, table_token, device)


@router.get("/api/public/table", response_model=PublicTable)
def public_table(table_token: str = Query(""), db: Session = Depends(get_db)):
    t = table_service.by_token(db, table_token)
    return PublicTable(table_id=t.table_id, label=t.label)
