import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import MyTime, Out

Role = Literal["Owner", "Cashier", "Kitchen"]
SHORT_PASSWORD = "Use at least 8 characters."      # board wording (staff-settings)
_LOGIN_RE = re.compile(r"^[A-Za-z0-9._-]{3,30}$")


def _check_login_id(v: str) -> str:
    v = (v or "").strip()
    if not v:
        raise ValueError("Staff ID is required.")
    if not _LOGIN_RE.match(v):
        raise ValueError("Staff ID must be 3–30 letters or numbers (no spaces).")
    return v


def _check_name(v: str) -> str:
    v = (v or "").strip()
    if not v:
        raise ValueError("Name is required.")
    if len(v) > 80:
        raise ValueError("Name must be 80 characters or fewer.")
    return v


class StaffCreate(BaseModel):
    name: str
    login_id: str
    password: str
    role: Role

    _n = field_validator("name")(_check_name)
    _l = field_validator("login_id")(_check_login_id)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        if len((v or "").strip()) < 8:                  # spaces alone are not a password (#20)
            raise ValueError(SHORT_PASSWORD)
        if len(v) > 72:
            raise ValueError("Use 72 characters or fewer.")
        return v


class StaffUpdate(BaseModel):
    """Every field optional: the board's "Reset password" sends only the password."""
    name: str | None = None
    role: Role | None = None
    password: str | None = Field(default=None, description="empty keeps the current password")

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return None if v is None else _check_name(v)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if len(v.strip()) < 8:
            raise ValueError(SHORT_PASSWORD)
        if len(v) > 72:
            raise ValueError("Use 72 characters or fewer.")
        return v


class StaffOut(Out):
    staff_id: int
    name: str
    login_id: str
    role: str
    status: str
    last_sign_in: MyTime | None
