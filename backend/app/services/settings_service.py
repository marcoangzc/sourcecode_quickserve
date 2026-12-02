"""Owner settings: rates (FR-PY-03), queue rules (FR-TB-06), photo rules (FR-SH-03)."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.repositories import staff_repo
from app.schemas.settings import MembershipRulesIn, PermissionsOut, PhotoRulesIn, QueueRulesIn, RatesIn, SettingsOut


def largest_table(db: Session) -> int | None:
    return db.execute(text("select max(capacity) from dining_table where status = 'Active'")).scalar()


def _largest_label(db: Session) -> str | None:
    return db.execute(text("""select label from dining_table where status = 'Active'
                              order by capacity desc, length(label), label limit 1""")).scalar()


def get(db: Session) -> SettingsOut:
    s = staff_repo.get_settings(db)
    out = SettingsOut.model_validate(s)
    out.largest_table = largest_table(db)
    out.largest_table_label = _largest_label(db)
    return out


def permissions(db: Session) -> PermissionsOut:
    s = staff_repo.get_settings(db)
    return PermissionsOut(cashier_photos=s.cashier_photos, photo_approval=s.photo_approval,
                          cashier_unavailable=s.cashier_unavailable, membership_fee=s.membership_fee or 0)


def _save(db: Session, values: dict) -> SettingsOut:
    s = staff_repo.get_settings(db, lock=True)
    for k, v in values.items():
        setattr(s, k, v)
    db.commit()
    return get(db)


# FR-PY-03
def set_rates(db: Session, data: RatesIn) -> SettingsOut:
    return _save(db, data.model_dump())


# FR-TB-06
def set_queue_rules(db: Session, data: QueueRulesIn) -> SettingsOut:
    return _save(db, data.model_dump())


# FR-SH-03
def set_photo_rules(db: Session, data: PhotoRulesIn) -> SettingsOut:
    return _save(db, data.model_dump())


# Membership: RM per point and joining fee
def set_membership(db: Session, data: MembershipRulesIn) -> SettingsOut:
    return _save(db, data.model_dump())
