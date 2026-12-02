"""Staff accounts (FR-SH-03). Owner only."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.repositories import staff_repo
from app.schemas.staff import StaffCreate, StaffOut, StaffUpdate
from app.services import staff_service

router = APIRouter(prefix="/api/staff", tags=["staff"])
owner = require_role("Owner")


# FR-SH-03
@router.get("", response_model=list[StaffOut])
def list_staff(db: Session = Depends(get_db), _: Staff = Depends(owner)):
    return staff_repo.list_all(db)


# FR-SH-03
@router.post("", response_model=StaffOut, status_code=201)
def create_staff(body: StaffCreate, db: Session = Depends(get_db), _: Staff = Depends(owner)):
    return staff_service.create(db, body)


# FR-SH-03
@router.patch("/{staff_id}", response_model=StaffOut)
def update_staff(staff_id: int, body: StaffUpdate, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return staff_service.update(db, staff_id, body, me)


# FR-SH-03
@router.post("/{staff_id}/deactivate", response_model=StaffOut)
def deactivate(staff_id: int, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return staff_service.set_status(db, staff_id, False, me)


# FR-SH-03
@router.post("/{staff_id}/reactivate", response_model=StaffOut)
def reactivate(staff_id: int, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return staff_service.set_status(db, staff_id, True, me)
