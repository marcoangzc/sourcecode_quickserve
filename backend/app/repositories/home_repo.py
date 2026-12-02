"""Counts for the home page (FR-SH-04). Sums are done in SQL (NFR-03)."""
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

DAY = "(%s at time zone 'Asia/Kuala_Lumpur')::date = :day"


def counts(db: Session, day: date) -> dict:
    row = db.execute(text(f"""
        select
          (select count(*) from orders where {DAY % 'created_at'}
              and status in ('Pending','Confirmed','Served'))                          as orders_today,
          (select count(*) from orders where status = 'Pending')                         as pending_orders,
          (select count(*) from orders where status = 'Confirmed')                       as kitchen_orders,
          (select count(*) from dining_table where status = 'Active')                    as tables_total,
          (select count(distinct o.table_id) from orders o
             join dining_table t on t.table_id = o.table_id and t.status = 'Active'
            where o.txn_id is null and o.status in ('Pending','Confirmed','Served'))      as open_tables,
          (select count(*) from dining_table t where t.status = 'Active'
              and exists(select 1 from orders o where o.table_id = t.table_id and o.txn_id is null
                         and o.status in ('Confirmed','Served'))
              and not exists(select 1 from orders o where o.table_id = t.table_id and o.txn_id is null
                         and o.status in ('Pending','Confirmed')))                       as awaiting_payment,
          (select count(*) from queue_ticket where status in ('Waiting','Called'))       as queue_waiting,
          (select min(created_at) from queue_ticket where status in ('Waiting','Called')) as queue_oldest,
          (select count(*) from service_request where status = 'Open')                   as waiter_calls
    """), {"day": day}).mappings().one()
    return dict(row)


def waiter_calls(db: Session) -> list[dict]:
    rows = db.execute(text("""
        select sr.request_id, sr.created_at, t.table_id, t.label, t.area
          from service_request sr join dining_table t on t.table_id = sr.table_id
         where sr.status = 'Open' order by sr.created_at""")).mappings().all()
    return [dict(r) for r in rows]


def called_tickets(db: Session) -> list[dict]:
    rows = db.execute(text("""
        select ticket_id, ticket_no, called_at from queue_ticket
         where status = 'Called' order by called_at""")).mappings().all()
    return [dict(r) for r in rows]


def sales_by_method(db: Session, day: date) -> list[dict]:
    """Paid bills of the day per method; voided bills are not counted, refunds are subtracted."""
    rows = db.execute(text(f"""
        select method, count(*) as bills, coalesce(sum(total - refund_amount), 0) as revenue
          from transaction where status <> 'Voided' and {DAY % 'paid_at'}
         group by method"""), {"day": day}).mappings().all()
    return [dict(r) for r in rows]


def voids_today(db: Session, day: date) -> int:
    return db.execute(text(f"select count(*) from transaction where status = 'Voided' and {DAY % 'paid_at'}"),
                      {"day": day}).scalar_one()


def low_stock_list(db: Session) -> list[dict]:
    rows = db.execute(text("""
        select ingredient_id, name, unit, current_stock, min_level from ingredient
         where min_level > 0 and current_stock < min_level
         order by current_stock / nullif(min_level, 0), name
    """)).mappings().all()
    return [dict(r) for r in rows]


def dishes_using(db: Session, ingredient_ids: list[int]) -> list[dict]:
    """Active dishes whose recipe uses any of these ingredients (for "Affects 3 dishes")."""
    if not ingredient_ids:
        return []
    rows = db.execute(text("""
        select distinct m.item_id, m.name, m.is_available from menu_item m
          join recipe r on r.item_id = m.item_id
         where m.status = 'Active' and r.ingredient_id = any(:ids)
         order by m.name"""), {"ids": ingredient_ids}).mappings().all()
    return [dict(r) for r in rows]


def minutes_since(now: datetime, then: datetime | None) -> int | None:
    return None if then is None else max(0, int((now - then).total_seconds() // 60))
