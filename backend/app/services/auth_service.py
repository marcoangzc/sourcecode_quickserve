"""FR-SH-01 sign in, FR-SH-02 roles."""
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import BadCredentials, NotAllowed
from app.core.security import burn_time, create_access_token, verify_password
from app.repositories import staff_repo

WRONG_PAIR = "Staff ID or password is incorrect"
INACTIVE = "This account is inactive. Ask the owner to reactivate it."


# FR-SH-01
def login(db: Session, login_id: str, password: str):
    staff = staff_repo.by_login_id(db, login_id.strip())
    if staff is None:
        burn_time()                      # same response time as a wrong password
        raise BadCredentials(WRONG_PAIR)
    if not verify_password(password, staff.password_hash):
        raise BadCredentials(WRONG_PAIR)  # never say which of the two fields is wrong
    if staff.status != "Active":
        raise NotAllowed(INACTIVE)
    staff.last_sign_in = clock.now()
    db.commit()
    return create_access_token(staff.staff_id, staff.role), staff
