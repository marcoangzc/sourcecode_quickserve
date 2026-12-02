"""Module 6 – Membership and vouchers (Leong Zheng Yang)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Member(Base):
    __tablename__ = "member"
    member_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(15), unique=True)      # digits only, 01xxxxxxxx
    email: Mapped[str | None] = mapped_column(String(100))
    points: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(Text, default="Active")
    joined_at: Mapped[date] = mapped_column(Date)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))    # ADDED
    deactivated_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))     # ADDED
    joined_txn_id: Mapped[int | None] = mapped_column(ForeignKey("transaction.txn_id"))  # ADDED: joined while paying (D57)


class Voucher(Base):
    __tablename__ = "voucher"
    voucher_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    discount_type: Mapped[str] = mapped_column(Text)                 # Percent | Amount
    value: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    min_bill: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)              # null = "No end date"
    members_only: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(Text, default="Active")


class PointsMovement(Base):
    __tablename__ = "points_movement"
    movement_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.member_id"))
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("transaction.txn_id"))
    type: Mapped[str] = mapped_column(Text)                          # Earn | Redeem | Adjust
    points: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
