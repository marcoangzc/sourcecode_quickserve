"""Module 4 – Tables, waiter calls and walk-in queue (Clement Ho Jun Hao)."""
from datetime import datetime

from sqlalchemy import CHAR, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DiningTable(Base):
    __tablename__ = "dining_table"
    table_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(10), unique=True)
    capacity: Mapped[int] = mapped_column(Integer)
    area: Mapped[str] = mapped_column(String(30))
    qr_token: Mapped[str] = mapped_column(CHAR(32), unique=True)   # replaced after every payment
    qr_replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))   # ADDED: "Replaced 7:58 pm"
    pay_at_counter_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # ADDED 03_counter.sql (#26)
    pay_at_counter_phone: Mapped[str | None] = mapped_column(String(20))      # ADDED 03_counter.sql (#40)
    pay_at_counter_voucher: Mapped[str | None] = mapped_column(String(20))    # ADDED 03_counter.sql (#40)
    pay_at_counter_join: Mapped[str | None] = mapped_column(String(40))      # ADDED: joining on the Pay page
    status: Mapped[str] = mapped_column(Text, default="Active")    # Active | Removed


class ServiceRequest(Base):
    __tablename__ = "service_request"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("dining_table.table_id"))
    done_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))
    status: Mapped[str] = mapped_column(Text, default="Open")      # Open | Done
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QueueTicket(Base):
    __tablename__ = "queue_ticket"
    ticket_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    table_id: Mapped[int | None] = mapped_column(ForeignKey("dining_table.table_id"))   # set when seated
    ticket_no: Mapped[str] = mapped_column(String(5))                                   # A012, restarts each day
    name: Mapped[str] = mapped_column(String(40))
    party_size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="Waiting")   # Waiting|Called|Seated|NoShow|Removed|Left
    removal_reason: Mapped[str | None] = mapped_column(String(60))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))             # ticket page heartbeat
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    token: Mapped[str] = mapped_column(CHAR(32), unique=True)
    here_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))          # ADDED: "I'm here"
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))        # ADDED: left the queue


class OldQr(Base):
    """ADDED 03_old_qr.sql (#39): a replaced table QR token and why it was replaced."""
    __tablename__ = "old_qr"
    token: Mapped[str] = mapped_column(CHAR(32), primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("dining_table.table_id"))
    reason: Mapped[str] = mapped_column(Text)                      # Paid | Replaced
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("transaction.txn_id"))
    retired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
