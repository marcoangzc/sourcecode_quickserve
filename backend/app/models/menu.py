"""Module 1 – Menu (Ang Zi Chen): categories, dishes and their recipes."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class MenuCategory(Base):
    __tablename__ = "menu_category"
    category_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)


class MenuItem(Base):
    __tablename__ = "menu_item"
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("menu_category.category_id"))
    name: Mapped[str] = mapped_column(String(80))    # unique among Active dishes only (03_menu_name.sql, #21)
    price: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    description: Mapped[str | None] = mapped_column(String(200))
    photo_url: Mapped[str | None] = mapped_column(String(255))
    photo_status: Mapped[str] = mapped_column(Text, default="None")      # None | Pending | Live
    photo_note: Mapped[str | None] = mapped_column(String(100))          # ADDED: reject reason
    pending_photo_url: Mapped[str | None] = mapped_column(String(255))   # ADDED: photo waiting for approval
    pending_photo_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))   # ADDED
    pending_photo_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # ADDED
    is_spicy: Mapped[bool] = mapped_column(Boolean, default=False)       # ADDED: fire icon
    earns_points: Mapped[bool] = mapped_column(Boolean, default=True)    # ADDED: buying it gives points
    reward_points: Mapped[int | None] = mapped_column(Integer)           # null = not a reward dish
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)    # false = "Sold out today"
    status: Mapped[str] = mapped_column(Text, default="Active")          # Active | Inactive

    category: Mapped[MenuCategory] = relationship(lazy="joined")
    recipe: Mapped[list["Recipe"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class Recipe(Base):
    __tablename__ = "recipe"
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_item.item_id"), primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredient.ingredient_id"), primary_key=True)
    qty_used: Mapped[Decimal] = mapped_column(Numeric(8, 2))             # per serving

    ingredient: Mapped["Ingredient"] = relationship(lazy="joined")  # noqa: F821


from app.models.inventory import Ingredient  # noqa: E402,F401
