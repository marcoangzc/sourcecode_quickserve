"""Home page summary (FR-SH-04) and the low-stock badge (FR-IN-05)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.schemas.settings import PermissionsOut
from app.services import home_service, settings_service

router = APIRouter(prefix="/api", tags=["home"])


# FR-SH-04
@router.get("/home/summary")
def summary(db: Session = Depends(get_db), staff: Staff = Depends(require_role("Owner", "Cashier"))):
    return home_service.summary(db, staff)


# FR-SH-03 – what cashiers may do, so the screens hide buttons instead of failing (the server checks too)
@router.get("/permissions", response_model=PermissionsOut)
def permissions(db: Session = Depends(get_db), _: Staff = Depends(require_role("Owner", "Cashier"))):
    return settings_service.permissions(db)


# FR-IN-05 – badge in the app bar on every staff page
@router.get("/alerts/low-stock")
def low_stock(db: Session = Depends(get_db), _: Staff = Depends(require_role("Owner", "Cashier"))):
    return home_service.low_stock(db)
