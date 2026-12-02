"""Module 5 – Payment and transaction (Ang Zi Chen). FR-PY-01, FR-PY-04.

record_payment runs in ONE database transaction: create the transaction → link all
the table's unpaid orders → earn points → replace the table's QR token.
"""
import hashlib
import json
from datetime import datetime
from decimal import Decimal

import jwt
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_config
from app.core.errors import AppError, Conflict, Expired, NotAllowed, NotFound, ValidationFailed
from app.core.money import fmt, r2
from app.core.security import new_token, verify_password
from app.models.membership import Member, Voucher
from app.models.orders import Order
from app.models.payment import Transaction
from app.models.shared import Staff
from app.models.tables import DiningTable
from app.repositories import menu_repo, order_repo, staff_repo
from app.services import billing, member_service, table_service, voucher_service
from app.services.payment_gateway import (ONLINE_METHODS, GatewayRefused, SandboxGateway, channel_to_method,
                                         gateway_info, get_gateway)
from app.schemas.membership import PHONE_MSG, PHONE_RE, clean_phone

METHOD_TEXT = {"Card": "Card", "EWallet": "E-wallet", "OnlineBanking": "Online banking", "Cash": "Cash"}


def _online_method(actual: str | None, chosen: str | None) -> str:
    """What the gateway says the customer used; else what they picked on our page (old clients); else Card."""
    for m in (actual, chosen):
        if m in ONLINE_METHODS:
            return m
    return "Card"


# ---------------------------------------------------------------- receipt numbers: R-20261117-0042
def receipt_no_map(db: Session, txn_ids: list[int]) -> dict[int, str]:
    if not txn_ids:
        return {}
    # numbered within each day; only the days of the asked transactions are read (not the whole table)
    rows = db.execute(text("""
        select txn_id, to_char(paid_at at time zone 'Asia/Kuala_Lumpur', 'YYYYMMDD') as d,
               row_number() over (partition by (paid_at at time zone 'Asia/Kuala_Lumpur')::date order by paid_at, txn_id) as n
          from transaction
         where (paid_at at time zone 'Asia/Kuala_Lumpur')::date in
               (select distinct (paid_at at time zone 'Asia/Kuala_Lumpur')::date from transaction where txn_id = any(:ids))"""),
        {"ids": list(txn_ids)}).all()
    want = set(txn_ids)
    return {r.txn_id: f"R-{r.d}-{r.n:04d}" for r in rows if r.txn_id in want}


def receipt_no(db: Session, txn_id: int) -> str:
    return receipt_no_map(db, [txn_id]).get(txn_id, "")


# ---------------------------------------------------------------- the bill (FR-PY-01)
def _lines(orders: list[Order]) -> list[dict]:
    merged: dict[tuple, dict] = {}
    for o in orders:
        for i in o.items:
            k = (i.item_id, i.is_reward, i.unit_price)
            if k in merged:
                merged[k]["quantity"] += i.quantity
                merged[k]["line_total"] += i.unit_price * i.quantity
            else:
                merged[k] = {"item_id": i.item_id, "name": i.dish.name, "quantity": i.quantity, "is_reward": i.is_reward,
                             "unit_price": i.unit_price, "line_total": i.unit_price * i.quantity}
    return [{**v, "unit_price": fmt(v["unit_price"]), "line_total": fmt(v["line_total"])} for v in merged.values()]


def _earning_spend(orders: list[Order]) -> Decimal:
    """Price of the dishes that earn points (owner's "Earns points" switch); reward dishes never do."""
    return sum((i.unit_price * i.quantity for o in orders for i in o.items
                if not i.is_reward and getattr(i.dish, "earns_points", True)), Decimal("0.00"))


def quote(db: Session, t: DiningTable, voucher_code: str | None, member_phone: str | None, strict: bool = False,
          orders: list[Order] | None = None, join_name: str | None = None) -> dict:
    """The table's bill. Bad voucher / phone → message in `errors` and the bill unchanged
    (strict=True raises instead, used when recording the payment).
    join_name: the phone is not a member yet and the customer joins now (membership fee added)."""
    s = staff_repo.get_settings(db)
    orders = orders if orders is not None else order_repo.unpaid_billable(db, t.table_id)
    subtotal = sum((o.subtotal for o in orders), Decimal("0.00"))
    errors: dict[str, str] = {}
    member = voucher = join = None
    can_join = False
    if member_phone and member_phone.strip():
        phone = clean_phone(member_phone)
        if not PHONE_RE.match(phone):
            errors["member_phone"] = PHONE_MSG
        else:
            member = member_service.by_phone(db, phone)
            if member_service.join_undone(db, member):  # D57: joined in a voided payment → not a member
                member = None
            if member is None and join_name and join_name.strip():
                join = {"name": join_name.strip()[:80], "phone": phone}
            elif member is None:
                can_join = True
                errors["member_phone"] = "No member with this number. Check it, join now, or pay without points."
            elif member.status != "Active":
                errors["member_phone"] = f"{member.name}'s membership is inactive."
                member = None
    if voucher_code and voucher_code.strip():
        try:
            voucher = voucher_service.check(db, voucher_code, subtotal, member, joining=join is not None)
        except ValidationFailed as e:
            errors.update(e.fields)
    if strict and errors:
        raise ValidationFailed(errors)
    disc = billing.discount_for(subtotal, voucher.discount_type, voucher.value) if voucher else Decimal("0.00")
    b = billing.calculate(subtotal, s.service_charge_rate, s.sst_rate, disc)
    fee = r2(s.membership_fee or 0) if join else Decimal("0.00")
    # points: share of the amount paid that is for dishes that earn points (all dishes → the whole bill)
    earn = _earning_spend(orders)
    paid_for_dishes = b.total * earn / subtotal if subtotal > 0 else Decimal("0.00")
    pts = billing.points_for(paid_for_dishes, s.rm_per_point) if (member or join) else 0
    adj = billing.rounding_for(b.total + fee)          # every method: nearest 5 sen
    return {"table": {"table_id": t.table_id, "label": t.label, "area": t.area},
            "orders": [o.order_id for o in orders], "lines": _lines(orders), "has_pending": False,
            "subtotal": fmt(b.subtotal), "discount": fmt(b.discount), "voucher": voucher and {"code": voucher.code, "voucher_id": voucher.voucher_id},
            "service_charge_rate": f"{s.service_charge_rate:.2f}", "sst_rate": f"{s.sst_rate:.2f}",
            "service_charge": fmt(b.service_charge), "sst": fmt(b.sst), "membership_fee": fmt(fee), "bill_total": fmt(b.total + fee), "rounding": fmt(adj), "total": fmt(b.total + fee + adj),
            "points": pts, "member": member and member_service.brief(member), "errors": errors,
            "join": join, "can_join": can_join, "join_fee": fmt(r2(s.membership_fee or 0)), "rm_per_point": s.rm_per_point,
            "_bill": b, "_voucher": voucher, "_member": member, "_join": join, "_fee": fee, "_total": b.total + fee + adj, "_rounding": adj, "_points": pts}


def public(q: dict) -> dict:
    return {k: v for k, v in q.items() if not k.startswith("_")}


def public_bill(db: Session, table_token: str, voucher_code: str | None, member_phone: str | None,
                join_name: str | None = None) -> dict:
    t = table_service.by_token(db, table_token)
    q = public(quote(db, t, voucher_code, member_phone, join_name=join_name))
    pend = pending_orders(db, t)
    q["gateway"] = gateway_info()                      # Pay page shows "test mode" only when it is one
    q["has_pending"] = bool(pend)
    q["pending_orders"] = [o.order_id for o in pend]
    return q


def pending_orders(db: Session, t: DiningTable) -> list[Order]:
    """This sitting's orders still waiting for staff (since the table's QR was last replaced)."""
    return [o for o in order_repo.for_table(db, t.table_id, since=t.qr_replaced_at) if o.status == "Pending"]


def table_orders(db: Session, table_token: str, device=None) -> dict:
    """Customer "Your orders": every order of this sitting (earlier ones and new ones) and the one bill
    for all of them – the table pays once for everything confirmed. Rejected / cancelled orders are
    shown only to the phone that sent them, so a new party never sees an earlier party's rejected
    orders or staff reasons (issue #28)."""
    from app.services import order_service
    t = table_service.by_token(db, table_token)
    rows = [o for o in order_repo.for_table(db, t.table_id, since=t.qr_replaced_at)
            if o.status not in ("Rejected", "Cancelled") or (device is not None and o.device_id == device)]
    q = public(quote(db, t, None, None))
    pend = [o.order_id for o in rows if o.status == "Pending"]
    return {"table": q["table"], "orders": [order_service.to_out(db, o) for o in rows], "pending_orders": pend,
            "bill": {k: q[k] for k in ("lines", "subtotal", "discount", "service_charge_rate", "sst_rate",
                                       "service_charge", "sst", "membership_fee", "bill_total", "rounding", "total")}}


def my_orders(db: Session, device, days: int = 90) -> dict:
    """Customer "My records" without logging in: this phone's orders (last `days` days) and their receipts."""
    from datetime import timedelta
    from app.services import order_service
    if device is None:
        raise ValidationFailed({"device": "Missing device id."})
    rows = list(db.scalars(select(Order).where(Order.device_id == device, Order.created_at >= clock.now() - timedelta(days=days))
                           .order_by(Order.created_at.desc(), Order.order_id.desc()).limit(200)).unique())
    txn_ids = sorted({o.txn_id for o in rows if o.txn_id})
    txns = {x.txn_id: x for x in db.scalars(select(Transaction).where(Transaction.txn_id.in_(txn_ids)))} if txn_ids else {}
    nos = receipt_no_map(db, txn_ids)
    receipts = [{"receipt_token": x.receipt_token, "receipt_no": nos.get(x.txn_id, ""), "status": x.status,
                 "total": fmt(x.total), "paid_at": x.paid_at.astimezone(clock.MY_TZ).isoformat(timespec="seconds"),
                 "table_label": next(o.table.label for o in rows if o.txn_id == x.txn_id),
                 "orders": [o.order_id for o in rows if o.txn_id == x.txn_id]}
                for x in sorted(txns.values(), key=lambda x: x.paid_at, reverse=True)]
    orders = [{**order_service.to_out(db, o).model_dump(mode="json"),
               "receipt_token": txns[o.txn_id].receipt_token if o.txn_id in txns else None} for o in rows]
    # Online payments from this phone that did not go onto a bill (paid at the same moment as another diner, or the
    # bill changed): the customer keeps the reference and sees when staff refund it.
    pays = db.execute(text("""select * from gateway_checkout where payload->>'device' = :d
                                  and status in ('needs_review', 'resolved') and created_at >= :since
                                order by created_at desc limit 50"""),
                      {"d": str(device), "since": clock.now() - timedelta(days=days)}).mappings().all()
    payments = []
    for r in pays:
        x = _check_out(r)
        payments.append({k: x[k] for k in ("ref", "status", "amount", "table_label", "method_text", "paid_with", "at",
                                           "resolved_at")})
    return {"orders": orders, "receipts": receipts, "payments": payments}


def staff_bill(db: Session, table_id: int, voucher_code: str | None, member_phone: str | None,
               join_name: str | None = None) -> dict:
    t = table_service.get(db, table_id)
    out = public(quote(db, t, voucher_code, member_phone, join_name=join_name))
    pend = pending_orders(db, t)                       # #44: the panel blocks payment before the click
    out["has_pending"] = bool(pend)
    out["pending_orders"] = [o.order_id for o in pend]
    # what the customer entered on the Pay page before choosing the counter (issue #40); null if not waiting
    waiting = table_service.at_counter_minutes(t.pay_at_counter_since, clock.now()) is not None
    out["counter"] = ({"member_phone": t.pay_at_counter_phone, "voucher_code": t.pay_at_counter_voucher,
                       "join_name": t.pay_at_counter_join}
                      if waiting and (t.pay_at_counter_phone or t.pay_at_counter_voucher) else None)
    return out


# ---------------------------------------------------------------- record_payment (one DB transaction)
def record_payment(db: Session, table_id: int, method: str, voucher_code: str | None, member_phone: str | None,
                   staff: Staff | None = None, cash_tendered: Decimal | None = None, expect_total: Decimal | None = None,
                   join_name: str | None = None, before_commit=None) -> Transaction:
    t = db.scalar(select(DiningTable).where(DiningTable.table_id == table_id).with_for_update())
    if t is None or t.status != "Active":
        raise NotFound("Table not found.")
    orders = order_repo.unpaid_billable(db, table_id, lock=True)
    pend = pending_orders(db, t)
    if pend:                                           # the table pays once, for everything – nothing left behind
        raise Conflict(f"{t.label} has an order waiting to be confirmed (#{pend[0].order_id}).",
                       hint="Confirm or reject it first, then take payment.", order_id=pend[0].order_id)
    if not orders:
        raise Conflict(f"{t.label} has nothing to pay.", hint="Only confirmed or served orders are billed.")
    q = quote(db, t, voucher_code, member_phone, strict=True, orders=orders, join_name=join_name)
    b = q["_bill"]
    total = q["_total"]
    if expect_total is not None and total != r2(expect_total):
        raise Conflict("The bill changed. Check it and pay again.")
    if method == "Cash" and (cash_tendered is None or cash_tendered < total):
        raise ValidationFailed({"cash_tendered": f"Cash is less than RM{fmt(total)}."})
    member: Member | None = q["_member"]
    voucher: Voucher | None = q["_voucher"]
    joined = None
    if q["_join"]:                                     # joins while paying (fee is on this bill)
        member = joined = member_service.join_at_payment(db, q["_join"]["name"], q["_join"]["phone"])
    txn = Transaction(member_id=member and member.member_id, voucher_id=voucher and voucher.voucher_id,
                      staff_id=staff and staff.staff_id, subtotal=b.subtotal, discount=b.discount,
                      service_charge=b.service_charge, sst=b.sst, total=total, rounding=q["_rounding"], membership_fee=q["_fee"], method=method,
                      cash_tendered=cash_tendered if method == "Cash" else None, status="Paid", refund_amount=0,
                      paid_at=clock.now(), receipt_token=new_token())
    db.add(txn)
    db.flush()
    if joined is not None:
        joined.joined_txn_id = txn.txn_id          # D57: a void of this payment undoes the join
        db.flush()                                 # before the points refresh below reloads the member
    for o in orders:                                   # link all the table's unpaid orders
        o.txn_id = txn.txn_id
    if member:                                         # earn points (owner's rate, dishes that earn points)
        db.refresh(member, with_for_update=True)
        member_service.points_after_payment(db, member, q["_points"], txn.txn_id)
    table_service.new_token_after_payment(t, txn.txn_id)   # old printed QR / customer links expire
    if before_commit:                                  # e.g. mark the gateway checkout paid – same DB transaction
        before_commit(txn)
    db.commit()
    close_other_checkouts(db, table_id)
    return txn


CLOSED_NOTE = "Closed: the table was paid another way."


def close_other_checkouts(db: Session, table_id: int) -> int:
    """The table is paid: close its gateway checkouts that are still open (another diner's payment page, or one
    left open before paying at the counter), so nobody pays the same bill twice. Runs after the commit, so the
    gateway calls never hold the payment up; a page paid at the same moment still ends as needs_review.
    Returns how many were closed."""
    gw = get_gateway()
    try:
        refs = db.execute(text("""select ref from gateway_checkout
                                   where status = 'open' and gateway = :g and (payload->>'table_id')::int = :t"""),
                          {"g": gw.name, "t": table_id}).scalars().all()
    except Exception:                                  # noqa: BLE001 – never fail a recorded payment over this
        db.rollback()
        return 0
    closed = 0
    for ref in refs:
        try:
            ok = gw.expire(ref)
        except Exception:                              # noqa: BLE001
            ok = False
        if ok:
            # The gateway's own "expired" callback can arrive first and mark the checkout failed without a note;
            # add the note then too, so the customer's page can say why it was closed.
            db.execute(text("""update gateway_checkout set status = 'failed', note = :n, updated_at = now()
                                where ref = :r and (status = 'open' or (status = 'failed' and note is null))"""),
                       {"r": ref, "n": CLOSED_NOTE})
            db.commit()
            closed += 1
    return closed


# FR-PY-01 – cashier records a counter payment (cash with change, or card on the shop's terminal)
def cash(db: Session, table_id: int, voucher_code, member_phone, tendered: Decimal | None, staff: Staff,
         method: str = "Cash", join_name: str | None = None) -> dict:
    if method == "Cash" and tendered is None:
        raise ValidationFailed({"cash_tendered": "Enter the cash received."})
    txn = record_payment(db, table_id, method, voucher_code, member_phone, staff,
                         tendered if method == "Cash" else None, join_name=join_name)
    change = fmt(billing.change_due(txn.total, tendered)) if method == "Cash" else "0.00"
    return {"message": "Payment successful", "change": change, "receipt_token": txn.receipt_token, "total": fmt(txn.total)}


# ---------------------------------------------------------------- online (gateway sandbox)
def start_online(db: Session, table_token: str, voucher_code, member_phone, method: str, join_name: str | None = None,
                 device=None) -> dict:
    t = table_service.by_token(db, table_token)
    q = quote(db, t, voucher_code, member_phone, strict=True, join_name=join_name)
    if t.pay_at_counter_since is not None:            # changed their mind: paying online now (issue #26)
        t.pay_at_counter_since = None
        t.pay_at_counter_phone = t.pay_at_counter_voucher = t.pay_at_counter_join = None
        db.commit()
    if pending_orders(db, t):
        raise Conflict("One of your orders is still waiting for staff to confirm.", hint="Pay after it is confirmed.")
    if not q["orders"]:
        raise Conflict(f"{t.label} has nothing to pay yet.", hint="Pay after staff confirm your order.")
    gw = get_gateway()
    payload = {"table_id": t.table_id, "table_token": t.qr_token, "voucher": voucher_code or None,
               "phone": member_phone or None, "join": q["_join"] and q["_join"]["name"],
               "method": method, "amount": fmt(q["_total"]), "label": t.label, "orders": q["orders"]}
    co = gw.create_checkout(payload)
    if device is not None:                             # "My records" on this phone lists it if it is not added to a bill
        payload["device"] = str(device)
    if co.ref:                                         # real gateway: remember what this bill is for
        db.execute(text("""insert into gateway_checkout (ref, gateway, payload) values (:r, :g, cast(:p as jsonb))"""),
                   {"r": co.ref, "g": gw.name, "p": json.dumps(payload)})
        db.commit()
    return {"checkout_url": co.url}


SANDBOX_USED = "This payment page has already been used. Go back to your bill to pay again."


def _sandbox_ref(session: str) -> str:
    """A sandbox checkout page is identified by its signed session; it is recorded in gateway_checkout
    (gateway 'sandbox') the first time it is paid or declined, so the same page can't be used twice (issue #17)."""
    return "sbx_" + hashlib.sha256(session.encode()).hexdigest()[:32]


def sandbox_session(db: Session, session: str) -> dict:
    p = get_gateway().read_session(session)
    if p is None:
        raise Expired("This payment page has expired. Go back to your bill and pay again.")
    if db.execute(text("select 1 from gateway_checkout where ref = :r"), {"r": _sandbox_ref(session)}).first():
        raise Expired(SANDBOX_USED)
    return p


def handle_webhook(db: Session, body: bytes, signature: str) -> dict:
    """FR-PY-01 – gateway callback. Genuine success → record_payment; failure → nothing changes."""
    ev = get_gateway().verify_webhook(body, signature)
    if ev is None:
        raise NotAllowed("Invalid signature.")
    if ev.get("type") == "ignored":                    # e.g. a Stripe event we don't act on: acknowledge only
        return {"recorded": False}
    if ev.get("ref"):                                  # real gateway (Billplz, Stripe): look the checkout up
        return settle_checkout(db, ev)
    if ev["type"] != "payment.succeeded":
        return {"recorded": False}
    s = ev["session"]
    method = _online_method(s.get("channel"), s.get("method"))       # sandbox page: the customer's test channel
    txn = record_payment(db, s["table_id"], method, s.get("voucher"), s.get("phone"), expect_total=Decimal(s["amount"]),
                         join_name=s.get("join"))
    return {"recorded": True, "receipt_token": txn.receipt_token}


def settle_checkout(db: Session, ev: dict) -> dict:
    """Idempotent: the gateway may send the callback more than once, and the customer's redirect may arrive
    before or after it. A genuine 'paid' is NEVER dropped (issue #7): if we can't record it (cashier already
    took payment, bill changed, amount differs) the checkout becomes needs_review for staff to refund/fix."""
    # Ask the gateway how the customer paid BEFORE locking the row: the HTTP call can take seconds and must not
    # hold up a concurrent callback / redirect for the same bill. Only for a bill not settled yet that was paid.
    channel = paid_with = None
    peek = db.execute(text("select status from gateway_checkout where ref = :r"), {"r": ev["ref"]}).scalar()
    if peek in ("open", "failed") and ev["type"] == "payment.succeeded":   # failed: e.g. closed as the table paid
        try:
            channel, paid_with = get_gateway().paid_info(ev["ref"])
        except Exception:                              # noqa: BLE001 – a lookup problem must never lose the payment
            channel = paid_with = None
    row = db.execute(text("select ref, payload, status, receipt_token from gateway_checkout where ref = :r for update"),
                     {"r": ev["ref"]}).mappings().first()   # re-checked under the lock: another callback may have won
    if row is None:
        raise NotFound("Unknown payment.")
    if row["status"] in ("paid", "needs_review", "resolved"):
        return {"recorded": row["status"] == "paid", "receipt_token": row["receipt_token"], "status": row["status"],
                "table_token": row["payload"]["table_token"]}
    s = row["payload"]
    if ev["type"] != "payment.succeeded":
        db.execute(text("update gateway_checkout set status = 'failed', updated_at = now() where ref = :r"), {"r": ev["ref"]})
        db.commit()
        return {"recorded": False, "status": "failed", "table_token": s["table_token"]}

    def review(note: str) -> dict:
        db.execute(text("update gateway_checkout set status = 'needs_review', note = :n, updated_at = :t where ref = :r"),
                   {"r": ev["ref"], "n": note[:200], "t": clock.now()})
        db.commit()
        return {"recorded": False, "status": "needs_review", "message": note, "table_token": s["table_token"]}

    if ev.get("amount_cents") is not None and ev["amount_cents"] != int(Decimal(s["amount"]) * 100):
        return review(f"Paid amount {ev['amount_cents'] / 100:.2f} differs from the bill RM{s['amount']}.")

    def mark_paid(txn: Transaction) -> None:
        db.execute(text("update gateway_checkout set status = 'paid', receipt_token = :t, updated_at = now() where ref = :r"),
                   {"r": ev["ref"], "t": txn.receipt_token})

    mapped = channel_to_method(channel)                # card / FPX / e-wallet, as chosen on the gateway's page
    method = _online_method(mapped, s.get("method"))
    how = {"method": method, "channel_raw": channel,   # raw code kept so a wrong mapping can be found and corrected
           "method_source": "gateway" if mapped else ("customer" if s.get("method") in ONLINE_METHODS else "default")}
    if paid_with:
        how["paid_with"] = paid_with                   # "Visa ending 4242": how staff and customer match the payment

    def store_how() -> None:
        db.execute(text("update gateway_checkout set payload = payload || cast(:h as jsonb) where ref = :r"),
                   {"r": ev["ref"], "h": json.dumps(how)})

    store_how()
    try:
        txn = record_payment(db, s["table_id"], method, s.get("voucher"), s.get("phone"), expect_total=Decimal(s["amount"]),
                             join_name=s.get("join"), before_commit=mark_paid)
    except AppError as e:
        db.rollback()                                  # releases the row lock; take it again before writing
        store_how()                                    # also takes the row lock again
        return review(f"Paid at the gateway but not recorded: {e.message}")
    return {"recorded": True, "status": "paid", "receipt_token": txn.receipt_token, "table_token": s["table_token"]}


def gateway_return(db: Session, query_pairs: list[tuple[str, str]]) -> str:
    """Billplz / Stripe send the customer's browser back here; returns the app URL to redirect to."""
    gw = get_gateway()
    base = get_config().public_app_url.rstrip("/")
    ev = gw.verify_redirect(query_pairs) if hasattr(gw, "verify_redirect") else None
    if ev is None:
        return f"{base}/"                              # not genuine: send them to the start, change nothing
    if ev["type"] == "payment.pending":                # paid with a delayed method: wait on the payment-check page
        return f"{base}/payment-check/{ev['ref']}"
    r = settle_checkout(db, ev)
    if r.get("receipt_token"):
        return f"{base}/r/{r['receipt_token']}"
    if r["status"] in ("needs_review", "resolved"):   # the table's QR may already be replaced: own page
        return f"{base}/payment-check/{ev['ref']}"
    return f"{base}/t/{r['table_token']}/pay?failed=1"


# ---------------------------------------------------------------- payments to check (gateway paid, not recorded)
def _check_out(r) -> dict:
    p = r["payload"]
    return {"ref": r["ref"], "status": r["status"], "amount": p["amount"], "table_label": p["label"],
            "method_text": METHOD_TEXT.get(p.get("method"), "Online"),
            "gateway": r["gateway"], "note": r["note"], "resolution": r["resolution"],
            "channel_raw": p.get("channel_raw"), "method_source": p.get("method_source"), "paid_with": p.get("paid_with"),
            "resolved_by": r.get("resolved_by_name"),
            "at": r["updated_at"].astimezone(clock.MY_TZ).isoformat(timespec="seconds"),
            "resolved_at": r["resolved_at"] and r["resolved_at"].astimezone(clock.MY_TZ).isoformat(timespec="seconds")}


def payment_check(db: Session, ref: str) -> dict:
    """Customer page after 'paid at the gateway but not recorded': what happened, and the reference to show staff.
    status "open": the gateway has not told us the result yet (the page keeps waiting)."""
    ref = (ref or "").strip()
    load = lambda: db.execute(text("select * from gateway_checkout where ref = :r"), {"r": ref}).mappings().first()
    r = load()
    if r is not None and r["status"] == "open":
        # No result from the gateway yet (callback late or lost): ask it. Our own API call with our key, so the
        # answer is trusted without a signature. Only "paid" settles; a due bill may still be being paid.
        try:
            ev = get_gateway().lookup(ref)
        except Exception:                              # noqa: BLE001 – keep waiting; the callback can still come
            ev = None
        if ev:
            settle_checkout(db, ev)
            r = load()
    if r is not None and r["status"] == "failed" and r["note"] == CLOSED_NOTE:
        # D60: another diner (or the counter) paid the table first, so this payment page was closed unpaid
        p = r["payload"]
        return {"ref": r["ref"], "status": "closed", "amount": p["amount"], "table_label": p["label"],
                "receipt_token": None}
    if r is None or r["status"] not in ("open", "needs_review", "resolved", "paid"):
        raise NotFound("Payment not found.")
    out = _check_out(r)
    for k in ("note", "resolution", "resolved_by", "channel_raw", "method_source"):   # staff-only details
        out.pop(k)
    out["receipt_token"] = r["receipt_token"]
    return out


def review_count(db: Session) -> int:
    """How many gateway payments staff still have to check (Home's "Needs attention")."""
    return db.execute(text("select count(*) from gateway_checkout where status = 'needs_review'")).scalar()


def review_list(db: Session) -> dict:
    rows = db.execute(text("""
        select g.*, s.name as resolved_by_name from gateway_checkout g left join staff s on s.staff_id = g.resolved_by
         where g.status = 'needs_review' or (g.status = 'resolved' and g.resolved_at > :now - interval '7 days')
         order by (g.status = 'needs_review') desc, g.updated_at desc"""), {"now": clock.now()}).mappings().all()
    items = [_check_out(r) for r in rows]
    return {"open": [i for i in items if i["status"] == "needs_review"], "resolved": [i for i in items if i["status"] == "resolved"]}


# ---------------------------------------------------------------- refunds through the gateway (D61)
GATEWAY_NAME = {"stripe": "Stripe", "billplz": "Billplz", "sandbox": "the test gateway"}


def _gateway_named(name: str):
    """The gateway object that can act on a checkout made by gateway `name`, or None (e.g. a Billplz payment
    while Stripe is the gateway in use). Sandbox money is not real, so its test refund always works."""
    if name == "sandbox":
        return SandboxGateway()
    gw = get_gateway()
    return gw if gw.name == name else None


def paid_checkout(db: Session, txn: Transaction):
    """The gateway checkout that paid this transaction (online payments only), or None (counter payments)."""
    return db.execute(text("""select ref, gateway, payload from gateway_checkout
                               where receipt_token = :t and status = 'paid'"""), {"t": txn.receipt_token}).mappings().first()


def refund_at_gateway(db: Session, ref: str, gateway: str, amount: Decimal, reason: str | None = None) -> dict:
    """Send `amount` back to the customer through the gateway that took it. → {"gateway", "status", "id"}.
    status "manual": this gateway has no refund API here; staff refund it in its dashboard.
    Raises Conflict (nothing changed) when the gateway refuses. The caller commits."""
    label = GATEWAY_NAME.get(gateway, gateway)
    gw = _gateway_named(gateway)
    if gw is None or not gw.can_refund:
        return {"gateway": gateway, "status": "manual", "id": None,
                "message": f"Refund RM{fmt(amount)} in the {label} dashboard: it can't be done from here."}
    done = db.execute(text("select coalesce(jsonb_array_length(payload->'refunds'), 0) from gateway_checkout where ref = :r"),
                      {"r": ref}).scalar() or 0
    key = f"quickserve-refund-{ref}-{done + 1}"        # same key on a retry → the gateway pays out only once
    try:
        res = gw.refund(ref, int(r2(amount) * 100), key, reason)
    except GatewayRefused as e:
        raise Conflict(str(e), hint="Nothing was changed. Try again, or refund it in the gateway's dashboard.")
    item = {"id": res["id"], "status": res["status"], "amount": fmt(amount), "at": clock.now().isoformat(timespec="seconds")}
    db.execute(text("""update gateway_checkout
                          set payload = jsonb_set(payload, '{refunds}', coalesce(payload->'refunds', '[]'::jsonb) || cast(:i as jsonb))
                        where ref = :r"""), {"r": ref, "i": json.dumps([item])})
    return {"gateway": gateway, "status": res["status"], "id": res["id"],
            "message": (f"RM{fmt(amount)} sent back through {label}." if res["status"] == "succeeded"
                        else f"RM{fmt(amount)} refund started at {label} ({res['status']}); the customer gets it in a few days.")}


def refund_review(db: Session, ref: str, staff: Staff) -> dict:
    """A payment needing review (paid at the gateway, not added to a bill): send it all back and mark it sorted out."""
    r = db.execute(text("select status, gateway, payload from gateway_checkout where ref = :r for update"),
                   {"r": ref}).mappings().first()
    if r is None:
        raise NotFound("Payment not found.")
    if r["status"] != "needs_review":
        raise Conflict("This payment is already sorted out.")
    amount = Decimal(r["payload"]["amount"])
    res = refund_at_gateway(db, ref, r["gateway"], amount, reason="duplicate")
    if res["status"] == "manual":
        raise Conflict(res["message"], hint="Then mark it sorted out and say what you did.")
    note = f"Refunded RM{fmt(amount)} through {GATEWAY_NAME.get(r['gateway'], r['gateway'])} ({res['id']})"
    db.execute(text("""update gateway_checkout set status = 'resolved', resolution = :x, resolved_by = :s,
                       resolved_at = :t, updated_at = :t where ref = :r"""),
               {"r": ref, "x": note[:200], "s": staff.staff_id, "t": clock.now()})
    db.commit()
    return {"message": "Refunded and marked as sorted out", "gateway_refund": res}


def resolve_review(db: Session, ref: str, resolution: str, staff: Staff) -> dict:
    r = db.execute(text("select status from gateway_checkout where ref = :r for update"), {"r": ref}).mappings().first()
    if r is None:
        raise NotFound("Payment not found.")
    if r["status"] != "needs_review":
        raise Conflict("This payment is already sorted out.")
    db.execute(text("""update gateway_checkout set status = 'resolved', resolution = :x, resolved_by = :s,
                       resolved_at = :t, updated_at = :t where ref = :r"""),
               {"r": ref, "x": resolution, "s": staff.staff_id, "t": clock.now()})
    db.commit()
    return {"message": "Marked as sorted out"}


def sandbox_pay(db: Session, session: str, outcome: str, channel: str | None = None) -> dict:
    """The sandbox 'gateway' charges the test card and calls our webhook (in-process)."""
    gw = get_gateway()
    s = gw.read_session(session)
    if s is None:
        raise Expired("This payment page has expired. Go back to your bill and pay again.")
    # Claim the page first: a second pay (after a decline, a reload or a double click) is refused (#17)
    ref = _sandbox_ref(session)
    claimed = db.execute(text("""insert into gateway_checkout (ref, gateway, payload) values (:r, 'sandbox', cast(:p as jsonb))
                                 on conflict (ref) do nothing returning ref"""), {"r": ref, "p": json.dumps(s)}).scalar()
    db.commit()
    if not claimed:
        raise Expired(SANDBOX_USED)

    def done(status: str, receipt: str | None = None) -> None:
        db.execute(text("update gateway_checkout set status = :s, receipt_token = :t, updated_at = now() where ref = :r"),
                   {"r": ref, "s": status, "t": receipt})
        db.commit()

    if channel:                                        # the test page's "how did you pay" (card / online banking / e-wallet)
        s = {**s, "channel": channel}
    body, sig = gw.event(s, outcome)
    base = get_config().public_app_url.rstrip("/")
    if outcome != "success":
        handle_webhook(db, body, sig)
        done("failed")
        return {"redirect": f"/t/{s['table_token']}/pay?failed=1"}
    try:
        r = handle_webhook(db, body, sig)
    except AppError as e:
        db.rollback()                                  # the sandbox charges nothing, so nothing needs refunding
        done("failed")
        return {"redirect": f"/t/{s['table_token']}/pay?failed=1", "message": e.message}
    done("paid", r["receipt_token"])
    return {"redirect": f"/r/{r['receipt_token']}", "url": f"{base}/r/{r['receipt_token']}"}


# ---------------------------------------------------------------- cash at the counter: the customer's page waits
def _intent_key() -> str:
    return get_config().jwt_secret + ":cash-wait"


def order_ticket(order_id: int) -> str:
    """Given to the phone that sent an order: it can later ask "has my order been paid?" with
    /api/public/payments/wait/{ticket} – even after the table's QR code is replaced – and open
    THAT payment's receipt (never a later party's at the same table: issue #5). Valid for 6 hours."""
    now = clock.now().timestamp()
    return jwt.encode({"o": order_id, "exp": int(now + 6 * 3600)}, _intent_key(), algorithm="HS256")


def cash_intent(db: Session, table_token: str, member_phone: str | None = None, voucher_code: str | None = None,
                join_name: str | None = None) -> dict:
    """Customer chose "Pay at the counter": their page waits, and the cashier sees the table as
    "Awaiting payment · at counter" (issue #26) until it is paid. A member phone or voucher the customer
    entered on the Pay page is kept for the cashier's payment panel (issue #40)."""
    t = table_service.by_token(db, table_token)
    q = public(quote(db, t, None, None))
    if q["orders"]:                                    # only when there is something to pay
        t.pay_at_counter_since = clock.now()
        phone = clean_phone(member_phone)
        t.pay_at_counter_phone = phone if PHONE_RE.match(phone) else None
        code = (voucher_code or "").strip().upper()
        t.pay_at_counter_voucher = code[:20] or None
        t.pay_at_counter_join = ((join_name or "").strip()[:40] or None) if t.pay_at_counter_phone else None
        db.commit()
        # the same amount the cashier's banner and payment panel show
        q = public(quote(db, t, t.pay_at_counter_voucher, t.pay_at_counter_phone, join_name=t.pay_at_counter_join))
    token = jwt.encode({"t": t.table_id, "since": clock.now().timestamp()}, _intent_key(), algorithm="HS256")
    return {"intent": token, "label": t.label, "total": q["total"], "bill_total": q["bill_total"],
            "rounding": q["rounding"], "lines": q["lines"]}


def cash_wait(db: Session, intent: str) -> dict:
    try:
        p = jwt.decode(intent, _intent_key(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise NotFound("Not found.")
    if "o" in p:                                       # order ticket: the payment that settled this order
        tok = db.execute(text("""select t.receipt_token from orders o join transaction t on t.txn_id = o.txn_id
                                  where o.order_id = :o"""), {"o": p["o"]}).scalar()
        return {"paid": tok is not None, "receipt_token": tok}
    since = datetime.fromtimestamp(p["since"], tz=clock.MY_TZ)
    # cash intent (and tickets issued before the fix): the FIRST payment on the table after it, never a later one
    tok = db.execute(text("""
        select t.receipt_token from transaction t where t.paid_at >= :s and exists(
          select 1 from orders o where o.txn_id = t.txn_id and o.table_id = :tb) order by t.paid_at, t.txn_id limit 1"""),
        {"s": since, "tb": p["t"]}).scalar()
    return {"paid": tok is not None, "receipt_token": tok}


# ---------------------------------------------------------------- receipts and transactions
def _orders_of(db: Session, txn_id: int) -> list[Order]:
    """The orders a payment covered. A voided payment's orders were put back on the bill (D56);
    voided_order remembers them so the voided receipt still shows its lines."""
    ids = select(text("order_id")).select_from(text("voided_order")).where(text("voided_order.txn_id = :t"))
    q = select(Order).where((Order.txn_id == txn_id) | Order.order_id.in_(ids)).params(t=txn_id)
    return list(db.scalars(q.order_by(Order.created_at)).unique())


def txn_out(db: Session, txn: Transaction, full: bool = True, pre: dict | None = None) -> dict:
    """`pre`: details already loaded for a whole list (today_list), so a long list costs a few queries, not ~8 per bill."""
    if pre is None:
        orders = _orders_of(db, txn.txn_id)
        member = db.get(Member, txn.member_id) if txn.member_id else None
        voucher = db.get(Voucher, txn.voucher_id) if txn.voucher_id else None
        earned = db.execute(text("select coalesce(sum(points),0) from points_movement where txn_id=:t and type='Earn'"),
                            {"t": txn.txn_id}).scalar()
        s = staff_repo.get_settings(db)
        rno = receipt_no(db, txn.txn_id)
        staff_name = menu_repo.staff_name(db, txn.staff_id)
    else:
        orders = pre["orders"].get(txn.txn_id, [])
        member = pre["members"].get(txn.member_id)
        voucher = pre["vouchers"].get(txn.voucher_id)
        earned = pre["earned"].get(txn.txn_id, 0)
        s = pre["settings"]
        rno = pre["receipt_no"].get(txn.txn_id, "")
        staff_name = pre["staff"].get(txn.staff_id)
    table = orders[0].table if orders else None
    out = {"txn_id": txn.txn_id, "receipt_no": rno, "receipt_token": txn.receipt_token,
           "paid_at": txn.paid_at.astimezone(clock.MY_TZ).isoformat(timespec="seconds"),
           "table_label": table and table.label, "method": txn.method, "method_text": METHOD_TEXT[txn.method],
           "subtotal": fmt(txn.subtotal), "discount": fmt(txn.discount), "voucher_code": voucher and voucher.code,
           "service_charge": fmt(txn.service_charge), "sst": fmt(txn.sst), "membership_fee": fmt(txn.membership_fee or 0),
           "rounding": fmt(txn.rounding or 0), "bill_total": fmt(txn.total - (txn.rounding or 0)),
           "total": fmt(txn.total),
           "service_charge_rate": f"{s.service_charge_rate:.2f}", "sst_rate": f"{s.sst_rate:.2f}",
           "cash_tendered": fmt(txn.cash_tendered), "change": fmt(txn.cash_tendered - txn.total) if txn.cash_tendered else None,
           "status": txn.status, "refund_amount": fmt(txn.refund_amount), "reason": txn.reason,
           "staff": staff_name,
           "member": member and {"name": member.name, "points": member.points}, "points_earned": int(earned),
           "member_joined": bool(member and member.joined_txn_id == txn.txn_id)}   # D57: joined in this payment
    if full:
        out["lines"] = _lines(orders)
        out["voided_at"] = txn.voided_at and txn.voided_at.astimezone(clock.MY_TZ).isoformat(timespec="seconds")
        out["voided_by"] = menu_repo.staff_name(db, txn.voided_by)
        out["void_requested_by"] = menu_repo.staff_name(db, txn.void_requested_by)
        rq = db.get(Staff, txn.void_requested_by) if txn.void_requested_by else None
        out["void_requested_role"] = rq and rq.role
        sp = db.execute(text("select token, expires_at, status from bill_split where txn_id=:t"), {"t": txn.txn_id}).mappings().first()
        out["split"] = sp and {"token": sp["token"], "expires_at": sp["expires_at"].astimezone(clock.MY_TZ).isoformat(timespec="seconds"),
                               "status": sp["status"]}
    return out


def by_receipt(db: Session, token: str) -> dict:
    txn = db.scalar(select(Transaction).where(Transaction.receipt_token == (token or "").strip().lower()))
    if txn is None:
        raise NotFound("Receipt not found.")
    return txn_out(db, txn)


def get_txn(db: Session, txn_id: int, lock: bool = False) -> Transaction:
    q = select(Transaction).where(Transaction.txn_id == txn_id)
    txn = db.scalar(q.with_for_update() if lock else q)
    if txn is None:
        raise NotFound("Transaction not found.")
    return txn


def today_list(db: Session) -> list[dict]:
    from datetime import time
    start = datetime.combine(clock.today(), time.min, tzinfo=clock.MY_TZ)
    rows = list(db.scalars(select(Transaction).where(Transaction.paid_at >= start).order_by(Transaction.paid_at.desc())))
    if not rows:
        return []
    # NFR-04 load test: one query per kind of detail for the whole day, instead of ~8 per bill
    ids = [t.txn_id for t in rows]
    voided = db.execute(text("select order_id, txn_id from voided_order where txn_id = any(:ids)"), {"ids": ids}).all()
    back: dict[int, set] = {}
    for r in voided:
        back.setdefault(r.order_id, set()).add(r.txn_id)
    orders: dict[int, list[Order]] = {}
    q = select(Order).where(Order.txn_id.in_(ids) | Order.order_id.in_(list(back) or [-1])).order_by(Order.created_at)
    for o in db.scalars(q).unique():
        for t in ({o.txn_id} | back.get(o.order_id, set())) & set(ids):
            orders.setdefault(t, []).append(o)
    mids = {t.member_id for t in rows if t.member_id}
    vids = {t.voucher_id for t in rows if t.voucher_id}
    sids = {t.staff_id for t in rows if t.staff_id}
    pre = {"orders": orders,
           "members": {m.member_id: m for m in db.scalars(select(Member).where(Member.member_id.in_(mids)))} if mids else {},
           "vouchers": {v.voucher_id: v for v in db.scalars(select(Voucher).where(Voucher.voucher_id.in_(vids)))} if vids else {},
           "earned": dict(db.execute(text("""select txn_id, coalesce(sum(points),0) from points_movement
                                             where txn_id = any(:ids) and type = 'Earn' group by txn_id"""), {"ids": ids}).all()),
           "settings": staff_repo.get_settings(db),
           "receipt_no": receipt_no_map(db, ids),
           "staff": dict(db.execute(text("select staff_id, name from staff where staff_id = any(:s)"), {"s": list(sids)}).all())}
    return [txn_out(db, t, full=False, pre=pre) for t in rows]


# FR-PY-04 – void needs an active Owner's ID + password typed on the cashier's screen; never deletes
def void(db: Session, txn_id: int, reason: str, owner_login_id: str, owner_password: str, staff: Staff) -> dict:
    from app.repositories import staff_repo as sr
    txn = get_txn(db, txn_id, lock=True)
    if txn.status == "Voided":
        raise Conflict("This transaction is already voided.")
    if txn.status != "Paid" or txn.refund_amount > 0:   # Paid → Refunded OR Paid → Voided (SYSTEM_CONTEXT §4), issue #6
        raise Conflict("A refunded transaction cannot be voided.",
                       hint="Refund the rest in Transactions instead.")
    owner = sr.by_login_id(db, (owner_login_id or "").strip())
    ok = owner is not None and owner.role == "Owner" and owner.status == "Active" and verify_password(owner_password or "", owner.password_hash)
    if not ok:
        raise NotAllowed("Supervisor approval failed", hint="The transaction was not voided. Try again.")
    # D61: an online payment's money goes back to the customer first; if the gateway refuses, nothing is voided
    gateway_refund = None
    co = paid_checkout(db, txn)
    if co is not None:
        try:
            gateway_refund = refund_at_gateway(db, co["ref"], co["gateway"], txn.total, reason="requested_by_customer")
        except Conflict as e:
            raise Conflict(f"{e.message} The transaction was not voided.", hint=e.extra.get("hint"))
    txn.status, txn.voided_by, txn.void_requested_by, txn.voided_at, txn.reason = "Voided", owner.staff_id, staff.staff_id, clock.now(), reason
    # D56: the orders go back on the table's bill (charge again correctly, or cancel them)
    orders = list(db.scalars(select(Order).where(Order.txn_id == txn.txn_id).with_for_update(of=Order)).unique())
    for o in orders:
        db.execute(text("insert into voided_order (txn_id, order_id) values (:t, :o) on conflict do nothing"),
                   {"t": txn.txn_id, "o": o.order_id})
        o.txn_id = None
    # points earned on this bill are taken back (they are earned again when the table pays)
    reversed_pts = 0
    if txn.member_id:
        earned = db.execute(text("select coalesce(sum(points),0) from points_movement where txn_id=:t and type='Earn'"),
                            {"t": txn.txn_id}).scalar()
        m = db.get(Member, txn.member_id, with_for_update=True)
        reversed_pts = min(int(earned), m.points) if m else 0
        if reversed_pts > 0:
            from app.models.membership import PointsMovement
            m.points -= reversed_pts
            db.add(PointsMovement(member_id=m.member_id, txn_id=txn.txn_id, type="Adjust", points=-reversed_pts,
                                  reason=f"Payment {receipt_no(db, txn.txn_id)} voided", created_at=clock.now()))
    # D57: a customer who joined in this payment is a member no more (the fee is voided with it),
    # unless they have used the membership since (another payment or a redeemed reward)
    membership = None
    jm = db.scalar(select(Member).where(Member.joined_txn_id == txn.txn_id).with_for_update())
    if jm is not None:
        used = db.execute(text("""select (select count(*) from transaction where member_id=:m and txn_id<>:t and status<>'Voided')
                                       + (select count(*) from points_movement where member_id=:m and type='Redeem')"""),
                          {"m": jm.member_id, "t": txn.txn_id}).scalar()
        if used:                                       # kept: no longer tied to the voided payment, so a later
            jm.joined_txn_id = None                    # deactivation is never mistaken for an undone join
            membership = {"name": jm.name, "phone": jm.phone, "undone": False}
        else:
            jm.status, jm.deactivated_at, jm.deactivated_by = "Inactive", clock.now(), owner.staff_id
            membership = {"name": jm.name, "phone": jm.phone, "undone": True}
    restored = None
    if orders:
        t = orders[0].table
        others = [o.order_id for o in order_repo.for_table(db, t.table_id)
                  if o.order_id not in {x.order_id for x in orders} and o.status not in ("Rejected", "Cancelled")]
        restored = {"table_id": t.table_id, "label": t.label, "orders": [o.order_id for o in orders],
                    "other_unpaid_orders": others}
    db.commit()
    return {"message": "Transaction voided", "transaction": txn_out(db, txn), "restored": restored,
            "points_reversed": reversed_pts, "membership": membership, "gateway_refund": gateway_refund}
