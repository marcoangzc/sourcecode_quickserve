"""Database queries for staff accounts (no business rules here)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.shared import Settings, Staff


def by_login_id(db: Session, login_id: str) -> Staff | None:
    return db.scalar(select(Staff).where(func.lower(Staff.login_id) == login_id.lower()))


def get(db: Session, staff_id: int) -> Staff | None:
    return db.get(Staff, staff_id)


def list_all(db: Session) -> list[Staff]:
    # active accounts first, in the order they were made (board: Mei Ling, Aina, Kumar, Kitchen tablet, Farah)
    return list(db.scalars(select(Staff).order_by(Staff.status, Staff.staff_id)))


def add(db: Session, staff: Staff) -> Staff:
    db.add(staff)
    db.flush()
    return staff


def get_settings(db: Session, lock: bool = False) -> Settings:
    q = select(Settings).where(Settings.setting_id == 1)
    if lock:
        q = q.with_for_update()
    s = db.scalar(q)
    if s is None:                      # fresh install without seed data
        s = Settings(setting_id=1, service_charge_rate=0, sst_rate=0, party_limit=None, hold_minutes=5,
                     closed_flag_minutes=20, cashier_photos=True, photo_approval=False)
        db.add(s)
        db.flush()
    return s
