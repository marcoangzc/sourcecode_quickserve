"""Module 5 – Transactions, refunds and the daily sales report (Ang Zi Chen). FR-PY-02, FR-PY-03.
Sums are done in SQL so the report returns within 5 s (NFR-03). Voided rows are never hidden."""
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, ValidationFailed
from app.core.money import Money, fmt
from app.models.shared import Staff
from app.services import payment_service

METHOD_TEXT = {"Card": "Card", "EWallet": "E-wallet", "OnlineBanking": "Online banking", "Cash": "Cash"}


class RefundIn(BaseModel):
    amount: Money | None = None
    reason: str

    @field_validator("amount")
    @classmethod
    def _a(cls, v):
        if v is None or v <= 0:
            raise ValueError("Enter an amount above RM0.00.")
        return v

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a reason.")
        return v[:100]


def _range(frm: date | None, to: date | None) -> tuple[date, date]:
    today = clock.today()
    frm, to = frm or today, to or frm or today
    if to < frm:
        raise ValidationFailed({"to": "End date is before the start date."})
    return frm, to


DAY = "(t.paid_at at time zone 'Asia/Kuala_Lumpur')::date"


# FR-PY-02 – history: voided rows included, never hidden
def history(db: Session, frm: date | None, to: date | None, method: str | None, status: str | None) -> dict:
    frm, to = _range(frm, to)
    rows = db.execute(text(f"""
        select t.txn_id, t.paid_at, t.method, t.status, t.total, t.refund_amount, t.reason,
               s.name as staff, v.name as voided_by, t.voided_at, r.name as refunded_by, t.refunded_at,
               (select dt.label from orders o join dining_table dt on dt.table_id = o.table_id
                 where o.txn_id = t.txn_id
                    or o.order_id in (select vo.order_id from voided_order vo where vo.txn_id = t.txn_id)  -- D56
                 limit 1) as table_label,
               (select count(*) from split_participant sp join bill_split b on b.split_id = sp.split_id where b.txn_id = t.txn_id) as split_n
          from transaction t left join staff s on s.staff_id = t.staff_id left join staff v on v.staff_id = t.voided_by
          left join staff r on r.staff_id = t.refunded_by
         where {DAY} between :f and :t and (:m = '' or t.method = :m) and (:s = '' or t.status = :s)
         order by t.paid_at desc, t.txn_id desc"""), {"f": frm, "t": to, "m": method or "", "s": status or ""}).mappings().all()
    nos = payment_service.receipt_no_map(db, [r["txn_id"] for r in rows])
    iso = lambda d: d and d.astimezone(clock.MY_TZ).isoformat(timespec="seconds")
    return {"from": frm.isoformat(), "to": to.isoformat(), "transactions": [{
        "txn_id": r["txn_id"], "receipt_no": nos[r["txn_id"]], "paid_at": iso(r["paid_at"]), "table_label": r["table_label"],
        "method": r["method"], "method_text": METHOD_TEXT[r["method"]], "staff": r["staff"] or "Self-paid", "status": r["status"],
        "total": fmt(r["total"]), "refund_amount": fmt(r["refund_amount"]), "reason": r["reason"],
        "voided_by": r["voided_by"], "voided_at": iso(r["voided_at"]), "refunded_by": r["refunded_by"], "refunded_at": iso(r["refunded_at"]),
        "split": r["split_n"] or 0, "refundable": fmt(r["total"] - r["refund_amount"]) if r["status"] != "Voided" else "0.00"} for r in rows]}


# FR-PY-03 – owner refund (full or part), never more than what was paid; the bill stays on record
def refund(db: Session, txn_id: int, data: RefundIn, owner: Staff) -> dict:
    txn = payment_service.get_txn(db, txn_id, lock=True)
    if txn.status == "Voided":
        raise Conflict("A voided transaction cannot be refunded.")
    left = txn.total - txn.refund_amount
    if data.amount > left:
        raise ValidationFailed({"amount": f"Refund can't exceed RM{fmt(left)}."})
    # D61: an online payment is refunded through its gateway first; if the gateway refuses, nothing is recorded
    co = payment_service.paid_checkout(db, txn)
    gateway_refund = (payment_service.refund_at_gateway(db, co["ref"], co["gateway"], data.amount, "requested_by_customer")
                      if co is not None else None)
    txn.refund_amount += data.amount
    txn.status, txn.reason, txn.refunded_by, txn.refunded_at = "Refunded", data.reason, owner.staff_id, clock.now()
    db.commit()
    return {"message": "Refund recorded", "refunded": fmt(data.amount), "method": METHOD_TEXT[txn.method],
            "gateway_refund": gateway_refund}


# FR-PY-02 – daily sales report; empty range → {empty: true}
def daily_sales(db: Session, frm: date | None, to: date | None, method: str | None = None) -> dict:
    frm, to = _range(frm, to)
    p = {"f": frm, "t": to, "m": method or ""}
    where = f"{DAY} between :f and :t and (:m = '' or t.method = :m)"
    tot = db.execute(text(f"""
        select count(*) filter (where t.status <> 'Voided') as bills,
               coalesce(sum(t.total - t.refund_amount) filter (where t.status <> 'Voided'), 0) as revenue,
               count(*) filter (where t.status = 'Voided') as voids,
               coalesce(sum(t.total) filter (where t.status = 'Voided'), 0) as void_amount,
               count(*) filter (where t.refund_amount > 0) as refunds,
               coalesce(sum(t.refund_amount), 0) as refund_amount
          from transaction t where {where}"""), p).mappings().one()
    if tot["bills"] == 0 and tot["voids"] == 0:
        first = db.execute(text("select min((paid_at at time zone 'Asia/Kuala_Lumpur')::date) from transaction")).scalar()
        return {"empty": True, "from": frm.isoformat(), "to": to.isoformat(), "first_sale": first and first.isoformat()}
    days = db.execute(text(f"""
        select {DAY} as d, count(*) as bills, sum(t.total - t.refund_amount) as revenue
          from transaction t where {where} and t.status <> 'Voided' group by 1 order by 1"""), p).mappings().all()
    methods = db.execute(text(f"""
        select t.method, count(*) as bills, sum(t.total - t.refund_amount) as revenue
          from transaction t where {where} and t.status <> 'Voided' group by 1"""), p).mappings().all()
    best = db.execute(text(f"""
        select m.name, sum(oi.quantity) as sold, sum(oi.quantity * oi.unit_price) as revenue
          from order_item oi join orders o on o.order_id = oi.order_id join transaction t on t.txn_id = o.txn_id
          join menu_item m on m.item_id = oi.item_id
         where {where} and t.status <> 'Voided' and not oi.is_reward
         group by m.name order by sold desc, m.name limit 5"""), p).mappings().all()
    voided = db.execute(text(f"""
        select t.txn_id, t.total, t.reason, t.status, t.refund_amount from transaction t
         where {where} and (t.status = 'Voided' or t.refund_amount > 0) order by t.paid_at"""), p).mappings().all()
    revenue = Decimal(tot["revenue"])
    full = {r["d"]: r for r in days}
    day_rows = []
    d = frm
    while d <= to:                                  # every day of the range, however long (#23)
        r = full.get(d)
        day_rows.append({"date": d.isoformat(), "bills": r["bills"] if r else 0, "revenue": fmt(r["revenue"] if r else 0)})
        d += timedelta(days=1)
    peak = max((Decimal(x["revenue"]) for x in day_rows), default=Decimal(0)) or Decimal(1)
    for x in day_rows:
        x["pct"] = int(Decimal(x["revenue"]) / peak * 100)
    mrow = {m["method"]: m for m in methods}
    chart = _chart(db, frm, to, where, p, day_rows)
    nos = payment_service.receipt_no_map(db, [v["txn_id"] for v in voided])
    return {"empty": False, "from": frm.isoformat(), "to": to.isoformat(),
            "revenue": fmt(revenue), "bills": tot["bills"], "average": fmt(revenue / tot["bills"]) if tot["bills"] else "0.00",
            "voids": tot["voids"], "refunds": tot["refunds"], "voids_refunds_amount": fmt(Decimal(tot["void_amount"]) + Decimal(tot["refund_amount"])),
            "days": day_rows, "chart": chart,
            "methods": [{"method": METHOD_TEXT[k], "bills": mrow[k]["bills"] if k in mrow else 0,
                         "revenue": fmt(mrow[k]["revenue"] if k in mrow else 0),
                         "share": f"{(Decimal(mrow[k]['revenue']) / revenue * 100):.1f}%" if k in mrow and revenue else "0.0%"} for k in ("Card", "EWallet", "OnlineBanking", "Cash")],
            "best_sellers": [{"name": b["name"], "sold": int(b["sold"]), "revenue": fmt(b["revenue"])} for b in best],
            "voids_and_refunds": [{"receipt_no": nos[v["txn_id"]], "status": v["status"], "amount": fmt(v["total"] if v["status"] == "Voided" else v["refund_amount"]),
                                   "reason": v["reason"]} for v in voided]}


MONTHLY_AFTER_DAYS = 62                             # longer ranges are charted by month, not by day


def _chart(db: Session, frm: date, to: date, where: str, p: dict, day_rows: list) -> dict:
    """Points for the sales chart on the Reports page. The grouping follows the chosen range:
    one day -> by hour, up to 62 days -> by day (reuses day_rows), longer -> by month."""
    if frm == to:
        rows = db.execute(text(f"""
            select extract(hour from (t.paid_at at time zone 'Asia/Kuala_Lumpur'))::int as k,
                   count(*) as bills, sum(t.total - t.refund_amount) as revenue
              from transaction t where {where} and t.status <> 'Voided' group by 1"""), p).mappings().all()
        got = {r["k"]: r for r in rows}
        points = [{"label": f"{h:02d}:00", "bills": got[h]["bills"] if h in got else 0,
                   "revenue": fmt(got[h]["revenue"] if h in got else 0)} for h in range(24)]
        return {"group": "hour", "points": points}
    if (to - frm).days < MONTHLY_AFTER_DAYS:
        points = [{"label": date.fromisoformat(d["date"]).strftime("%d %b").lstrip("0"), "bills": d["bills"],
                   "revenue": d["revenue"]} for d in day_rows]
        return {"group": "day", "points": points}
    rows = db.execute(text(f"""
        select date_trunc('month', {DAY})::date as k, count(*) as bills, sum(t.total - t.refund_amount) as revenue
          from transaction t where {where} and t.status <> 'Voided' group by 1"""), p).mappings().all()
    got = {r["k"]: r for r in rows}
    points, m = [], frm.replace(day=1)
    while m <= to:                                  # every month of the range, even with no sales
        r = got.get(m)
        points.append({"label": m.strftime("%b %Y"), "bills": r["bills"] if r else 0,
                       "revenue": fmt(r["revenue"] if r else 0)})
        m = (m + timedelta(days=32)).replace(day=1)
    return {"group": "month", "points": points}
