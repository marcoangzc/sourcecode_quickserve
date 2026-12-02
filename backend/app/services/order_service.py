"""Module 3 – Orders (Clement Ho Jun Hao). FR-OR-01..04.

Pending ──confirm (stock deducted)──▶ Confirmed ──serve──▶ Served (undo within 8 s)
   │ edit (stays Pending) / reject(reason)            └─ cancel(reason, stock restored)
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.core.money import qty
from app.models.menu import MenuItem
from app.models.orders import Order, OrderItem
from app.models.shared import Staff
from app.repositories import menu_repo, order_repo, staff_repo
from app.schemas.orders import ItemsIn, LineIn, LineOut, OrderIn, OrderOut
from app.services import billing, inventory_service, table_service
from app.services.inventory_service import InsufficientStock

UNDO_SECONDS = 8
LATE_MINUTES = 10


def _minutes(since) -> int:
    return max(0, int((clock.now() - since).total_seconds() // 60))


def _bill_total(db: Session, subtotal):
    s = staff_repo.get_settings(db)
    return billing.calculate(subtotal, s.service_charge_rate, s.sst_rate).total


def _parse_was(note: str | None) -> dict[int, int]:
    """edit_note keeps the quantities before staff edited: "12:2;15:1"."""
    out = {}
    for part in (note or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            if k.isdigit() and v.isdigit():
                out[int(k)] = int(v)
    return out


def to_out(db: Session, o: Order) -> OrderOut:
    was = _parse_was(o.edit_note)
    lines = []
    for i in o.items:
        w = was.get(i.item_id, 0 if was and not i.is_reward else None)   # added by staff → was 0 (#48)
        lines.append(LineOut(item_id=i.item_id, name=i.dish.name, quantity=i.quantity, unit_price=i.unit_price,
                             line_total=i.unit_price * i.quantity, note=i.note, is_reward=i.is_reward,
                             was_quantity=w if was and w is not None and w != i.quantity else None,
                             was_total=i.unit_price * w if was and w is not None and w != i.quantity else None))
    removed = []
    if was:
        now_ids = {i.item_id for i in o.items}
        for item_id, q in was.items():
            if item_id not in now_ids:
                m = db.get(MenuItem, item_id)
                if m:
                    removed.append(LineOut(item_id=item_id, name=m.name, quantity=0, unit_price=m.price, line_total=0,
                                           note=None, is_reward=False, was_quantity=q, was_total=m.price * q))
    sub = o.subtotal
    was_sub = None
    if was:
        price = {l.item_id: l.unit_price for l in lines}
        price.update({r.item_id: r.unit_price for r in removed})
        was_sub = sum((price[k] * q for k, q in was.items() if k in price), 0)
    confirmer = menu_repo.staff_name(db, o.confirmed_by)
    return OrderOut(order_id=o.order_id, table_id=o.table_id, table_label=o.table.label, area=o.table.area,
                    status=o.status, payment_method=o.payment_method, reason=o.reason, created_at=o.created_at,
                    confirmed_at=o.confirmed_at, confirmed_by=confirmer, served_at=o.served_at,
                    minutes=_minutes(o.created_at), lines=lines, removed=removed, subtotal=sub,
                    total=_bill_total(db, sub), was_total=_bill_total(db, was_sub) if was_sub is not None else None,
                    is_reward=o.is_reward, changed=bool(was))


def _get(db: Session, order_id: int, lock: bool = False) -> Order:
    o = order_repo.get(db, order_id, lock=lock)
    if o is None:
        raise NotFound("Order not found.")
    return o


def _lines(db: Session, lines: list[LineIn], allow_sold_out: bool = False) -> list[OrderItem]:
    """Merge repeated dishes, check each dish is on the menu and not sold out, copy the price."""
    merged: dict[int, LineIn] = {}
    for l in lines:
        if l.item_id in merged:
            m = merged[l.item_id]
            notes = "; ".join(x for x in (m.note, l.note) if x)
            merged[l.item_id] = LineIn(item_id=l.item_id, quantity=min(20, m.quantity + l.quantity), note=notes[:100] or None)
        else:
            merged[l.item_id] = l
    out = []
    for l in merged.values():
        m = db.get(MenuItem, l.item_id)
        if m is None or m.status != "Active":
            raise Conflict("A dish in your order is no longer on the menu. Remove it and try again.")
        if not m.is_available and not allow_sold_out:
            raise Conflict(f"{m.name} is sold out today. Remove it to send your order.")
        out.append(OrderItem(item_id=m.item_id, quantity=l.quantity, unit_price=m.price, note=l.note, is_reward=False))
    return out


# FR-OR-01 – customer sends an order from the table QR; it waits for staff (Pending)
def create(db: Session, data: OrderIn, device=None) -> OrderOut:
    t = table_service.by_token(db, data.table_token)
    o = Order(table_id=t.table_id, status="Pending", payment_method=data.payment_method, created_at=clock.now(),
              device_id=device)
    o.items = _lines(db, data.items)
    order_repo.add(db, o)
    db.commit()
    db.refresh(o)
    return to_out(db, o)


# FR-OR-01/03 – customer status page (polled)
def public_get(db: Session, order_id: int, table_token: str) -> OrderOut:
    t = table_service.by_token(db, table_token)
    o = order_repo.get(db, order_id)
    if o is None or o.table_id != t.table_id:
        raise NotFound("Order not found.")
    return to_out(db, o)


# FR-OR-02
def list_by_status(db: Session, status: str) -> dict:
    if status not in ("Pending", "Confirmed", "Served"):
        raise ValidationFailed({"status": "Choose Pending, Confirmed or Served."})
    if status == "Confirmed":         # board: the Confirmed tab also shows served orders that are not paid yet
        rows = order_repo.by_status(db, "Confirmed") + [o for o in order_repo.by_status(db, "Served") if o.txn_id is None]
    elif status == "Served":
        rows = order_repo.by_status(db, "Served", since=clock.now() - timedelta(hours=12))
    else:
        rows = order_repo.by_status(db, status)
    counts = {s: len(order_repo.by_status(db, s)) for s in ("Pending", "Confirmed")}
    return {"orders": [to_out(db, o) for o in rows], "new_pending_count": counts["Pending"],
            "pending_count": counts["Pending"], "confirmed_count": counts["Confirmed"],
            "counter_requests": table_service.counter_requests(db)}       # issue #26: banner without a second poll


# FR-OR-02 – kitchen: Confirmed only, oldest first, amber after 10 min
def kitchen(db: Session) -> dict:
    rows = [to_out(db, o) for o in order_repo.by_status(db, "Confirmed")]
    rows.sort(key=lambda o: o.confirmed_at or o.created_at)
    return {"orders": rows, "late_minutes": LATE_MINUTES}


def _pending(o: Order) -> None:
    if o.status != "Pending":
        raise Conflict(f"Order #{o.order_id} is already {o.status.lower()}.")


# FR-OR-03 – confirm: deducts stock by recipe in the same DB transaction (FR-IN-05)
def confirm(db: Session, order_id: int, staff: Staff) -> dict:
    o = _get(db, order_id, lock=True)
    _pending(o)
    try:
        low = inventory_service.deduct_for_order(db, o, staff.staff_id)
    except InsufficientStock as e:
        db.rollback()
        raise Conflict(e.message, hint=e.hint, short=e.names)
    o.status, o.confirmed_by, o.confirmed_at = "Confirmed", staff.staff_id, clock.now()
    db.commit()
    return {"message": "Order confirmed", "order": to_out(db, o),
            "low_stock": [{"name": i.name, "current_stock": qty(i.current_stock), "unit": i.unit} for i in low]}


# FR-OR-03 – edit a Pending order: replaces the items, stays Pending; the customer sees what changed
def edit(db: Session, order_id: int, data: ItemsIn) -> dict:
    o = _get(db, order_id, lock=True)
    _pending(o)
    before = _parse_was(o.edit_note) or {i.item_id: i.quantity for i in o.items}
    old_notes = {i.item_id: i.note for i in o.items}
    new_items = _lines(db, data.items, allow_sold_out=True)
    for n in new_items:
        if n.note is None:
            n.note = old_notes.get(n.item_id)
    o.items.clear()
    db.flush()
    o.items = new_items
    now = {i.item_id: i.quantity for i in new_items}
    # back to what the customer sent: nothing to show as changed (#10)
    o.edit_note = None if now == before else ";".join(f"{k}:{v}" for k, v in before.items())[:200]
    db.commit()
    db.refresh(o)
    return {"message": "Order updated", "order": to_out(db, o)}


# FR-OR-03 – reject a Pending order with a reason shown word for word to the customer
def reject(db: Session, order_id: int, reason: str) -> dict:
    o = _get(db, order_id, lock=True)
    _pending(o)
    o.status, o.reason = "Rejected", reason
    db.commit()
    return {"message": "Order rejected"}


# FR-OR-03 – Confirmed → Served (Kitchen, Cashier, Owner)
def serve(db: Session, order_id: int) -> dict:
    o = _get(db, order_id, lock=True)
    if o.status != "Confirmed":
        raise Conflict(f"Order #{o.order_id} is {o.status.lower()}, not waiting in the kitchen.")
    o.status, o.served_at = "Served", clock.now()
    db.commit()
    return {"message": f"{o.table.label} marked served", "undo_seconds": UNDO_SECONDS}


# FR-OR-03 – Undo within 8 s of serve
def unserve(db: Session, order_id: int) -> dict:
    o = _get(db, order_id, lock=True)
    if o.status != "Served" or o.served_at is None:
        raise Conflict("This order is not served.")
    if o.txn_id is not None:                          # #58: say why, not "too late"
        raise Conflict(f"Order #{o.order_id} is already paid, so it can't go back to the kitchen.")
    if (clock.now() - o.served_at).total_seconds() > UNDO_SECONDS:
        raise Conflict("Undo is only possible for 8 seconds after marking served.")
    o.status, o.served_at = "Confirmed", None
    db.commit()
    return {"message": "Back in the kitchen"}


# FR-OR-04 – cancel a Confirmed, unpaid order; stock goes back
def cancel(db: Session, order_id: int, reason: str, staff: Staff) -> dict:
    o = _get(db, order_id, lock=True)
    if o.status == "Served":
        raise Conflict("Order already served", hint=f"Served at {o.served_at.astimezone(clock.MY_TZ).strftime('%-I:%M %p').lower()}.")
    if o.txn_id is not None:
        raise Conflict("Order already paid", hint="Refunds are done by the owner in Transactions.")
    if o.status != "Confirmed":
        raise Conflict(f"Order #{o.order_id} is {o.status.lower()}; only confirmed orders can be cancelled.")
    restored = inventory_service.restore_for_order(db, o, staff.staff_id)
    o.status, o.reason = "Cancelled", reason
    db.commit()
    lines = [{"name": i.name, "quantity": qty(q), "unit": i.unit} for i, q in sorted(restored, key=lambda x: -x[1])]
    return {"message": f"Order #{o.order_id} cancelled", "restored": lines}


def staff_may_serve(staff: Staff) -> None:
    if staff.role not in ("Owner", "Cashier", "Kitchen"):
        raise NotAllowed("Not available for this account")
