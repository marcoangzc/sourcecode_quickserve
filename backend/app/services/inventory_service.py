"""Module 2 – Ingredient inventory (Leong Zheng Yang).

UNIQUE FEATURE (FR-IN-05): automatic stock deduction by recipe when an order
is confirmed, plus the low-stock alert. These are not endpoints: the Order
module (and the reward redemption) call them INSIDE their own DB transaction,
so either everything is saved or nothing is.
"""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.models.inventory import Ingredient, StockMovement
from app.models.menu import Recipe
from app.models.orders import Order


class InsufficientStock(Exception):
    def __init__(self, names: list[str], left: list[tuple[str, Decimal, str]] | None = None):
        super().__init__(", ".join(names))
        self.names = names
        self.left = left or []          # (name, current stock, unit) of each short ingredient

    @property
    def hint(self) -> str:
        from app.core.money import qty
        parts = [f"{qty(s)} {'pcs' if u == 'piece' else u} of {n.lower()}" for n, s, u in self.left]
        return f"Only {' and '.join(parts)} left. Edit or reject." if parts else "Edit or reject."

    @property
    def message(self) -> str:
        return "Insufficient stock: " + ", ".join(self.names)


def usage_reason(order_id: int) -> str:
    return f"Order #{order_id}"


def _needed(db: Session, order: Order) -> dict[int, Decimal]:
    """recipe qty_used × order quantity, added up per ingredient."""
    need: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    item_ids = [i.item_id for i in order.items]
    recipes = db.scalars(select(Recipe).where(Recipe.item_id.in_(item_ids))).all() if item_ids else []
    qty = {i.item_id: i.quantity for i in order.items}
    for r in recipes:
        need[r.ingredient_id] += r.qty_used * qty[r.item_id]
    return dict(need)


def _lock(db: Session, ids) -> dict[int, Ingredient]:
    """SELECT … FOR UPDATE, in id order, so two confirmations at the same moment
    cannot both pass the check (the second one waits for the first)."""
    rows = db.scalars(select(Ingredient).where(Ingredient.ingredient_id.in_(list(ids)))
                      .order_by(Ingredient.ingredient_id).with_for_update()).all()
    return {i.ingredient_id: i for i in rows}


def is_low(i: Ingredient) -> bool:
    return i.min_level > 0 and i.current_stock < i.min_level


# FR-IN-05
def deduct_for_order(db: Session, order: Order, staff_id: int) -> list[Ingredient]:
    """Check ALL ingredients first; if any is short raise InsufficientStock and change
    nothing. Otherwise subtract, write one Usage movement per ingredient and return the
    ingredients that are now below their minimum (for the low-stock alert)."""
    need = _needed(db, order)
    if not need:
        return []
    stock = _lock(db, need)
    short = sorted((stock[iid] for iid, q in need.items() if stock[iid].current_stock < q), key=lambda i: i.name)
    if short:
        raise InsufficientStock([i.name for i in short], [(i.name, i.current_stock, i.unit) for i in short])
    now = clock.now()
    low = []
    for iid, q in need.items():
        ing = stock[iid]
        ing.current_stock -= q
        db.add(StockMovement(ingredient_id=iid, staff_id=staff_id, type="Usage", quantity=-q,
                             reason=usage_reason(order.order_id), created_at=now))
        if is_low(ing):
            low.append(ing)
    db.flush()
    return low


# FR-IN-05 – the exact reverse, used by Cancel
def restore_for_order(db: Session, order: Order, staff_id: int) -> list[tuple[Ingredient, Decimal]]:
    """Puts back exactly what was deducted for this order (read from its Usage
    movements, so a recipe edited in between does not matter)."""
    used = db.execute(select(StockMovement.ingredient_id, StockMovement.quantity)
                      .where(StockMovement.type == "Usage",
                             StockMovement.reason == usage_reason(order.order_id))).all()
    back: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    for iid, q in used:
        back[iid] += -q
    if not back:
        return []
    stock = _lock(db, back)
    now = clock.now()
    out = []
    for iid, q in back.items():
        stock[iid].current_stock += q
        db.add(StockMovement(ingredient_id=iid, staff_id=staff_id, type="Restore", quantity=q,
                             reason=f"Order #{order.order_id} cancelled", created_at=now))
        out.append((stock[iid], q))
    db.flush()
    return out
