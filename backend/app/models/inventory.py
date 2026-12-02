"""Module 2 – Ingredient inventory (Leong Zheng Yang)."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Ingredient(Base):
    __tablename__ = "ingredient"
    ingredient_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    unit: Mapped[str] = mapped_column(Text)                         # g | ml | piece
    current_stock: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    min_level: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)   # 0 = no low-stock alert


class StockMovement(Base):
    __tablename__ = "stock_movement"
    movement_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredient.ingredient_id"))
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.staff_id"))
    type: Mapped[str] = mapped_column(Text)            # StockIn | Usage | Restore | Waste | Adjust
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2))   # signed: + adds, - removes
    reason: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
