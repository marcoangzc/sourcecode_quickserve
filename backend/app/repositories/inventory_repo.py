"""Database queries for ingredients and stock movements."""
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.inventory import Ingredient, StockMovement


def get(db: Session, ingredient_id: int, lock: bool = False) -> Ingredient | None:
    q = select(Ingredient).where(Ingredient.ingredient_id == ingredient_id)
    return db.scalar(q.with_for_update() if lock else q)


def by_name(db: Session, name: str) -> Ingredient | None:
    return db.scalar(select(Ingredient).where(func.lower(Ingredient.name) == name.lower()))


def all_(db: Session) -> list[Ingredient]:
    return list(db.scalars(select(Ingredient).order_by(Ingredient.name)))


def used_in(db: Session) -> dict[int, list[str]]:
    """Active dishes whose recipe uses each ingredient."""
    rows = db.execute(text("""
        select r.ingredient_id, m.name from recipe r join menu_item m on m.item_id = r.item_id
         where m.status = 'Active' order by m.name""")).all()
    out: dict[int, list[str]] = {}
    for iid, name in rows:
        out.setdefault(iid, []).append(name)
    return out


def last_stock_in(db: Session) -> dict | None:
    r = db.execute(text("""
        select sm.created_at, sm.quantity, sm.reason, i.name, i.unit from stock_movement sm
          join ingredient i on i.ingredient_id = sm.ingredient_id
         where sm.type = 'StockIn' and coalesce(sm.reason, '') <> 'Opening stock'
         order by sm.created_at desc, sm.movement_id desc limit 1""")).mappings().first()
    return dict(r) if r else None


def movements(db: Session, ingredient_id: int, since: datetime | None = None) -> list[dict]:
    rows = db.execute(text("""
        select sm.movement_id, sm.type, sm.quantity, sm.reason, sm.created_at, s.name as by
          from stock_movement sm join staff s on s.staff_id = sm.staff_id
         where sm.ingredient_id = :i and (cast(:since as timestamptz) is null or sm.created_at >= :since)
         order by sm.created_at, sm.movement_id"""), {"i": ingredient_id, "since": since}).mappings().all()
    return [dict(r) for r in rows]


def change_since(db: Session, ingredient_id: int, since: datetime) -> object:
    return db.execute(text("""select coalesce(sum(quantity), 0) from stock_movement
                              where ingredient_id = :i and created_at >= :s"""), {"i": ingredient_id, "s": since}).scalar()


def order_lines_using(db: Session, order_id: int, ingredient_id: int) -> list[dict]:
    rows = db.execute(text("""
        select oi.quantity, m.name, m.item_id from order_item oi join menu_item m on m.item_id = oi.item_id
          join recipe r on r.item_id = oi.item_id and r.ingredient_id = :i
         where oi.order_id = :o order by m.name"""), {"o": order_id, "i": ingredient_id}).mappings().all()
    return [dict(r) for r in rows]


def most_used(db: Session, since: datetime, limit: int = 5) -> list[int]:
    return list(db.execute(text("""
        select ingredient_id from stock_movement where type = 'Usage' and created_at >= :s
         group by ingredient_id order by sum(-quantity) desc limit :n"""), {"s": since, "n": limit}).scalars())


def add_movement(db: Session, m: StockMovement) -> None:
    db.add(m)
