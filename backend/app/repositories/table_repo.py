"""Database queries for dining tables."""
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.tables import DiningTable


def get(db: Session, table_id: int, lock: bool = False) -> DiningTable | None:
    q = select(DiningTable).where(DiningTable.table_id == table_id)
    return db.scalar(q.with_for_update() if lock else q)


def by_token(db: Session, token: str) -> DiningTable | None:
    return db.scalar(select(DiningTable).where(DiningTable.qr_token == token))


def by_label(db: Session, label: str) -> DiningTable | None:
    return db.scalar(select(DiningTable).where(func.lower(DiningTable.label) == label.lower()))


def list_active(db: Session) -> list[DiningTable]:
    return list(db.scalars(select(DiningTable).where(DiningTable.status == "Active")
                           .order_by(DiningTable.area, func.length(DiningTable.label), DiningTable.label)))


def add(db: Session, t: DiningTable) -> DiningTable:
    db.add(t)
    db.flush()
    return t


def active_order_id(db: Session, table_id: int) -> int | None:
    """Oldest Pending/Confirmed/Served order of the table that is not paid yet."""
    return db.execute(text("""
        select order_id from orders where table_id = :t and txn_id is null
           and status in ('Pending','Confirmed','Served') order by created_at limit 1"""), {"t": table_id}).scalar()


def status_rows(db: Session) -> list[dict]:
    """One row per active table with what is needed to compute its live status (FR-TB-02)."""
    rows = db.execute(text("""
        select t.table_id, t.label, t.capacity, t.area, t.pay_at_counter_since,
               count(o.order_id) filter (where o.status in ('Pending','Confirmed'))           as cooking_orders,
               count(o.order_id) filter (where o.status = 'Pending')                          as pending_orders,
               count(o.order_id) filter (where o.status in ('Confirmed','Served'))            as billable_orders,
               min(o.created_at) filter (where o.status in ('Pending','Confirmed'))           as waiting_since,
               (select sr.request_id from service_request sr
                 where sr.table_id = t.table_id and sr.status = 'Open' limit 1)               as open_call_id,
               (select sr.created_at from service_request sr
                 where sr.table_id = t.table_id and sr.status = 'Open' limit 1)               as open_call_at
          from dining_table t
          left join orders o on o.table_id = t.table_id and o.txn_id is null
                            and o.status in ('Pending','Confirmed','Served')
         where t.status = 'Active'
         group by t.table_id
         order by t.area, length(t.label), t.label
    """)).mappings().all()
    return [dict(r) for r in rows]


def unpaid_subtotals(db: Session) -> dict[int, object]:
    """Subtotal of the Confirmed/Served unpaid lines per table."""
    rows = db.execute(text("""
        select o.table_id, coalesce(sum(oi.unit_price * oi.quantity), 0) as subtotal
          from orders o join order_item oi on oi.order_id = o.order_id
         where o.txn_id is null and o.status in ('Confirmed','Served')
         group by o.table_id""")).all()
    return {r.table_id: r.subtotal for r in rows}
