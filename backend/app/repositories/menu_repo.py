"""Database queries for categories, dishes and recipes."""
from datetime import datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.models.menu import MenuCategory, MenuItem


def categories(db: Session) -> list[MenuCategory]:
    return list(db.scalars(select(MenuCategory).order_by(MenuCategory.category_id)))


def category(db: Session, category_id: int) -> MenuCategory | None:
    return db.get(MenuCategory, category_id)


def category_by_name(db: Session, name: str) -> MenuCategory | None:
    return db.scalar(select(MenuCategory).where(func.lower(MenuCategory.name) == name.lower()))


def item(db: Session, item_id: int, lock: bool = False) -> MenuItem | None:
    q = select(MenuItem).where(MenuItem.item_id == item_id)
    return db.scalar(q.with_for_update(of=MenuItem) if lock else q)


def item_by_name(db: Session, name: str) -> MenuItem | None:
    """The ACTIVE dish with this name (case-insensitive). A removed dish no longer holds its name (#21)."""
    return db.scalar(select(MenuItem).where(func.lower(MenuItem.name) == name.lower(), MenuItem.status == "Active"))


def items(db: Session, q: str | None = None, category_id: int | None = None,
          no_photo: bool = False, active_only: bool = True) -> list[MenuItem]:
    stmt = select(MenuItem).join(MenuCategory)
    if active_only:
        stmt = stmt.where(MenuItem.status == "Active")
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(MenuItem.name.ilike(like), MenuItem.description.ilike(like)))
    if category_id:
        stmt = stmt.where(MenuItem.category_id == category_id)
    if no_photo:
        stmt = stmt.where(MenuItem.photo_url.is_(None))
    return list(db.scalars(stmt.order_by(MenuCategory.category_id, MenuItem.name)).unique())


def best_seller_ids(db: Session, since: datetime) -> list[int]:
    """Best seller rule (one function for every list): the 5 active dishes with the highest
    total quantity in the last 30 days, Confirmed or Served orders only, reward lines excluded."""
    rows = db.execute(text("""
        select oi.item_id
          from order_item oi
          join orders o on o.order_id = oi.order_id
          join menu_item m on m.item_id = oi.item_id and m.status = 'Active'
         where o.status in ('Confirmed','Served') and not oi.is_reward and o.created_at >= :since
         group by oi.item_id
         order by sum(oi.quantity) desc, oi.item_id
         limit 5"""), {"since": since}).scalars().all()
    return list(rows)          # best first (the customer menu's Popular shows the top 3, #37)


def active_order_id(db: Session, item_id: int) -> int | None:
    """An order that blocks removal: Pending or Confirmed, or any unpaid order (FR-MN-04)."""
    return db.execute(text("""
        select o.order_id from order_item oi join orders o on o.order_id = oi.order_id
         where oi.item_id = :i and (o.status in ('Pending','Confirmed')
               or (o.status = 'Served' and o.txn_id is null))
         order by o.created_at limit 1"""), {"i": item_id}).scalar()


def recipe_counts(db: Session) -> dict[int, int]:
    rows = db.execute(text("select item_id, count(*) as n from recipe group by item_id")).all()
    return {r.item_id: r.n for r in rows}


def staff_name(db: Session, staff_id: int | None) -> str | None:
    if staff_id is None:
        return None
    return db.execute(text("select name from staff where staff_id = :s"), {"s": staff_id}).scalar()


def approver_name(db: Session) -> str | None:
    """The owner who approves photos: the active Owner who signed in most recently."""
    return db.execute(text("""select name from staff where role = 'Owner' and status = 'Active'
                              order by last_sign_in desc nulls last, staff_id limit 1""")).scalar()


def plates_left(db: Session) -> dict[int, int | None]:
    """For each active dish: min over its recipe lines of floor(current_stock / qty_used).
    Dishes without a recipe get None (no limit known)."""
    rows = db.execute(text("""
        select m.item_id, min(floor(i.current_stock / r.qty_used))::int as plates
          from menu_item m
          left join recipe r on r.item_id = m.item_id
          left join ingredient i on i.ingredient_id = r.ingredient_id
         where m.status = 'Active'
         group by m.item_id""")).all()
    return {r.item_id: r.plates for r in rows}
