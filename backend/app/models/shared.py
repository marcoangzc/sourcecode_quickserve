"""Shared tables: staff accounts and the single settings row."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Staff(Base):
    __tablename__ = "staff"
    staff_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    login_id: Mapped[str] = mapped_column(String(30), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(Text)            # Owner | Cashier | Kitchen
    status: Mapped[str] = mapped_column(Text, default="Active")
    last_sign_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Settings(Base):
    __tablename__ = "settings"
    setting_id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    service_charge_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=0)
    sst_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=0)
    party_limit: Mapped[int | None] = mapped_column(Integer)
    hold_minutes: Mapped[int] = mapped_column(Integer, default=5)
    closed_flag_minutes: Mapped[int] = mapped_column(Integer, default=20)
    cashier_photos: Mapped[bool] = mapped_column(Boolean, default=True)
    photo_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    cashier_unavailable: Mapped[bool] = mapped_column(Boolean, default=True)   # ADDED: Staff · Permissions
    ask_still_here: Mapped[bool] = mapped_column(Boolean, default=True)        # ADDED: queue rules
    rm_per_point: Mapped[int] = mapped_column(Integer, default=1)              # ADDED: RM spent for 1 point
    membership_fee: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)  # ADDED: 0 = free to join
