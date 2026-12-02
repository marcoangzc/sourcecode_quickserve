"""Module 3 – Orders (Clement Ho Jun Hao)."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.menu import MenuItem
from app.models.tables import DiningTable


class Order(Base):
    __tablename__ = "orders"
    order_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("dining_table.table_id"))
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("transaction.txn_id"))   # set when paid
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("staff.staff_id"))
    status: Mapped[str] = mapped_column(Text, default="Pending")   # Pending|Confirmed|Served|Rejected|Cancelled
    payment_method: Mapped[str] = mapped_column(Text)              # Online | Cash
    reason: Mapped[str | None] = mapped_column(String(100))        # reject / cancel reason
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # ADDED (table detail)
    served_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # ADDED (8 s undo)
    edit_note: Mapped[str | None] = mapped_column(String(200))                   # ADDED (what staff changed)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)                     # ADDED 03_device.sql (customer phone)

    table: Mapped[DiningTable] = relationship(lazy="joined")
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                    order_by="OrderItem.item_id")

    @property
    def subtotal(self) -> Decimal:
        return sum((i.unit_price * i.quantity for i in self.items), Decimal("0.00"))

    @property
    def is_reward(self) -> bool:
        return any(i.is_reward for i in self.items)


class OrderItem(Base):
    __tablename__ = "order_item"
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.order_id"), primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_item.item_id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(8, 2))     # copied at order time; 0.00 for a reward
    note: Mapped[str | None] = mapped_column(String(100))
    is_reward: Mapped[bool] = mapped_column(Boolean, default=False)

    dish: Mapped[MenuItem] = relationship(lazy="joined")
