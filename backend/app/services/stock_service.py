"""Module 2 – Ingredient inventory (Leong Zheng Yang). FR-IN-01..04 and waste.

The unique feature (automatic deduction on confirmation) is in inventory_service.py.
"""
import re
from datetime import datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.money import qty
from app.models.inventory import Ingredient, StockMovement
from app.models.shared import Staff
from app.repositories import inventory_repo, order_repo
from app.schemas.inventory import IngredientIn, StockInIn, StockTakeIn, WasteIn
from app.services.inventory_service import is_low

ORDER_RE = re.compile(r"Order #(\d+)")


def _pct(i: Ingredient) -> int:
    """How full the stock bar is: twice the minimum counts as full (board meter)."""
    if i.min_level <= 0:
        return 100
    return int(min(Decimal(100), (i.current_stock / (2 * i.min_level)) * 100).to_integral_value())


def row(i: Ingredient, used: dict) -> dict:
    return {"ingredient_id": i.ingredient_id, "name": i.name, "unit": i.unit, "current_stock": qty(i.current_stock),
            "min_level": qty(i.min_level), "is_low": is_low(i), "pct": _pct(i), "used_in": used.get(i.ingredient_id, [])}


# FR-IN-02 – stock list; rows below minimum are flagged and sorted first
def list_ingredients(db: Session, q: str | None = None, low: bool = False) -> dict:
    used = inventory_repo.used_in(db)
    everything = [row(i, used) for i in inventory_repo.all_(db)]
    everything.sort(key=lambda r: (not r["is_low"], r["name"].lower()))
    all_low = [r for r in everything if r["is_low"]]           # the tile and badge count every ingredient, not the search (#16)
    rows = [r for r in everything if q.strip().lower() in r["name"].lower()] if q else everything
    last = inventory_repo.last_stock_in(db)
    return {"ingredients": [r for r in rows if r["is_low"]] if low else rows,
            "count": len(inventory_repo.all_(db)), "low_count": len(all_low), "low_names": [r["name"] for r in all_low],
            "last_stock_in": last and {"at": last["created_at"].isoformat(), "name": last["name"], "unit": last["unit"],
                                       "quantity": qty(last["quantity"]), "note": last["reason"]}}


def _get(db: Session, ingredient_id: int, lock: bool = False) -> Ingredient:
    i = inventory_repo.get(db, ingredient_id, lock)
    if i is None:
        raise NotFound("Ingredient not found.")
    return i


def _unique(db: Session, name: str, ingredient_id: int | None = None) -> None:
    other = inventory_repo.by_name(db, name)
    if other and other.ingredient_id != ingredient_id:
        raise Conflict(f"{other.name} already exists.", {"name": f"{other.name} already exists."})


# FR-IN-01 – stock starts at 0
def create(db: Session, data: IngredientIn) -> dict:
    _unique(db, data.name)
    i = Ingredient(name=data.name, unit=data.unit, min_level=data.min_level, current_stock=0)
    db.add(i)
    db.commit()
    return {"message": "Ingredient added", "ingredient": row(i, {})}


# FR-IN-01
def update(db: Session, ingredient_id: int, data: IngredientIn) -> dict:
    i = _get(db, ingredient_id)
    _unique(db, data.name, ingredient_id)
    i.name, i.unit, i.min_level = data.name, data.unit, data.min_level
    db.commit()
    return {"message": "Ingredient saved", "ingredient": row(i, inventory_repo.used_in(db))}


def _move(db: Session, i: Ingredient, staff: Staff, kind: str, change: Decimal, reason: str | None) -> None:
    i.current_stock += change
    inventory_repo.add_movement(db, StockMovement(ingredient_id=i.ingredient_id, staff_id=staff.staff_id, type=kind,
                                                  quantity=change, reason=reason, created_at=clock.now()))


# FR-IN-01 – stock-in adds to the current level
def stock_in(db: Session, ingredient_id: int, data: StockInIn, staff: Staff) -> dict:
    i = _get(db, ingredient_id, lock=True)
    _move(db, i, staff, "StockIn", data.quantity, data.note)
    db.commit()
    return {"message": "Stock-in recorded", "current_stock": qty(i.current_stock)}


# FR-IN-03 – stock-take sets the level to the count and records the difference
def stock_take(db: Session, ingredient_id: int, data: StockTakeIn, staff: Staff) -> dict:
    i = _get(db, ingredient_id, lock=True)
    diff = data.counted - i.current_stock
    _move(db, i, staff, "Adjust", diff, f"Stock-take: counted {qty(data.counted)}, expected {qty(i.current_stock)}. {data.reason}"[:100])
    db.commit()
    return {"message": "Stock adjusted", "difference": qty(diff), "current_stock": qty(i.current_stock)}


# FR-IN-03 – kitchen records waste: deducted from stock, logged apart from sales
def waste(db: Session, data: WasteIn, staff: Staff) -> dict:
    i = _get(db, data.ingredient_id, lock=True)
    if data.quantity > i.current_stock:
        raise ValidationFailed({"quantity": f"Only {qty(i.current_stock)} {'pcs' if i.unit == 'piece' else i.unit} left."})
    reason = data.reason
    if data.order_id:
        if order_repo.get(db, data.order_id) is None:
            raise ValidationFailed({"order_id": "Choose an order from the list."})
        reason = f"{reason}. Order #{data.order_id}"
    _move(db, i, staff, "Waste", -data.quantity, reason)
    db.commit()
    return {"message": "Waste recorded", "current_stock": qty(i.current_stock), "is_low": is_low(i)}


# FR-IN-03 – what the kitchen's Record waste form needs (names, units, stock; nothing else)
def waste_options(db: Session) -> dict:
    top = inventory_repo.most_used(db, clock.now() - timedelta(days=30))
    rows = [{"ingredient_id": i.ingredient_id, "name": i.name, "unit": i.unit, "current_stock": qty(i.current_stock)}
            for i in inventory_repo.all_(db)]
    order = {iid: k for k, iid in enumerate(top)}
    rows.sort(key=lambda r: (order.get(r["ingredient_id"], 99), r["name"].lower()))
    today = datetime.combine(clock.today(), time.min, tzinfo=clock.MY_TZ)
    orders = [{"order_id": o.order_id, "table_label": o.table.label}
              for s in ("Confirmed", "Served") for o in order_repo.by_status(db, s, since=today)]
    return {"ingredients": rows, "orders": sorted(orders, key=lambda o: -o["order_id"])}


# FR-IN-04 – blocked while any recipe uses it (names every recipe)
def remove(db: Session, ingredient_id: int) -> dict:
    i = _get(db, ingredient_id)
    used = inventory_repo.used_in(db).get(ingredient_id, [])
    if used:
        raise Conflict(f"Used in recipe: {', '.join(used)}", recipes=used,
                       hint=f"Remove it from {len(used)} {'recipe' if len(used) == 1 else 'recipes'} first.")
    from sqlalchemy import text
    if db.execute(text("select exists(select 1 from stock_movement where ingredient_id=:i)"), {"i": ingredient_id}).scalar():
        # history must stay (NFR-12): keep the row, just hide it by setting stock and minimum to 0
        raise Conflict(f"{i.name} has stock history", hint="Set its minimum to 0 instead; its history is kept.")
    db.delete(i)
    db.commit()
    return {"message": f"{i.name} removed"}


# FR-IN-03 – ingredient history: every stock change as a line, today
def history(db: Session, ingredient_id: int) -> dict:
    i = _get(db, ingredient_id)
    since = datetime.combine(clock.today(), time.min, tzinfo=clock.MY_TZ)
    moves = inventory_repo.movements(db, ingredient_id, since)
    stock = i.current_stock - inventory_repo.change_since(db, ingredient_id, since)    # level at the start of today
    lines, usage_run = [], []
    used_qty, used_orders, waste_qty, waste_by, lost = Decimal(0), set(), Decimal(0), {}, Decimal(0)

    def flush():
        nonlocal stock
        if not usage_run:
            return
        change = sum((m["quantity"] for m in usage_run), Decimal(0))
        stock += change
        if len(usage_run) == 1:
            m = usage_run[0]
            o = ORDER_RE.search(m["reason"] or "")
            dish = inventory_repo.order_lines_using(db, int(o.group(1)), ingredient_id) if o else []
            what = f"{m['reason']}, " + ", ".join(f"{d['quantity']} × {d['name']}" for d in dish) + ", by recipe" if dish else f"{m['reason']}, by recipe"
            when = m["created_at"]
            lines.append({"at": when.isoformat(), "until": None, "what": what, "by": "System", "change": qty(change), "after": qty(stock), "kind": "Usage"})
        else:
            lines.append({"at": usage_run[0]["created_at"].isoformat(), "until": usage_run[-1]["created_at"].isoformat(),
                          "what": f"{len(usage_run)} confirmed orders, by recipe", "by": "System", "change": qty(change),
                          "after": qty(stock), "kind": "Usage"})
        usage_run.clear()

    if not moves or moves[0]["created_at"] > since:
        lines.append({"at": since.isoformat(), "until": None, "what": "Opening stock", "by": "", "change": "", "after": qty(stock), "kind": "Open"})
    extra_dish: dict[str, int] = {}
    for m in moves:
        if m["type"] == "Usage":
            usage_run.append(m)
            used_qty += -m["quantity"]
            o = ORDER_RE.search(m["reason"] or "")
            if o:
                used_orders.add(o.group(1))
            continue
        if m["type"] == "Restore":
            used_qty -= m["quantity"]
        flush()
        stock += m["quantity"]
        what = {"StockIn": f"Stock in: {m['reason']}" if m["reason"] and m["reason"] != "Opening stock" else (m["reason"] or "Stock in"),
                "Waste": f"Waste: {(m['reason'] or '').lower()}", "Restore": m["reason"] or "Order cancelled",
                "Adjust": m["reason"] or "Stock-take"}[m["type"]]
        if m["type"] == "Waste":
            waste_qty += -m["quantity"]
            r = (m["reason"] or "").split(".")[0]
            waste_by[r] = waste_by.get(r, Decimal(0)) + -m["quantity"]
            o = ORDER_RE.search(m["reason"] or "")
            if r == "Extra in a dish" and o:
                dish = inventory_repo.order_lines_using(db, int(o.group(1)), ingredient_id)
                if dish:
                    what = f"Waste: extra in a dish. Order #{o.group(1)}, {dish[0]['name']}"
        if m["type"] == "Adjust" and m["quantity"] < 0:
            lost += -m["quantity"]
        lines.append({"at": m["created_at"].isoformat(), "until": None, "what": what, "by": m["by"],
                      "change": ("+" if m["quantity"] > 0 else "") + qty(m["quantity"]), "after": qty(stock), "kind": m["type"]})
    flush()
    # a dish that often needs extra of this ingredient this week (suggests fixing the recipe)
    week = clock.now() - timedelta(days=7)
    for m in inventory_repo.movements(db, ingredient_id, week):
        o = ORDER_RE.search(m["reason"] or "")
        if m["type"] == "Waste" and (m["reason"] or "").startswith("Extra in a dish") and o:
            for d in inventory_repo.order_lines_using(db, int(o.group(1)), ingredient_id)[:1]:
                extra_dish[(d["name"], d["item_id"])] = extra_dish.get((d["name"], d["item_id"]), 0) + 1
    tip = None
    if extra_dish:
        (name, item_id), n = max(extra_dish.items(), key=lambda x: x[1])
        if n >= 3:
            tip = {"dish": name, "item_id": item_id, "times": n}
    return {"ingredient": row(i, inventory_repo.used_in(db)), "lines": lines,
            "used": {"quantity": qty(used_qty), "orders": len(used_orders)},
            "waste": {"quantity": qty(waste_qty), "by_reason": {k: qty(v) for k, v in waste_by.items()}},
            "unexplained": qty(lost), "tip": tip}
