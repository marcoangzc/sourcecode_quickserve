"""Sign in and "who am I" (FR-SH-01, FR-SH-02)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_staff
from app.models.shared import Staff
from app.schemas.auth import LoginIn, LoginOut, StaffBrief
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


# FR-SH-01
@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    token, staff = auth_service.login(db, body.login_id, body.password)
    return LoginOut(access_token=token, staff=StaffBrief.model_validate(staff))


# FR-SH-02 – the frontend builds the navigation from `role`
@router.get("/me", response_model=StaffBrief)
def me(staff: Staff = Depends(get_current_staff)):
    return staff
