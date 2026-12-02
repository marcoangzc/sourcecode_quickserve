"""Module 3 – Orders (FR-OR-01..04)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import device_id, require_role
from app.models.shared import Staff
from app.schemas.orders import ItemsIn, OrderIn, OrderOut, ReasonIn
from app.services import order_service, payment_service

router = APIRouter(tags=["orders"])
staff = require_role("Owner", "Cashier")
any_staff = require_role("Owner", "Cashier", "Kitchen")
kitchen = require_role("Owner", "Kitchen", "Cashier")   # Kitchen view is front of house too


# FR-OR-01 → "Order sent, waiting for staff confirmation"
@router.post("/api/public/orders", status_code=201)
def create(body: OrderIn, db: Session = Depends(get_db), device=Depends(device_id)):
    o = order_service.create(db, body, device)
    # ticket: lets this phone open the receipt of the payment that settles THIS order, even at the counter
    return {"message": "Order sent, waiting for staff confirmation", "order": o,
            "ticket": payment_service.order_ticket(o.order_id)}


# FR-OR-01/03 – customer status page (polled)
@router.get("/api/public/orders/{order_id}", response_model=OrderOut)
def public_status(order_id: int, table_token: str = Query(""), db: Session = Depends(get_db)):
    return order_service.public_get(db, order_id, table_token)


# Customer "Your orders": earlier and new orders of this sitting, and the one bill for them
@router.get("/api/public/table-orders")
def table_orders(table_token: str = Query(""), db: Session = Depends(get_db), device=Depends(device_id)):
    return payment_service.table_orders(db, table_token, device)


# Customer "My records": this phone's orders and receipts (X-Device-Id header, no login)
@router.get("/api/public/my-orders")
def my_orders(db: Session = Depends(get_db), device=Depends(device_id)):
    return payment_service.my_orders(db, device)


# FR-OR-02 – Pending / Confirmed / Served lists (polled)
@router.get("/api/orders", dependencies=[Depends(staff)])
def list_orders(status: str = "Pending", db: Session = Depends(get_db)):
    return order_service.list_by_status(db, status)


# FR-OR-02 – kitchen view
@router.get("/api/kitchen/orders", dependencies=[Depends(kitchen)])
def kitchen_orders(db: Session = Depends(get_db)):
    return order_service.kitchen(db)


# FR-OR-03
@router.post("/api/orders/{order_id}/confirm")
def confirm(order_id: int, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return order_service.confirm(db, order_id, me)


# FR-OR-03
@router.put("/api/orders/{order_id}/items", dependencies=[Depends(staff)])
def edit(order_id: int, body: ItemsIn, db: Session = Depends(get_db)):
    return order_service.edit(db, order_id, body)


# FR-OR-03
@router.post("/api/orders/{order_id}/reject", dependencies=[Depends(staff)])
def reject(order_id: int, body: ReasonIn, db: Session = Depends(get_db)):
    return order_service.reject(db, order_id, body.reason)


# FR-OR-03
@router.post("/api/orders/{order_id}/serve", dependencies=[Depends(any_staff)])
def serve(order_id: int, db: Session = Depends(get_db)):
    return order_service.serve(db, order_id)


# FR-OR-03 – undo within 8 s
@router.post("/api/orders/{order_id}/unserve", dependencies=[Depends(any_staff)])
def unserve(order_id: int, db: Session = Depends(get_db)):
    return order_service.unserve(db, order_id)


# FR-OR-04
@router.post("/api/orders/{order_id}/cancel")
def cancel(order_id: int, body: ReasonIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return order_service.cancel(db, order_id, body.reason, me)
