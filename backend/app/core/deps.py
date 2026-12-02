"""Request dependencies: who is signed in, and is their role allowed? (FR-SH-02, NFR-09)

Every staff endpoint uses   staff = Depends(require_role("Owner", "Cashier"))
so the role is checked on the server for every request, not only hidden in React.
"""
from fastapi import Header, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import NotAllowed, NotSignedIn
from app.core.security import decode_access_token
from app.models.shared import Staff

NOT_AVAILABLE = "Not available for this account"


def get_current_staff(request: Request, db: Session = Depends(get_db)) -> Staff:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise NotSignedIn("Please sign in.")
    payload = decode_access_token(header[7:].strip())
    if not payload:
        raise NotSignedIn("Your session has ended. Please sign in again.")
    staff = db.get(Staff, int(payload["sub"]))
    if staff is None:
        raise NotSignedIn("Please sign in.")
    if staff.status != "Active":
        raise NotAllowed("This account is inactive. Ask the owner to reactivate it.")
    return staff


def require_role(*roles: str):
    """Owner can do everything; other roles only what is listed."""
    allowed = set(roles) | {"Owner"}

    def checker(staff: Staff = Depends(get_current_staff)) -> Staff:
        if staff.role not in allowed:
            raise NotAllowed(NOT_AVAILABLE)
        return staff

    return checker


def device_id(x_device_id: str | None = Header(default=None)):
    """Customer phone's random device id (X-Device-Id header, a UUID kept in localStorage).
    Missing or malformed → None: every customer page still works without it."""
    import uuid
    try:
        return uuid.UUID((x_device_id or "").strip()) if x_device_id else None
    except ValueError:
        return None
