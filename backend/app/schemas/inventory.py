from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.money import _parse

Unit = Literal["g", "ml", "piece"]
WASTE_REASONS = ("Dropped", "Spoiled", "Burnt", "Dish remade", "Extra in a dish")


def _amount(v, msg="Enter a number, for example 500."):
    if v is None or (isinstance(v, str) and not v.strip()):
        raise ValueError(msg)
    try:
        return _parse(v)
    except ValueError:
        raise ValueError(msg)


class IngredientIn(BaseModel):
    name: str
    unit: Unit
    min_level: Decimal = Field(default=Decimal(0), validate_default=True)

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a name.")
        if len(v) > 60:
            raise ValueError("Use 60 characters or fewer.")
        return v

    @field_validator("min_level", mode="before")
    @classmethod
    def _m(cls, v):
        d = _amount(v, "Enter 0 or more.")
        if d < 0:
            raise ValueError("Enter 0 or more.")
        return d


class StockInIn(BaseModel):
    quantity: Decimal
    note: str | None = None          # "Supplier or note (optional)"

    @field_validator("quantity", mode="before")
    @classmethod
    def _q(cls, v):
        d = _amount(v, "Enter the quantity received.")
        if d <= 0:
            raise ValueError("Enter more than 0.")
        return d

    @field_validator("note")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip() or None
        if v and len(v) > 80:
            raise ValueError("Use 80 characters or fewer.")
        return v


class StockTakeIn(BaseModel):
    counted: Decimal
    reason: str

    @field_validator("counted", mode="before")
    @classmethod
    def _c(cls, v):
        d = _amount(v, "Enter your count.")
        if d < 0:
            raise ValueError("Enter 0 or more.")
        return d

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Choose a reason.")
        return v[:80]


class WasteIn(BaseModel):
    ingredient_id: int
    quantity: Decimal
    reason: Literal["Dropped", "Spoiled", "Burnt", "Dish remade", "Extra in a dish"]
    order_id: int | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _q(cls, v):
        d = _amount(v, "Enter how many.")
        if d <= 0:
            raise ValueError("Enter more than 0.")
        return d
