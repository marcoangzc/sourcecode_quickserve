"""FR-TB-01..04 tables and QR codes, FR-TB-02 live table grid, FR-TB-05 waiter calls."""
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from app.core import clock
from app.core.money import fmt
from app.core.config import get_config
from app.core.errors import Conflict, Expired, NotFound
from app.core.security import new_token
from app.models.shared import Staff
from app.models.tables import DiningTable, OldQr, ServiceRequest
from app.repositories import order_repo, staff_repo, table_repo
from app.schemas.tables import BillLine, BillOrder, TableBill, TableIn, TableOut, TableStatus
from app.services import billing

EXPIRED_QR = "This QR code has expired"
WAITER_COMING = "Waiter is coming"


def qr_link(token: str) -> str:
    return f"{get_config().public_app_url.rstrip('/')}/t/{token}"


def to_out(t: DiningTable, live: str | None = None) -> TableOut:
    out = TableOut.model_validate(t)
    out.qr_link = qr_link(t.qr_token)
    out.live_status = live
    return out


def live_status_of(db: Session, table_id: int) -> str | None:
    return next((x.status for a in status_grid(db)["areas"] for x in a["tables"] if x.table_id == table_id), None)


def list_tables(db: Session) -> list[TableOut]:
    live = {s.table_id: s.status for a in status_grid(db)["areas"] for s in a["tables"]}
    return [to_out(t, live.get(t.table_id)) for t in table_repo.list_active(db)]


def get(db: Session, table_id: int) -> DiningTable:
    t = table_repo.get(db, table_id)
    if t is None or t.status != "Active":
        raise NotFound("Table not found.")
    return t


def by_token(db: Session, token: str | None, lock: bool = False) -> DiningTable:
    """Customer links: an old (replaced) token gets 410 "This QR code has expired" (NFR-10)."""
    t = table_repo.by_token(db, (token or "").strip().lower()) if token else None
    if t is None or t.status != "Active":
        raise Expired(EXPIRED_QR)
    if lock:
        t = table_repo.get(db, t.table_id, lock=True)
    return t


def _check_label(db: Session, label: str, table_id: int | None = None) -> None:
    other = table_repo.by_label(db, label)
    if other and other.table_id != table_id:
        msg = (f"{other.label} already exists. Choose another number." if other.status == "Active"
               else f"{other.label} was used by a removed table. Choose another number.")
        raise Conflict(msg, {"label": msg})


COUNTER_MINUTES = 30          # "pay at the counter" signal lasts this long unless the table pays first


def _new_qr(t: DiningTable, reason: str = "Replaced", txn_id: int | None = None) -> None:
    db = object_session(t)
    if t.qr_token and db is not None:          # keep the old token so its link can say why it stopped (#39)
        db.add(OldQr(token=t.qr_token, table_id=t.table_id, reason=reason, txn_id=txn_id, retired_at=clock.now()))
    t.qr_token = new_token()
    t.qr_replaced_at = clock.now()
    t.pay_at_counter_since = None              # a new sitting: nobody is waiting at the counter
    t.pay_at_counter_phone = t.pay_at_counter_voucher = t.pay_at_counter_join = None


def at_counter_minutes(since, now) -> int | None:
    """Minutes since the customer chose "Pay at the counter", or None if not (or no longer) waiting."""
    if since is None:
        return None
    m = max(0, int((now - since).total_seconds() // 60))
    return m if m < COUNTER_MINUTES else None


# FR-TB-01
def create(db: Session, data: TableIn) -> TableOut:
    _check_label(db, data.label)
    t = DiningTable(label=data.label, capacity=data.capacity, area=data.area, status="Active")
    _new_qr(t)
    table_repo.add(db, t)
    db.commit()
    return to_out(t)


# FR-TB-03 – editing issues a new token, so the old printed QR stops working.
# Saving with nothing changed keeps the token: customers mid-order are not cut off (#46).
def update(db: Session, table_id: int, data: TableIn) -> TableOut:
    t = get(db, table_id)
    _check_label(db, data.label, table_id)
    if (t.label, t.capacity, t.area) != (data.label, data.capacity, data.area):
        t.label, t.capacity, t.area = data.label, data.capacity, data.area
        _new_qr(t)
    db.commit()
    return to_out(t, live_status_of(db, table_id))


# FR-TB-04 – soft delete only
def remove(db: Session, table_id: int) -> None:
    t = table_repo.get(db, table_id, lock=True)      # lock: a second DELETE waits, then gets 404 (#14)
    if t is None or t.status != "Active":
        raise NotFound("Table not found.")
    order_id = table_repo.active_order_id(db, table_id)
    if order_id:
        raise Conflict(f"{t.label} has an unpaid order", order_id=order_id,
                       hint=f"Order #{order_id} is still open. Close it first.")
    t.status = "Removed"
    db.commit()


def new_token_after_payment(t: DiningTable, txn_id: int | None = None) -> None:
    """Called inside record_payment's DB transaction (FR-PY-01, NFR-10)."""
    _new_qr(t, "Paid", txn_id)


# #39: why an old table link stopped working, and this phone's receipt if it ordered on that sitting
def qr_status(db: Session, table_token: str, device) -> dict:
    tok = (table_token or "").strip().lower()
    t = table_repo.by_token(db, tok) if tok else None
    if t is not None:
        return {"reason": "Current" if t.status == "Active" else "Removed", "table_label": t.label, "receipt_token": None}
    old = db.get(OldQr, tok) if len(tok) == 32 else None
    if old is None:
        return {"reason": "Unknown", "table_label": None, "receipt_token": None}
    table = db.get(DiningTable, old.table_id)
    receipt = None
    if old.txn_id and device:
        receipt = db.execute(text("""select t.receipt_token from transaction t
             where t.txn_id = :x and exists (select 1 from orders o where o.txn_id = t.txn_id and o.device_id = :d)"""),
            {"x": old.txn_id, "d": device}).scalar()
    return {"reason": "Removed" if table.status != "Active" else old.reason, "table_label": table.label,
            "receipt_token": receipt}


# FR-TB-02 – computed status: Free / Waiting for food (minutes) / Awaiting payment (amount)
def status_grid(db: Session) -> dict:
    s = staff_repo.get_settings(db)
    subtotals = table_repo.unpaid_subtotals(db)
    now = clock.now()
    tables: list[TableStatus] = []
    for r in table_repo.status_rows(db):
        ts = TableStatus(table_id=r["table_id"], label=r["label"], capacity=r["capacity"], area=r["area"],
                         status="Free", pending_orders=r["pending_orders"],
                         open_call_id=r["open_call_id"], open_call_at=r["open_call_at"])
        counter = at_counter_minutes(r["pay_at_counter_since"], now) if r["billable_orders"] else None
        if counter is not None:                  # the customer is coming to pay (issue #26) – wins over cooking
            ts.status, ts.at_counter, ts.at_counter_minutes = "Awaiting payment", True, counter
        elif r["cooking_orders"]:
            ts.status = "Waiting for food"
            ts.minutes_waiting = max(0, int((now - r["waiting_since"]).total_seconds() // 60))
            ts.to_confirm = r["pending_orders"] == r["cooking_orders"]   # nothing in the kitchen yet
        elif r["billable_orders"]:
            ts.status = "Awaiting payment"
        if r["billable_orders"]:              # what the table pays: rounded to 5 sen like every bill (API.md §13)
            bt = billing.calculate(subtotals.get(r["table_id"], 0), s.service_charge_rate, s.sst_rate).total
            ts.amount = bt + billing.rounding_for(bt)
            if counter is not None:              # the customer's voucher / member phone / joining fee too
                ts.amount = counter_amount(db, r["table_id"])
        tables.append(ts)
    areas: dict[str, list] = {}
    for t in tables:
        areas.setdefault(t.area, []).append(t)
    calls = sorted((t for t in tables if t.open_call_id), key=lambda t: t.open_call_at)
    counter = sorted((t for t in tables if t.at_counter), key=lambda t: -(t.at_counter_minutes or 0))
    return {"areas": [{"area": a, "tables": ts} for a, ts in areas.items()],
            "counts": {k: sum(1 for t in tables if t.status == k)
                       for k in ("Free", "Waiting for food", "Awaiting payment")},
            "total": len(tables),
            "open": sum(1 for t in tables if t.status != "Free"),
            "open_calls": [{"request_id": t.open_call_id, "table_id": t.table_id, "label": t.label, "area": t.area,
                            "minutes_ago": max(0, int((now - t.open_call_at).total_seconds() // 60))} for t in calls],
            "counter_requests": [{"table_id": t.table_id, "label": t.label, "area": t.area, "amount": fmt(t.amount),
                                  "minutes_ago": t.at_counter_minutes} for t in counter]}


def counter_amount(db: Session, table_id: int):
    """Amount for a table waiting at the counter: the bill with what the customer entered on the Pay page."""
    from app.services import payment_service                 # (payment_service imports this module)
    t = db.get(DiningTable, table_id)
    q = payment_service.quote(db, t, t.pay_at_counter_voucher, t.pay_at_counter_phone, join_name=t.pay_at_counter_join)
    return q["_total"]


def counter_requests(db: Session) -> list[dict]:
    """Tables whose customer chose "Pay at the counter" (issue #26), longest waiting first.
    Shared by the table grid, Home and the Orders list so each page needs only its own poll."""
    return status_grid(db)["counter_requests"]


# FR-PY-01 – the table's unpaid orders and the calculated bill (no voucher)
def bill(db: Session, table_id: int) -> TableBill:
    t = get(db, table_id)
    s = staff_repo.get_settings(db)
    orders = [o for o in order_repo.for_table(db, table_id) if o.status in ("Pending", "Confirmed", "Served")]
    billable = [o for o in orders if o.status in ("Confirmed", "Served")]
    b = billing.calculate(sum((o.subtotal for o in billable), 0), s.service_charge_rate, s.sst_rate)
    grid = next((x for a in status_grid(db)["areas"] for x in a["tables"] if x.table_id == table_id), None)
    extra = {}
    if grid and grid.at_counter and billable and (t.pay_at_counter_voucher or t.pay_at_counter_phone):
        from app.services import payment_service                 # (payment_service imports this module)
        q = payment_service.quote(db, t, t.pay_at_counter_voucher, t.pay_at_counter_phone, join_name=t.pay_at_counter_join)
        b = q["_bill"]
        extra = {"discount": b.discount, "voucher_code": q["voucher"] and q["voucher"]["code"],
                 "membership_fee": q["_fee"], "member_phone": t.pay_at_counter_phone,
                 "bill_total": b.total + q["_fee"], "rounding": q["_rounding"], "total": q["_total"]}
    base = {"bill_total": b.total, "rounding": billing.rounding_for(b.total),
            "total": b.total + billing.rounding_for(b.total)}
    return TableBill(
        **{**base, **extra},
        table_id=t.table_id, label=t.label, area=t.area, status=grid.status if grid else "Free",
        open_call_id=grid.open_call_id if grid else None,
        orders=[BillOrder(order_id=o.order_id, status=o.status, payment_method=o.payment_method,
                          created_at=o.created_at, confirmed_at=o.confirmed_at,
                          lines=[BillLine(item_id=i.item_id, name=i.dish.name, quantity=i.quantity, unit_price=i.unit_price,
                                          line_total=i.unit_price * i.quantity, note=i.note, is_reward=i.is_reward)
                                 for i in o.items]) for o in orders],
        subtotal=b.subtotal, service_charge_rate=s.service_charge_rate, sst_rate=s.sst_rate,
        service_charge=b.service_charge, sst=b.sst)


# ---------------------------------------------------------------- waiter calls (FR-TB-05)
def open_call(db: Session, table_id: int) -> ServiceRequest | None:
    from sqlalchemy import select
    return db.scalar(select(ServiceRequest).where(ServiceRequest.table_id == table_id, ServiceRequest.status == "Open"))


# FR-TB-05 – only one open call per table; the button stays disabled until Done
def call_waiter(db: Session, table_token: str) -> dict:
    t = by_token(db, table_token)
    if open_call(db, t.table_id):
        raise Conflict("A waiter is already coming.")
    db.add(ServiceRequest(table_id=t.table_id, status="Open", created_at=clock.now()))
    try:
        db.commit()
    except IntegrityError:                       # two taps at the same moment: the unique index stops one
        db.rollback()
        raise Conflict("A waiter is already coming.")
    return {"message": WAITER_COMING, "open": True}


def call_status(db: Session, table_token: str) -> dict:
    t = by_token(db, table_token)
    c = open_call(db, t.table_id)
    if c is None:
        return {"open": False}
    return {"open": True, "minutes_ago": max(0, int((clock.now() - c.created_at).total_seconds() // 60))}


# FR-TB-05
def call_done(db: Session, request_id: int, staff: Staff) -> dict:
    r = db.get(ServiceRequest, request_id)
    if r is None:
        raise NotFound("Waiter call not found.")
    if r.status == "Open":
        r.status, r.done_by, r.done_at = "Done", staff.staff_id, clock.now()
        db.commit()
    return {"message": "Done"}
