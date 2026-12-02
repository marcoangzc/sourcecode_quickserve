from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.core.money import _parse
from app.schemas.common import Money, MyTime, Out


class CategoryIn(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Category name is required.")
        if len(v) > 40:
            raise ValueError("Category name must be 40 characters or fewer.")
        return v


class CategoryOut(Out):
    category_id: int
    name: str


class RecipeLineIn(BaseModel):
    ingredient_id: int | None = None
    qty_used: Decimal

    @field_validator("ingredient_id", mode="before")
    @classmethod
    def _i(cls, v):
        if v in (None, ""):
            raise ValueError("Choose an ingredient.")      # a line left at "Choose…" (#21)
        return v

    @field_validator("qty_used", mode="before")
    @classmethod
    def _q(cls, v):
        try:
            d = _parse(v)
        except ValueError:
            raise ValueError("Enter more than 0.")
        if d <= 0:
            raise ValueError("Enter more than 0.")       # board wording
        return d


class MenuItemIn(BaseModel):
    category_id: int | None = Field(default=None, validate_default=True)
    name: str
    price: Money | None = Field(default=None, validate_default=True)
    description: str | None = None
    reward_points: int | None = None
    is_spicy: bool = False            # "Spicy (shows a fire icon)"
    earns_points: bool = True         # "Earns points" – off: buying it gives no member points
    is_available: bool = True         # "Available as soon as it is saved" (used on create)
    recipe: list[RecipeLineIn] = []

    @field_validator("category_id")
    @classmethod
    def _c(cls, v):
        if v is None:
            raise ValueError("Choose a category.")
        return v

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a dish name.")
        if len(v) > 80:
            raise ValueError("Use 80 characters or fewer.")
        return v

    @field_validator("price", mode="before")
    @classmethod
    def _p_parse(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return _parse(v)

    @field_validator("price")
    @classmethod
    def _p(cls, v):
        if v is None or v <= 0:
            raise ValueError("Enter a price above RM0.00.")      # board wording
        if v > Decimal("999999.99"):
            raise ValueError("Enter a price below RM1,000,000.")
        return v

    @field_validator("description")
    @classmethod
    def _d(cls, v):
        v = (v or "").strip() or None
        if v and len(v) > 200:
            raise ValueError("Use 200 characters or fewer.")
        return v

    @field_validator("reward_points")
    @classmethod
    def _rp(cls, v):
        if v is not None and v <= 0:
            raise ValueError("Enter more than 0, or leave it empty.")
        return v

    @field_validator("recipe")
    @classmethod
    def _r(cls, v):
        ids = [r.ingredient_id for r in v if r.ingredient_id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("Each ingredient can appear only once in the recipe.")
        return v


class RecipeLineOut(BaseModel):
    ingredient_id: int
    name: str
    unit: str
    qty_used: str


class MenuItemOut(BaseModel):
    item_id: int
    category_id: int
    category: str
    name: str
    price: Money
    description: str | None
    photo_url: str | None
    thumb_url: str | None
    photo_status: str                 # None | Pending (a new photo waits) | Live
    photo_note: str | None = None
    pending_photo_url: str | None = None
    pending_thumb_url: str | None = None
    pending_by: str | None = None     # "From Aina, today 2:14 pm"
    pending_at: MyTime | None = None
    reward_points: int | None
    is_spicy: bool = False
    earns_points: bool = True
    is_available: bool
    status: str
    is_best_seller: bool = False
    plates_left: int | None = None
    recipe_count: int = 0
    recipe: list[RecipeLineOut] | None = None


class AvailabilityLine(BaseModel):
    item_id: int
    is_available: bool


class AvailabilityIn(BaseModel):
    items: list[AvailabilityLine]


class PhotoRejectIn(BaseModel):
    reason: str

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Reason is required so the cashier knows what to fix.")
        if len(v) > 100:
            raise ValueError("Reason must be 100 characters or fewer.")
        return v


class PublicDish(BaseModel):
    item_id: int
    name: str
    price: Money
    description: str | None
    thumb_url: str | None
    photo_url: str | None
    is_available: bool
    is_best_seller: bool
    is_spicy: bool = False


class PublicCategory(BaseModel):
    category_id: int
    name: str
    dishes: list[PublicDish]
