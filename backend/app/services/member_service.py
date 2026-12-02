"""Module 6 – Membership and points (Leong Zheng Yang). FR-MB-01..04.

Points are never money: 1 point per RM1 paid (rounded down), exchanged only for
reward dishes, never below 0.
"""
import re

from sqlalchemy import text, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.models.membership import Member, PointsMovement
from app.models.menu import MenuItem
from app.models.orders import Order, OrderItem
from app.models.shared import Staff
from app.repositories import menu_repo, order_repo
from app.schemas.membership import AdjustIn, MemberIn, RedeemIn, clean_phone
from app.services import inventory_service, photo_storage, table_service
from app.services.inventory_service import InsufficientStock

ORDER_RE = re.compile(r"Order #(\d+)")


def phone_text(p: str) -> str:
    """0123456789 → 012-345 6789, 01123456789 → 011-2345 6789"""
    return f"{p[:3]}-{p[3:6]} {p[6:]}" if len(p) == 10 else f"{p[:3]}-{p[3:7]} {p[7:]}"


def brief(m: Member) -> dict:
    return {"member_id": m.member_id, "name": m.name, "phone": phone_text(m.phone), "points": m.points, "status": m.status}


def by_phone(db: Session, phone: str) -> Member | None:
    return db.scalar(select(Member).where(Member.phone == clean_phone(phone)))


def _get(db: Session, member_id: int) -> Member:
    m = db.get(Member, member_id)
    if m is None:
        raise NotFound("Member not found.")
    return m


# FR-MB-02 – name or any part of the phone number
def search(db: Session, q: str | None) -> list[dict]:
    stmt = select(Member).order_by(Member.status, Member.name)
    q = (q or "").strip()
    if q:
        digits = re.sub(r"\D", "", q)
        conds = [Member.name.ilike(f"%{q}%")]
        if digits and re.fullmatch(r"[\d\s+\-()]+", q):      # phone match only for phone-like queries (#8)
            conds.append(Member.phone.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    return [brief(m) for m in db.scalars(stmt.limit(50))]


def join_undone(db: Session, m: Member | None) -> bool:
    """D57: this member joined while paying and that payment was voided – treated as not a member."""
    if m is None or m.status == "Active" or m.joined_txn_id is None:
        return False
    st = db.execute(text("select status from transaction where txn_id=:t"), {"t": m.joined_txn_id}).scalar()
    return st == "Voided"


def _revive(db: Session, m: Member, name: str, email: str | None) -> Member:
    """Reuse the row of a member whose join was undone by a void (phone is unique)."""
    m.name, m.email, m.status, m.joined_at = name, email, "Active", clock.today()
    m.deactivated_at = m.deactivated_by = m.joined_txn_id = None
    return m


def _dup(db: Session, phone: str, member_id: int | None = None):
    other = db.scalar(select(Member).where(Member.phone == phone))
    if other and other.member_id != member_id and not join_undone(db, other):
        raise Conflict(f"Already registered to {other.name}.", {"phone": f"Already registered to {other.name}."},
                       member_id=other.member_id, member_name=other.name)


# FR-MB-01
def register(db: Session, data: MemberIn) -> dict:
    _dup(db, data.phone)
    old = by_phone(db, data.phone)
    if old is not None and join_undone(db, old):
        m = _revive(db, old, data.name, data.email)
    else:
        m = Member(name=data.name, phone=data.phone, email=data.email, points=0, status="Active", joined_at=clock.today())
        db.add(m)
    db.commit()
    return {"message": "Member registered", "member": brief(m)}


# FR-MB-03
def update(db: Session, member_id: int, data: MemberIn) -> dict:
    m = _get(db, member_id)
    _dup(db, data.phone, member_id)
    m.name, m.phone, m.email = data.name, data.phone, data.email
    db.commit()
    return {"message": "Member saved", "member": brief(m)}


# FR-MB-04 – never deleted; inactive members cannot earn or redeem
def set_status(db: Session, member_id: int, active: bool, staff: Staff) -> dict:
    m = _get(db, member_id)
    m.status = "Active" if active else "Inactive"
    m.deactivated_at, m.deactivated_by = (None, None) if active else (clock.now(), staff.staff_id)
    db.commit()
    return {"message": f"{m.name} {'reactivated' if active else 'deactivated'}"}


def _receipt_nos(db: Session, txn_ids: list[int]) -> dict[int, str]:
    if not txn_ids:
        return {}
    from app.services.payment_service import receipt_no_map
    return receipt_no_map(db, txn_ids)


# FR-MB-02 – details + points history (newest first, balance after each line)
def detail(db: Session, member_id: int) -> dict:
    m = _get(db, member_id)
    moves = list(db.scalars(select(PointsMovement).where(PointsMovement.member_id == member_id)
                            .order_by(PointsMovement.movement_id.desc())))
    nos = _receipt_nos(db, [p.txn_id for p in moves if p.txn_id])
    bal = m.points
    hist = []
    for p in moves:
        o = ORDER_RE.search(p.reason or "")
        if p.type == "Earn":
            what = "Earned"
        elif p.type == "Redeem":
            what = f"Redeemed: {(p.reason or '').split(' · ')[0]}"
        else:
            what = p.reason or "Adjusted"
        hist.append({"date": p.created_at.astimezone(clock.MY_TZ).strftime("%-d %b %Y"), "what": what,
                     "bill": nos.get(p.txn_id) if p.txn_id else (f"Order #{o.group(1)}" if o else None),
                     "points": p.points, "after": bal})
        bal -= p.points
    by = menu_repo.staff_name(db, m.deactivated_by)
    return {**brief(m), "phone_raw": m.phone, "email": m.email, "since": m.joined_at.strftime("%-d %b %Y"),
            "deactivated_at": m.deactivated_at and m.deactivated_at.astimezone(clock.MY_TZ).strftime("%-d %b %Y"),
            "deactivated_by": by, "history": hist}


# FR-MB-03 – owner adjustment, with a reason; never below 0
def adjust(db: Session, member_id: int, data: AdjustIn, staff: Staff) -> dict:
    m = db.scalar(select(Member).where(Member.member_id == member_id).with_for_update())
    if m is None:
        raise NotFound("Member not found.")
    if m.status != "Active":
        raise Conflict(f"{m.name} is inactive. Reactivate the member first.")
    if m.points + data.points < 0:
        raise ValidationFailed({"points": "Balance can't go below 0."})
    m.points += data.points
    db.add(PointsMovement(member_id=m.member_id, type="Adjust", points=data.points,
                          reason=f"Adjusted by {staff.name}: {data.reason}"[:100], created_at=clock.now()))
    db.commit()
    return {"message": "Points adjusted", "points": m.points}


# FR-MB-03 – reward dishes for a member
def rewards(db: Session, member_id: int | None) -> list[dict]:
    pts = _get(db, member_id).points if member_id else None
    rows = db.scalars(select(MenuItem).where(MenuItem.status == "Active", MenuItem.reward_points.is_not(None))
                      .order_by(MenuItem.reward_points, MenuItem.name))
    return [{"item_id": d.item_id, "name": d.name, "category": d.category.name, "cost": d.reward_points,
             "thumb_url": photo_storage.thumb_url(d.photo_url), "is_available": d.is_available,
             "affordable": pts is None or pts >= d.reward_points,
             "points_missing": 0 if pts is None else max(0, d.reward_points - pts)} for d in rows]


# FR-MB-03 – redeem: points deducted at once; the dish becomes its own Confirmed order at RM0.00 (Reward)
def redeem(db: Session, member_id: int, data: RedeemIn, staff: Staff) -> dict:
    m = db.scalar(select(Member).where(Member.member_id == member_id).with_for_update())
    if m is None:
        raise NotFound("Member not found.")
    if m.status != "Active":
        raise Conflict(f"{m.name} is inactive and cannot redeem.")
    d = db.get(MenuItem, data.item_id)
    if d is None or d.status != "Active" or not d.reward_points:
        raise ValidationFailed({"item_id": "Choose a reward dish."})
    if not d.is_available:
        raise Conflict(f"{d.name} is sold out today. Choose another reward.")
    t = table_service.get(db, data.table_id)
    if m.points < d.reward_points:
        miss = d.reward_points - m.points
        raise Conflict("Not enough points", hint=f"Need {miss:,} more. Choose another reward.", points_missing=miss)
    existing = order_repo.unpaid_billable(db, t.table_id)
    now = clock.now()
    o = Order(table_id=t.table_id, status="Confirmed", payment_method=existing[-1].payment_method if existing else "Cash",
              confirmed_by=staff.staff_id, confirmed_at=now, created_at=now)
    o.items = [OrderItem(item_id=d.item_id, quantity=1, unit_price=0, is_reward=True)]
    order_repo.add(db, o)
    try:
        inventory_service.deduct_for_order(db, o, staff.staff_id)
    except InsufficientStock as e:
        db.rollback()
        raise Conflict(e.message, hint=e.hint)
    m.points -= d.reward_points
    db.add(PointsMovement(member_id=m.member_id, type="Redeem", points=-d.reward_points,
                          reason=f"{d.name} reward · Order #{o.order_id}", created_at=now))
    db.commit()
    return {"message": f"Reward added to {t.label}", "dish": d.name, "table_label": t.label, "points": m.points,
            "order_id": o.order_id}


def points_after_payment(db: Session, m: Member | None, pts: int, txn_id: int) -> int:
    """Adds the points worked out by the bill (owner's rate, dishes that earn points).
    Called inside record_payment's DB transaction."""
    if m is None or m.status != "Active":
        return 0
    if pts > 0:
        m.points += pts
        db.add(PointsMovement(member_id=m.member_id, txn_id=txn_id, type="Earn", points=pts, created_at=clock.now()))
    return pts


def join_at_payment(db: Session, name: str, phone: str) -> Member:
    """A customer joins while paying (Pay page or Take payment). The membership fee, if the
    owner set one, is on the same bill. Runs inside record_payment's DB transaction."""
    data = MemberIn(name=name, phone=phone)
    _dup(db, data.phone)
    old = by_phone(db, data.phone)
    if old is not None and join_undone(db, old):
        m = _revive(db, old, data.name, None)
    else:
        m = Member(name=data.name, phone=data.phone, email=None, points=0, status="Active", joined_at=clock.today())
        db.add(m)
    db.flush()
    return m


def count_active(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Member).where(Member.status == "Active"))

