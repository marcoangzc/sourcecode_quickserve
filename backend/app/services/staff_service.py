"""FR-SH-03 staff accounts: add, edit, deactivate, reactivate. Never deleted."""
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.core.security import hash_password
from app.models.shared import Staff
from app.repositories import staff_repo
from app.schemas.staff import StaffCreate, StaffUpdate

TAKEN = "Staff ID already taken"


def _get(db: Session, staff_id: int) -> Staff:
    s = staff_repo.get(db, staff_id)
    if s is None:
        raise NotFound("Staff account not found.")
    return s


def _suggest(db: Session, login_id: str) -> str:
    """First free Staff ID of the form aina2, aina3 … (board: "aina is taken. Try aina2.")."""
    n = 2
    while staff_repo.by_login_id(db, f"{login_id}{n}"):
        n += 1
    return f"{login_id}{n}"


# FR-SH-03
def create(db: Session, data: StaffCreate) -> Staff:
    if staff_repo.by_login_id(db, data.login_id):          # active AND inactive accounts count
        raise Conflict(TAKEN, {"login_id": f"{data.login_id} is taken. Try {_suggest(db, data.login_id)}."})
    s = staff_repo.add(db, Staff(name=data.name, login_id=data.login_id, role=data.role,
                                 password_hash=hash_password(data.password), status="Active"))
    db.commit()
    return s


# FR-SH-03
def update(db: Session, staff_id: int, data: StaffUpdate, me: Staff) -> Staff:
    s = _get(db, staff_id)
    if s.staff_id == me.staff_id and data.role not in (None, "Owner"):
        raise Conflict("You cannot remove the Owner role from your own account.",
                       {"role": "Keep your own account as Owner. Ask another owner to change it."})
    if data.name is not None:
        s.name = data.name
    if data.role is not None:
        s.role = data.role
    if data.password:                                   # empty password keeps the current one
        s.password_hash = hash_password(data.password)
    db.commit()
    return s


# FR-SH-03
def set_status(db: Session, staff_id: int, active: bool, me: Staff) -> Staff:
    s = _get(db, staff_id)
    if not active and s.staff_id == me.staff_id:
        raise Conflict("You cannot deactivate your own account.")
    s.status = "Active" if active else "Inactive"
    db.commit()
    return s
