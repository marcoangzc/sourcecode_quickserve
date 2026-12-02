"""Owner settings (FR-PY-03, FR-TB-06, FR-SH-03)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.schemas.settings import MembershipRulesIn, PhotoRulesIn, QueueRulesIn, RatesIn, SettingsOut
from app.services import settings_service

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_role("Owner"))])


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return settings_service.get(db)


# FR-PY-03
@router.put("/rates", response_model=SettingsOut)
def rates(body: RatesIn, db: Session = Depends(get_db)):
    return settings_service.set_rates(db, body)


# FR-TB-06
@router.put("/queue-rules", response_model=SettingsOut)
def queue_rules(body: QueueRulesIn, db: Session = Depends(get_db)):
    return settings_service.set_queue_rules(db, body)


# FR-SH-03
@router.put("/photo-rules", response_model=SettingsOut)
def photo_rules(body: PhotoRulesIn, db: Session = Depends(get_db)):
    return settings_service.set_photo_rules(db, body)


# Membership: points rate and joining fee
@router.put("/membership", response_model=SettingsOut)
def membership(body: MembershipRulesIn, db: Session = Depends(get_db)):
    return settings_service.set_membership(db, body)
