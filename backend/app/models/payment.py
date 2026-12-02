"""Module 5 – Payment and transaction (Ang Zi Chen)."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CHAR, DateTime, ForeignKey, ForeignKeyConstraint, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Transaction(Base):
    __tablename__ = "transaction"
    txn_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int | None] = mapped_column(ForeignKey("member.member_id"))
    voucher_id: Mapped[int | None] = mapped_column(ForeignKey("voucher.voucher_id"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))     # null for online payments
    subtotal: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)
    service_charge: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)
    sst: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(8, 2))              # amount actually paid (cash: after rounding)
    rounding: Mapped[Decimal] = mapped_column(Numeric(4, 2), default=0)  # ADDED: cash 5-sen rounding adjustment (−0.02…+0.02)
    method: Mapped[str] = mapped_column(Text)                         # Card | EWallet | OnlineBanking | Cash
    cash_tendered: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    membership_fee: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)   # ADDED: joined while paying
    status: Mapped[str] = mapped_column(Text, default="Paid")         # Paid | Refunded | Voided
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=0)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))         # the Owner who approved
    void_requested_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))  # ADDED
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))         # ADDED
    refunded_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))       # ADDED
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))       # ADDED
    reason: Mapped[str | None] = mapped_column(String(100))
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    receipt_token: Mapped[str] = mapped_column(CHAR(32), unique=True)


class BillSplit(Base):
    __tablename__ = "bill_split"
    split_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    txn_id: Mapped[int] = mapped_column(ForeignKey("transaction.txn_id"), unique=True)
    token: Mapped[str] = mapped_column(CHAR(32), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="Open")         # Open | Completed


class SplitParticipant(Base):
    __tablename__ = "split_participant"
    participant_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    split_id: Mapped[int] = mapped_column(ForeignKey("bill_split.split_id"))
    name: Mapped[str] = mapped_column(String(40))
    share_amount: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    receipt_token: Mapped[str] = mapped_column(CHAR(32), unique=True)


class SplitClaim(Base):
    __tablename__ = "split_claim"
    __table_args__ = (ForeignKeyConstraint(["order_id", "item_id"], ["order_item.order_id", "order_item.item_id"]),)
    participant_id: Mapped[int] = mapped_column(ForeignKey("split_participant.participant_id"), primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portion_no: Mapped[int] = mapped_column(Integer, primary_key=True)
