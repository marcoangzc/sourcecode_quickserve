"""FR-SH-04 home page summary, FR-IN-05 low-stock badge.

Returns everything the Home screens on the board show: the "Needs attention"
list, the four counts with their sub-lines, the low-stock alert with the dishes
it affects, and (Owner only) today's sales by payment method.
"""
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core import clock
from app.core.money import fmt, qty
from app.models.shared import Staff
from app.services import payment_service, table_service
from app.repositories import home_repo, menu_repo

METHODS = (("Card", "Card"), ("EWallet", "E-wallet"), ("OnlineBanking", "Online banking"), ("Cash", "Cash"))


def _low_rows(db: Session) -> list[dict]:
    return [{**r, "current_stock": qty(r["current_stock"]), "min_level": qty(r["min_level"])}
            for r in home_repo.low_stock_list(db)]


def _affected(db: Session, low: list[dict]) -> list[dict]:
    plates = menu_repo.plates_left(db)
    return [{**d, "plates_left": plates.get(d["item_id"])}
            for d in home_repo.dishes_using(db, [r["ingredient_id"] for r in low])]


# FR-SH-04
def summary(db: Session, staff: Staff) -> dict:
    now = clock.now()
    c = home_repo.counts(db, now.date())
    low = _low_rows(db)
    out = {
        "orders_today": c["orders_today"], "pending_orders": c["pending_orders"], "kitchen_orders": c["kitchen_orders"],
        "open_tables": c["open_tables"], "tables_total": c["tables_total"], "awaiting_payment": c["awaiting_payment"],
        "queue_waiting": c["queue_waiting"], "longest_wait_min": home_repo.minutes_since(now, c["queue_oldest"]),
        "waiter_calls": [{"request_id": w["request_id"], "table_id": w["table_id"], "label": w["label"], "area": w["area"],
                          "minutes_ago": home_repo.minutes_since(now, w["created_at"])} for w in home_repo.waiter_calls(db)],
        "counter_requests": table_service.counter_requests(db),                 # issue #26
        "payments_to_check": payment_service.review_count(db),                  # API.md §10: paid online, not recorded
        "called_tickets": [{"ticket_id": t["ticket_id"], "ticket_no": t["ticket_no"],
                            "minutes_ago": home_repo.minutes_since(now, t["called_at"])} for t in home_repo.called_tickets(db)],
        "low_stock": len(low),
        "low_stock_items": low,
        "affected_dishes": _affected(db, low),
    }
    if staff.role == "Owner":
        rows = {r["method"]: r for r in home_repo.sales_by_method(db, now.date())}
        methods = [{"method": label, "bills": rows.get(m, {}).get("bills", 0),
                    "revenue": fmt(rows.get(m, {}).get("revenue", Decimal(0)))} for m, label in METHODS]
        out["sales"] = {
            "bills": sum(m["bills"] for m in methods),
            "revenue": fmt(sum((Decimal(m["revenue"]) for m in methods), Decimal(0))),
            "voids": home_repo.voids_today(db, now.date()),
            "by_method": methods,
        }
        out["takings_today"] = out["sales"]["revenue"]
    return out


# FR-IN-05
def low_stock(db: Session) -> dict:
    items = _low_rows(db)
    return {"count": len(items), "items": items}
