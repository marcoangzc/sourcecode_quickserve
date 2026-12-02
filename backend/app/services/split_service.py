"""Module 5 – Live multi-device split bill (Ang Zi Chen). FR-PY-05 – the unique feature.

After one person pays the whole bill, diners join by QR on their own phones, tick what
they ate, and each gets a QR e-receipt. Shares add up EXACTLY to the bill total.

* The payer is whoever holds the e-receipt link (the transaction's receipt_token).
  The payer's participant row uses that same token, so no extra column is needed.
* A dish with quantity 2 is two portions, (1) and (2). A portion ticked by several
  diners is divided equally.
* Share = food × total / subtotal, rounded to RM0.01; the leftover cent(s) go to the
  last participant so the shares add up to the total.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from pydantic import ValidationError as PydanticValidationError, BaseModel, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, Expired, NotAllowed, NotFound, ValidationFailed
from app.core.money import fmt, r2
from app.core.security import new_token
from app.models.menu import MenuItem
from app.models.orders import Order, OrderItem
from app.models.payment import BillSplit, SplitClaim, SplitParticipant, Transaction
from app.services import payment_service

VALID_HOURS = 24


class JoinIn(BaseModel):
    name: str
    payer_token: str | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = " ".join((v or "").split())
        if not v:
            raise ValueError("Enter your name.")
        if len(v) > 40:
            raise ValueError("Use 40 characters or fewer.")
        return v


class Portion(BaseModel):
    order_id: int
    item_id: int
    portion_no: int


class ClaimsIn(BaseModel):
    participant_receipt_token: str
    claims: list[Portion]


class PayerIn(BaseModel):
    payer_token: str
    name: str | None = None
    participant_id: int | None = None
    portion: Portion | None = None
    on: bool = True


# ---------------------------------------------------------------- lookups
def _split(db: Session, token: str, lock: bool = False) -> BillSplit:
    q = select(BillSplit).where(BillSplit.token == (token or "").strip().lower())
    s = db.scalar(q.with_for_update() if lock else q)
    if s is None:
        raise NotFound("This split was not found.")
    if s.expires_at < clock.now():
        raise Expired("This split link has expired", hint="Split links work for 24 hours after payment.")
    return s


def _txn(db: Session, s: BillSplit) -> Transaction:
    return db.get(Transaction, s.txn_id)


def _people(db: Session, s: BillSplit) -> list[SplitParticipant]:
    return list(db.scalars(select(SplitParticipant).where(SplitParticipant.split_id == s.split_id).order_by(SplitParticipant.participant_id)))


def _payer_check(db: Session, s: BillSplit, payer_token: str) -> None:
    if (payer_token or "").strip().lower() != _txn(db, s).receipt_token:
        raise NotAllowed("Only the person who paid can do this.")


def _open(s: BillSplit) -> None:
    if s.status != "Open":
        raise Conflict("This split is completed. The shares are locked.")


def _portions(db: Session, txn: Transaction) -> list[dict]:
    rows = db.execute(select(OrderItem, MenuItem.name).join(Order, Order.order_id == OrderItem.order_id)
                      .join(MenuItem, MenuItem.item_id == OrderItem.item_id)
                      .where(Order.txn_id == txn.txn_id).order_by(Order.order_id, OrderItem.item_id)).all()
    out = []
    count = defaultdict(int)
    for oi, name in rows:
        count[name] += oi.quantity
    seen = defaultdict(int)
    for oi, name in rows:
        for _ in range(oi.quantity):
            seen[name] += 1
            out.append({"order_id": oi.order_id, "item_id": oi.item_id, "portion_no": seen[name] if count[name] > 1 else 1,
                        "line_portion": None, "name": f"{name} ({seen[name]})" if count[name] > 1 else name,
                        "price": oi.unit_price, "is_reward": oi.is_reward})
    # portion_no inside its own order line (the database key); the display number counts across orders
    per_line = defaultdict(int)
    for p in out:
        per_line[(p["order_id"], p["item_id"])] += 1
        p["portion_no"] = per_line[(p["order_id"], p["item_id"])]
    return out


def _claims(db: Session, s: BillSplit) -> dict[tuple, list[int]]:
    ids = [p.participant_id for p in _people(db, s)]
    rows = db.scalars(select(SplitClaim).where(SplitClaim.participant_id.in_(ids))) if ids else []
    out: dict[tuple, list[int]] = defaultdict(list)
    for c in rows:
        out[(c.order_id, c.item_id, c.portion_no)].append(c.participant_id)
    return out


def shares(txn: Transaction, people: list[SplitParticipant], portions: list[dict], claims: dict, final: bool = True) -> dict[int, dict]:
    """Each portion's price is divided equally among its claimants; a diner's share of the
    discount, service charge and SST is proportional to their food; the
    leftover cent(s) go to diners with food (largest remainder) so the shares add up exactly to the total."""
    food: dict[int, Decimal] = defaultdict(lambda: Decimal(0))
    items: dict[int, list] = defaultdict(list)
    for p in portions:
        who = claims.get((p["order_id"], p["item_id"], p["portion_no"]), [])
        for pid in who:
            part = p["price"] / len(who)
            food[pid] += part
            items[pid].append({"name": p["name"], "amount": fmt(r2(part)), "shared_with": len(who)})
    sub = txn.subtotal
    out = {}
    for x in people:
        f = food[x.participant_id]
        ratio = (f / sub) if sub > 0 else (Decimal(1) / len(people) if people else Decimal(0))
        out[x.participant_id] = {"food": f, "share": r2(txn.total * ratio), "discount": r2(txn.discount * ratio),
                                 "service_charge": r2(txn.service_charge * ratio), "sst": r2(txn.sst * ratio), "items": items[x.participant_id]}
    if people and final:
        # Spread the leftover cents one at a time over diners who had food, largest remainder first;
        # a diner with no food always owes RM0.00 and no share goes below zero (#4).
        eaters = [x.participant_id for x in people if food[x.participant_id] > 0]
        if not eaters:
            eaters = [x.participant_id for x in people]
        for pid in out:
            if pid not in eaters:
                out[pid]["share"] = Decimal("0.00")
        exact = {pid: (txn.total * food[pid] / sub) if sub > 0 else txn.total / len(eaters) for pid in eaters}
        diff = txn.total - sum((out[pid]["share"] for pid in eaters), Decimal(0))
        step = Decimal("0.01") if diff > 0 else Decimal("-0.01")
        order = sorted(eaters, key=lambda pid: exact[pid] - out[pid]["share"], reverse=diff > 0)
        i = 0
        while diff != 0 and order:
            pid = order[i % len(order)]
            if step < 0 and out[pid]["share"] <= 0:
                i += 1
                if i > len(order) * 1000:
                    break
                continue
            out[pid]["share"] += step
            diff -= step
            i += 1
    return out


# ---------------------------------------------------------------- endpoints
def create(db: Session, receipt_token: str) -> dict:
    txn = db.scalar(select(Transaction).where(Transaction.receipt_token == (receipt_token or "").strip().lower()))
    if txn is None:
        raise NotFound("Receipt not found.")
    if txn.status != "Paid":
        raise Conflict("A voided or refunded bill cannot be split.")
    s = db.scalar(select(BillSplit).where(BillSplit.txn_id == txn.txn_id))
    if s is None:
        s = BillSplit(txn_id=txn.txn_id, token=new_token(), expires_at=clock.now() + timedelta(hours=VALID_HOURS), status="Open")
        db.add(s)
        db.commit()
    return {"split_token": s.token, "expires_at": s.expires_at.astimezone(clock.MY_TZ).isoformat(timespec="seconds")}


def view(db: Session, token: str, me: str | None = None) -> dict:
    s = _split(db, token)
    txn = _txn(db, s)
    people = _people(db, s)
    portions = _portions(db, txn)
    claims = _claims(db, s)
    sh = shares(txn, people, portions, claims, final=False)
    names = {p.participant_id: p.name for p in people}
    payer = next((p for p in people if p.receipt_token == txn.receipt_token), None)
    me_p = next((p for p in people if me and p.receipt_token == me.strip().lower()), None)
    rows = []
    for p in portions:
        who = claims.get((p["order_id"], p["item_id"], p["portion_no"]), [])
        rows.append({**{k: p[k] for k in ("order_id", "item_id", "portion_no", "name", "is_reward")}, "price": fmt(p["price"]),
                     "claimed_by": [{"participant_id": w, "name": names[w]} for w in who],
                     "each": fmt(r2(p["price"] / len(who))) if who else None})
    orders = sorted({p["order_id"] for p in portions})
    table = payment_service.txn_out(db, txn, full=False)["table_label"]
    return {"status": s.status, "expires_at": s.expires_at.astimezone(clock.MY_TZ).isoformat(timespec="seconds"),
            "total": fmt(txn.total), "table_label": table, "orders": orders, "payer": payer and payer.name,
            "participants": [{"participant_id": p.participant_id, "name": p.name, "is_payer": p is payer,
                              "share": fmt(p.share_amount if s.status == "Completed" else sh[p.participant_id]["share"])} for p in people],
            "portions": rows, "all_claimed": all(r["claimed_by"] for r in rows),
            "unclaimed": [r["name"] for r in rows if not r["claimed_by"]],
            "me": me_p and {"participant_id": me_p.participant_id, "name": me_p.name, "is_payer": me_p is payer,
                            "share_so_far": fmt(sh[me_p.participant_id]["share"]), "receipt_token": me_p.receipt_token}}


def join(db: Session, token: str, data: JoinIn) -> dict:
    s = _split(db, token, lock=True)
    _open(s)
    taken = db.scalar(select(SplitParticipant).where(SplitParticipant.split_id == s.split_id,
                                                     func.lower(SplitParticipant.name) == data.name.lower()))
    if taken:
        first = taken.name.split()[0]
        raise Conflict(f"{taken.name} is already in this split. Add an initial, for example {first} A.",
                       {"name": f"{taken.name} is taken. Try {first} A."})
    txn = _txn(db, s)
    is_payer = (data.payer_token or "").strip().lower() == txn.receipt_token
    if is_payer and any(p.receipt_token == txn.receipt_token for p in _people(db, s)):
        raise Conflict("You have already joined this split.")
    p = SplitParticipant(split_id=s.split_id, name=data.name, receipt_token=txn.receipt_token if is_payer else new_token())
    db.add(p)
    db.commit()
    return {"participant_receipt_token": p.receipt_token, "participant_id": p.participant_id}


def _me(db: Session, s: BillSplit, ptoken: str) -> SplitParticipant:
    p = db.scalar(select(SplitParticipant).where(SplitParticipant.split_id == s.split_id,
                                                 SplitParticipant.receipt_token == (ptoken or "").strip().lower()))
    if p is None:
        raise NotAllowed("Join the split first.")
    return p


def _valid(db: Session, s: BillSplit, claims: list[Portion]) -> None:
    keys = {(p["order_id"], p["item_id"], p["portion_no"]) for p in _portions(db, _txn(db, s))}
    if any((c.order_id, c.item_id, c.portion_no) not in keys for c in claims):
        raise ValidationFailed({"claims": "One of the dishes is not on this bill."})


# replaces that diner's ticks
def set_claims(db: Session, token: str, data: ClaimsIn) -> dict:
    s = _split(db, token, lock=True)
    _open(s)
    p = _me(db, s, data.participant_receipt_token)
    _valid(db, s, data.claims)
    db.execute(delete(SplitClaim).where(SplitClaim.participant_id == p.participant_id))
    for c in {(c.order_id, c.item_id, c.portion_no) for c in data.claims}:
        db.add(SplitClaim(participant_id=p.participant_id, order_id=c[0], item_id=c[1], portion_no=c[2]))
    db.commit()
    return view(db, token, data.participant_receipt_token)


# payer only: add a diner without a phone, remove someone, edit any claim
def payer_add(db: Session, token: str, data: PayerIn) -> dict:
    s = _split(db, token)
    _payer_check(db, s, data.payer_token)
    try:
        body = JoinIn(name=data.name or "")
    except PydanticValidationError as e:              # empty or too long name: 400 on the name field, not a 500 (#22)
        raise ValidationFailed({"name": e.errors()[0]["msg"].removeprefix("Value error, ")})
    return join(db, token, body)


def payer_remove(db: Session, token: str, data: PayerIn) -> dict:
    s = _split(db, token, lock=True)
    _open(s)
    _payer_check(db, s, data.payer_token)
    p = db.get(SplitParticipant, data.participant_id or 0)
    if p is None or p.split_id != s.split_id:
        raise NotFound("Diner not found.")
    if p.receipt_token == _txn(db, s).receipt_token:
        raise Conflict("The payer cannot be removed.")
    db.execute(delete(SplitClaim).where(SplitClaim.participant_id == p.participant_id))
    db.delete(p)
    db.commit()
    return {"message": f"{p.name} removed"}


def payer_assign(db: Session, token: str, data: PayerIn) -> dict:
    s = _split(db, token, lock=True)
    _open(s)
    _payer_check(db, s, data.payer_token)
    p = db.get(SplitParticipant, data.participant_id or 0)
    if p is None or p.split_id != s.split_id or data.portion is None:
        raise ValidationFailed({"participant_id": "Choose a diner."})
    _valid(db, s, [data.portion])
    key = dict(participant_id=p.participant_id, order_id=data.portion.order_id, item_id=data.portion.item_id, portion_no=data.portion.portion_no)
    existing = db.get(SplitClaim, key)
    if data.on and existing is None:
        db.add(SplitClaim(**key))
    elif not data.on and existing is not None:
        db.delete(existing)
    db.commit()
    return {"message": "Saved"}


# 409 until every portion has a claimant; computes and locks the shares
def complete(db: Session, token: str, payer_token: str) -> dict:
    s = _split(db, token, lock=True)
    _open(s)
    _payer_check(db, s, payer_token)
    v = view(db, token)
    if not v["all_claimed"]:
        raise Conflict(f"{len(v['unclaimed'])} {'portion is' if len(v['unclaimed']) == 1 else 'portions are'} not claimed",
                       hint="Unclaimed: " + ", ".join(v["unclaimed"]))
    txn = _txn(db, s)
    people = _people(db, s)
    sh = shares(txn, people, _portions(db, txn), _claims(db, s))
    for p in people:
        p.share_amount = sh[p.participant_id]["share"]
    s.status = "Completed"
    db.commit()
    return {"message": "Split completed", "shares": {p.name: fmt(p.share_amount) for p in people}}


def my_receipt(db: Session, ptoken: str) -> dict:
    p = db.scalar(select(SplitParticipant).where(SplitParticipant.receipt_token == (ptoken or "").strip().lower()))
    if p is None:
        raise NotFound("Receipt not found.")
    s = db.get(BillSplit, p.split_id)
    txn = _txn(db, s)
    people = _people(db, s)
    sh = shares(txn, people, _portions(db, txn), _claims(db, s), final=s.status == "Completed")[p.participant_id]
    payer = next((x for x in people if x.receipt_token == txn.receipt_token), None)
    rc = payment_service.txn_out(db, txn, full=False)
    return {"status": s.status, "split_token": s.token, "name": p.name, "is_payer": p is payer, "payer": payer and payer.name,
            "share": fmt(p.share_amount if p.share_amount is not None else sh["share"]), "items": sh["items"],
            "discount": fmt(sh["discount"]), "service_charge": fmt(sh["service_charge"]), "sst": fmt(sh["sst"]),
            "voucher_code": rc["voucher_code"], "service_charge_rate": rc["service_charge_rate"], "sst_rate": rc["sst_rate"],
            "total": fmt(txn.total), "table_label": rc["table_label"],
            "everyone": [{"name": x.name, "share": fmt(x.share_amount) if x.share_amount is not None else None,
                          "is_payer": x is payer, "is_me": x is p} for x in people]}
