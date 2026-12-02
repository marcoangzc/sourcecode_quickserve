"""Module 6 – Vouchers (Leong Zheng Yang). FR-MB-01..04. Never deleted."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.money import fmt
from app.models.membership import Member, Voucher
from app.schemas.membership import VoucherIn

MONTH = "%-d %b %Y"


def _d(x: date, year=True) -> str:
    return x.strftime("%-d %b %Y" if year else "%-d %b")


def status(v: Voucher, today: date) -> str:
    if v.status != "Active":
        return "Deactivated"
    if v.end_date and v.end_date < today:
        return "Expired"
    return "Active"


def describe(v: Voucher) -> str:
    off = f"{v.value.normalize():f}% off" if v.discount_type == "Percent" else f"RM{fmt(v.value)} off"
    return off + (", members only" if v.members_only else "")


def valid_text(v: Voucher) -> str:
    if v.end_date is None:
        return "No end date"
    s, e = v.start_date, v.end_date
    if s.year == e.year and s.month == e.month:
        return f"{s.day} to {_d(e)}"
    if s.year == e.year:
        return f"{_d(s, False)} to {_d(e)}"
    return f"{_d(s)} to {_d(e)}"


def used_counts(db: Session) -> dict[int, int]:
    rows = db.execute(text("select voucher_id, count(*) from transaction where voucher_id is not null and status <> 'Voided' group by voucher_id")).all()
    return {r[0]: r[1] for r in rows}


def out(v: Voucher, used: dict, today: date) -> dict:
    return {"voucher_id": v.voucher_id, "code": v.code, "discount_type": v.discount_type, "value": fmt(v.value),
            "min_bill": fmt(v.min_bill), "start_date": v.start_date.isoformat(), "end_date": v.end_date and v.end_date.isoformat(),
            "members_only": v.members_only, "status": status(v, today), "describe": describe(v), "valid": valid_text(v),
            "used": used.get(v.voucher_id, 0)}


def by_code(db: Session, code: str) -> Voucher | None:
    return db.scalar(select(Voucher).where(func.upper(Voucher.code) == (code or "").strip().upper()))


# FR-MB-02 (list for the owner)
def list_vouchers(db: Session) -> dict:
    today, used = clock.today(), used_counts(db)
    rows = [out(v, used, today) for v in db.scalars(select(Voucher).order_by(Voucher.voucher_id))]
    order = {"Active": 0, "Expired": 1, "Deactivated": 2}
    rows.sort(key=lambda r: order[r["status"]])
    members = db.scalar(select(func.count()).select_from(Member).where(Member.status == "Active"))
    return {"vouchers": rows, "members": members}


def _get(db: Session, voucher_id: int) -> Voucher:
    v = db.get(Voucher, voucher_id)
    if v is None:
        raise NotFound("Voucher not found.")
    return v


def _unique(db: Session, code: str, voucher_id: int | None = None):
    other = by_code(db, code)
    if other and other.voucher_id != voucher_id:      # unique for ever, incl. expired and deactivated
        raise Conflict(f"{code} already exists.", {"code": f"{code} already exists. Choose another code."})


# FR-MB-01
def create(db: Session, data: VoucherIn) -> dict:
    _unique(db, data.code)
    v = Voucher(**data.model_dump(), status="Active")
    db.add(v)
    db.commit()
    return {"message": "Voucher created", "voucher": out(v, {}, clock.today())}


# FR-MB-03
def update(db: Session, voucher_id: int, data: VoucherIn) -> dict:
    v = _get(db, voucher_id)
    _unique(db, data.code, voucher_id)
    for k, val in data.model_dump().items():
        setattr(v, k, val)
    db.commit()
    return {"message": "Voucher saved", "voucher": out(v, used_counts(db), clock.today())}


# FR-MB-04 – never deleted
def set_status(db: Session, voucher_id: int, active: bool) -> dict:
    v = _get(db, voucher_id)
    v.status = "Active" if active else "Inactive"
    db.commit()
    return {"message": f"{v.code} {'reactivated' if active else 'deactivated'}"}


# FR-MB-02 – look a code up at the counter
def search(db: Session, code: str) -> dict:
    v = by_code(db, code)
    if v is None:
        raise NotFound("No voucher with this code.")
    return out(v, used_counts(db), clock.today())


def check(db: Session, code: str, subtotal: Decimal, member: Member | None, joining: bool = False) -> Voucher:
    """Is this voucher usable on this bill? Raises a field error on `voucher_code` (bill unchanged).
    joining: the customer joins as a member on this bill, so members-only vouchers apply (#50)."""
    v = by_code(db, code)
    c = (code or "").strip().upper()
    today = clock.today()
    if v is None:
        raise ValidationFailed({"voucher_code": f"No voucher {c}. Check the code and try again."})
    if v.status != "Active":
        raise ValidationFailed({"voucher_code": f"{v.code} is no longer valid."})
    if v.end_date and v.end_date < today:
        raise ValidationFailed({"voucher_code": f"{v.code} expired on {_d(v.end_date)}."})
    if v.start_date > today:
        raise ValidationFailed({"voucher_code": f"{v.code} starts on {_d(v.start_date)}."})
    if subtotal < v.min_bill:
        raise ValidationFailed({"voucher_code": f"{v.code} needs a bill of RM{fmt(v.min_bill)} or more."})
    if v.members_only and not joining and (member is None or member.status != "Active"):
        raise ValidationFailed({"voucher_code": f"{v.code} is for members. Enter a member phone first."})
    return v
