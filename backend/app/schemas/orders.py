from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import Money, MyTime


class LineIn(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=20)
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip() or None
        if v and len(v) > 100:
            raise ValueError("Use 100 characters or fewer.")
        return v


class OrderIn(BaseModel):
    table_token: str
    payment_method: Literal["Online", "Cash"]
    items: list[LineIn]

    @field_validator("items")
    @classmethod
    def _i(cls, v):
        if not v:
            raise ValueError("Add at least one dish.")
        return v


class ItemsIn(BaseModel):
    items: list[LineIn]

    @field_validator("items")
    @classmethod
    def _i(cls, v):
        if not v:
            raise ValueError("Keep at least one dish, or reject the order instead.")
        return v


class ReasonIn(BaseModel):
    reason: str

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Choose a reason.")
        if len(v) > 100:
            raise ValueError("Use 100 characters or fewer.")
        return v


class LineOut(BaseModel):
    item_id: int
    name: str
    quantity: int
    unit_price: Money
    line_total: Money
    note: str | None
    is_reward: bool
    was_quantity: int | None = None      # before staff changed it (customer "Changed by staff")
    was_total: Money | None = None


class OrderOut(BaseModel):
    order_id: int
    table_id: int
    table_label: str
    area: str
    status: str
    payment_method: str
    reason: str | None
    created_at: MyTime
    confirmed_at: MyTime | None
    confirmed_by: str | None
    served_at: MyTime | None
    minutes: int                  # since the order was sent
    lines: list[LineOut]
    removed: list[LineOut] = []   # lines staff removed when editing
    subtotal: Money
    total: Money                  # incl. service charge and SST
    was_total: Money | None = None
    is_reward: bool = False
    changed: bool = False
