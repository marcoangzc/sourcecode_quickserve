from pydantic import BaseModel, field_validator

from app.schemas.common import Money, MyTime, Out


def _whole(v, msg: str):
    """"4" / 4 / 4.0 → 4; "2.5", 2.5, "abc", True → ValueError(msg) (#53)."""
    if isinstance(v, bool):
        raise ValueError(msg)
    try:
        d = float(str(v).strip())
    except ValueError:
        raise ValueError(msg)
    if d != int(d):
        raise ValueError(msg)
    return int(d)


class TableIn(BaseModel):
    label: str
    capacity: int
    area: str

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a table number, for example T16.")
        if len(v) > 10:
            raise ValueError("Use 10 characters or fewer.")
        return v

    @field_validator("capacity", mode="before")
    @classmethod
    def _cap_type(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError("Enter 1 to 20 seats.")
        return _whole(v, "Seats must be a whole number.")

    @field_validator("capacity")
    @classmethod
    def _cap(cls, v: int) -> int:
        if not 1 <= v <= 20:
            raise ValueError("Enter 1 to 20 seats.")
        return v

    @field_validator("area")
    @classmethod
    def _area(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("Choose a dining area.")
        if len(v) > 30:
            raise ValueError("Use 30 characters or fewer.")
        return v


class TableOut(Out):
    table_id: int
    label: str
    capacity: int
    area: str
    qr_token: str
    qr_link: str = ""
    qr_replaced_at: MyTime | None = None
    status: str
    live_status: str | None = None      # Free | Waiting for food | Awaiting payment (owner list)


class BillLine(BaseModel):
    item_id: int
    name: str
    quantity: int
    unit_price: Money
    line_total: Money
    note: str | None
    is_reward: bool


class BillOrder(BaseModel):
    order_id: int
    status: str
    payment_method: str
    created_at: MyTime
    confirmed_at: MyTime | None
    lines: list[BillLine]


class TableBill(BaseModel):
    """GET /api/tables/{id}/bill (FR-PY-01): the table's unpaid orders and the calculated bill."""
    table_id: int
    label: str
    area: str
    status: str
    orders: list[BillOrder]
    subtotal: Money
    service_charge_rate: Money
    sst_rate: Money
    service_charge: Money
    sst: Money
    bill_total: Money | None = None      # before 5 sen rounding (API.md §13)
    rounding: Money | None = None
    total: Money
    open_call_id: int | None = None
    # waiting at the counter: what the customer entered on the Pay page is already in the amounts above
    discount: Money | None = None
    voucher_code: str | None = None
    membership_fee: Money | None = None
    member_phone: str | None = None


class TableStatus(BaseModel):
    table_id: int
    label: str
    capacity: int
    area: str
    status: str                         # Free | Waiting for food | Awaiting payment
    minutes_waiting: int | None = None
    pending_orders: int = 0
    to_confirm: bool = False            # Waiting for food, but every order still waits for staff to confirm it
    amount: Money | None = None
    open_call_id: int | None = None
    open_call_at: MyTime | None = None
    at_counter: bool = False            # customer chose "Pay at the counter" (issue #26)
    at_counter_minutes: int | None = None


class PublicTable(BaseModel):
    table_id: int
    label: str
