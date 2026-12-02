"""Database queries for orders."""
from sqlalchemy import or_, func, select
from sqlalchemy.orm import Session

from app.models.orders import Order


def get(db: Session, order_id: int, lock: bool = False) -> Order | None:
    q = select(Order).where(Order.order_id == order_id)
    return db.scalar(q.with_for_update(of=Order) if lock else q)


def add(db: Session, o: Order) -> Order:
    db.add(o)
    db.flush()
    return o


def by_status(db: Session, status: str, since=None) -> list[Order]:
    q = select(Order).where(Order.status == status)
    if since is not None:
        q = q.where(Order.created_at >= since)
    order = Order.served_at.desc() if status == "Served" else Order.created_at
    return list(db.scalars(q.order_by(order)).unique())


def count_pending(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Order).where(Order.status == "Pending"))


def for_table(db: Session, table_id: int, unpaid_only: bool = True, since=None) -> list[Order]:
    q = select(Order).where(Order.table_id == table_id)
    if unpaid_only:
        q = q.where(Order.txn_id.is_(None))
    if since is not None:
        if unpaid_only:
            # An unpaid live order belongs to the table whenever it was sent: the bill counts it, so the
            # order list and the pending check must too (#2). Only rejected ones are cut off at `since`.
            q = q.where(or_(Order.status != "Rejected", Order.created_at >= since))
        else:
            q = q.where(Order.created_at >= since)
    return list(db.scalars(q.order_by(Order.created_at)).unique())


def unpaid_billable(db: Session, table_id: int, lock: bool = False) -> list[Order]:
    """A table's bill = all its Confirmed or Served orders with txn_id null."""
    q = (select(Order).where(Order.table_id == table_id, Order.txn_id.is_(None),
                             Order.status.in_(("Confirmed", "Served"))).order_by(Order.created_at))
    return list(db.scalars(q.with_for_update(of=Order) if lock else q).unique())
