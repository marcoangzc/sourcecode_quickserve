from decimal import Decimal

from pydantic import BaseModel, field_validator

from app.schemas.common import Money, Out

RATE_RANGE = "Enter a rate from 0 to 20%."      # board wording (Settings · Rate out of range)


def _rate(v: Decimal) -> Decimal:
    if v < 0 or v > 20:
        raise ValueError(RATE_RANGE)
    return v


class RatesIn(BaseModel):
    service_charge_rate: Money
    sst_rate: Money

    @field_validator("service_charge_rate", "sst_rate")
    @classmethod
    def _r(cls, v):
        return _rate(v)


class QueueRulesIn(BaseModel):
    party_limit: int | None = None          # null = "Match my largest table"
    hold_minutes: int
    closed_flag_minutes: int
    ask_still_here: bool = True

    @field_validator("party_limit")
    @classmethod
    def _pl(cls, v):
        if v is not None and not 1 <= v <= 20:
            raise ValueError("Enter a limit from 1 to 20.")
        return v

    @field_validator("hold_minutes")
    @classmethod
    def _hm(cls, v):
        if not 1 <= v <= 30:
            raise ValueError("Enter 1 to 30 minutes.")
        return v

    @field_validator("closed_flag_minutes")
    @classmethod
    def _cf(cls, v):
        if not 5 <= v <= 120:
            raise ValueError("Enter 5 to 120 minutes.")
        return v


class PhotoRulesIn(BaseModel):
    """Staff · Permissions: what cashiers can do (photos + mark dishes unavailable)."""
    cashier_photos: bool
    photo_approval: bool
    cashier_unavailable: bool = True


class MembershipRulesIn(BaseModel):
    """Settings · Membership: RM spent for 1 point, and the fee to join (0 = free)."""
    rm_per_point: int
    membership_fee: Money

    @field_validator("rm_per_point", mode="before")
    @classmethod
    def _rpp_type(cls, v):
        from app.schemas.tables import _whole
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("Enter RM1 to RM1,000 for 1 point.")
        return _whole(v, "RM per point must be a whole number.")

    @field_validator("rm_per_point")
    @classmethod
    def _rpp(cls, v):
        if not 1 <= v <= 1000:
            raise ValueError("Enter RM1 to RM1,000 for 1 point.")
        return v

    @field_validator("membership_fee")
    @classmethod
    def _fee(cls, v):
        if v < 0 or v > 1000:
            raise ValueError("Enter a fee from RM0 (free) to RM1,000.")
        return v


class SettingsOut(Out):
    service_charge_rate: Money
    sst_rate: Money
    party_limit: int | None
    largest_table: int | None = None
    largest_table_label: str | None = None
    hold_minutes: int
    closed_flag_minutes: int
    ask_still_here: bool
    cashier_photos: bool
    photo_approval: bool
    cashier_unavailable: bool
    rm_per_point: int = 1
    membership_fee: Money = Decimal("0.00")


class PermissionsOut(BaseModel):
    """What a signed-in Cashier may do (read by the staff screens to hide buttons)."""
    cashier_photos: bool
    photo_approval: bool
    cashier_unavailable: bool
    membership_fee: Money = Decimal("0.00")   # Register member: remind staff to collect it
