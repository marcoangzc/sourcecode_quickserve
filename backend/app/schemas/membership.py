import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.money import _parse

PHONE_RE = re.compile(r"^01[0-9]{8,9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_MSG = "Enter a Malaysian mobile number, for example 012-345 6789."


def clean_phone(v: str | None) -> str:
    """'012-345 6789', '+6012 345 6789' → '0123456789' (stored as digits only)."""
    d = re.sub(r"\D", "", v or "")
    return d[1:] if d.startswith("60") else d


class MemberIn(BaseModel):
    name: str
    phone: str
    email: str | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter the member's name.")
        if len(v) > 80:
            raise ValueError("Use 80 characters or fewer.")
        return v

    @field_validator("phone")
    @classmethod
    def _p(cls, v):
        d = clean_phone(v)
        if not PHONE_RE.match(d):
            raise ValueError(PHONE_MSG)
        return d

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        v = (v or "").strip() or None
        if v and (len(v) > 100 or not EMAIL_RE.match(v)):
            raise ValueError("Enter an email like name@example.com, or leave it empty.")
        return v


class AdjustIn(BaseModel):
    points: int
    reason: str

    @field_validator("points")
    @classmethod
    def _p(cls, v):
        if v == 0:
            raise ValueError("Enter more than 0 points.")
        return v

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a reason.")
        if len(v) > 70:
            raise ValueError("Use 70 characters or fewer.")
        return v


class RedeemIn(BaseModel):
    item_id: int
    table_id: int


class VoucherIn(BaseModel):
    code: str
    discount_type: Literal["Percent", "Amount"]
    value: Decimal | None = Field(default=None, validate_default=True)
    min_bill: Decimal = Decimal(0)
    start_date: date | None = Field(default=None, validate_default=True)
    end_date: date | None = None              # null = "No end date"
    members_only: bool = False

    @field_validator("code")
    @classmethod
    def _c(cls, v):
        v = (v or "").strip().upper()
        if not v:
            raise ValueError("Enter a code, for example CNY8.")
        if not re.match(r"^[A-Z0-9]{3,20}$", v):
            raise ValueError("Use 3 to 20 letters or numbers, no spaces.")
        return v

    @field_validator("value", mode="before")
    @classmethod
    def _v(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("Enter the discount.")
        d = _parse(v)
        if d <= 0:
            raise ValueError("Enter more than 0.")
        return d

    @field_validator("min_bill", mode="before")
    @classmethod
    def _m(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return Decimal(0)
        d = _parse(v)
        if d < 0:
            raise ValueError("Enter 0 or more.")
        return d

    @field_validator("start_date")
    @classmethod
    def _s(cls, v):
        if v is None:
            raise ValueError("Choose a start date.")
        return v

    @model_validator(mode="after")
    def _rules(self):
        from app.core.errors import ValidationFailed
        errs = {}
        if self.discount_type == "Percent" and self.value is not None and self.value > 100:
            errs["value"] = "Enter 100% or less."
        if self.end_date and self.start_date and self.end_date < self.start_date:   # only when an end date is set
            errs["end_date"] = "End date is before the start date."
        if errs:
            raise ValidationFailed(errs)
        return self
