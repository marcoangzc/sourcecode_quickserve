"""Module 5 – Transactions, refunds and the daily sales report (Ang Zi Chen). FR-PY-02, FR-PY-03.
Sums are done in SQL so the report returns within 5 s (NFR-03). Voided rows are never hidden."""
from calendar import monthrange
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
    nos = payment_service.receipt_no_map(db, [v["txn_id"] for v in voided])
    return {"empty": False, "from": frm.isoformat(), "to": to.isoformat(),
            "revenue": fmt(revenue), "bills": tot["bills"], "average": fmt(revenue / tot["bills"]) if tot["bills"] else "0.00",
            "voids": tot["voids"], "refunds": tot["refunds"], "voids_refunds_amount": fmt(Decimal(tot["void_amount"]) + Decimal(tot["refund_amount"])),
            "days": day_rows,
            "methods": [{"method": METHOD_TEXT[k], "bills": mrow[k]["bills"] if k in mrow else 0,
                         "revenue": fmt(mrow[k]["revenue"] if k in mrow else 0),
                         "share": f"{(Decimal(mrow[k]['revenue']) / revenue * 100):.1f}%" if k in mrow and revenue else "0.0%"} for k in ("Card", "EWallet", "OnlineBanking", "Cash")],
            "best_sellers": [{"name": b["name"], "sold": int(b["sold"]), "revenue": fmt(b["revenue"])} for b in best],
            "voids_and_refunds": [{"receipt_no": nos[v["txn_id"]], "status": v["status"], "amount": fmt(v["total"] if v["status"] == "Voided" else v["refund_amount"]),
                                   "reason": v["reason"]} for v in voided]}


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def _period_bounds(mode: str, offset: int) -> dict:
    today = clock.today()
    if mode == "day":
        d = today + timedelta(days=offset)
        prev = d - timedelta(days=1)
        header_range = d.strftime("%a, %d %b %Y").replace(" 0", " ")
        suffix = " · Today" if offset == 0 else (" · Yesterday" if offset == -1 else "")
        return {
            "frm": d, "to": d, "prev_frm": prev, "prev_to": prev,
            "header_range": header_range,
            "nav_label": f"{header_range}{suffix}",
            "chart_title": f"Sales trend · Hourly ({header_range})",
            "chart_subtitle": "Y-axis: Sales (RM) · X-axis: Hour of day",
            "breakdown_title": "Hourly sales",
            "breakdown_col": "Hour",
        }
    if mode == "month":
        y, m = _shift_month(today.year, today.month, offset)
        last_day = monthrange(y, m)[1]
        frm, to = date(y, m, 1), date(y, m, last_day)
        py, pm = _shift_month(y, m, -1)
        prev_frm, prev_to = date(py, pm, 1), date(py, pm, monthrange(py, pm)[1])
        mon_short = frm.strftime("%b")
        mon_long = frm.strftime("%B")
        return {
            "frm": frm, "to": to, "prev_frm": prev_frm, "prev_to": prev_to,
            "header_range": f"1 {mon_short} to {last_day} {mon_short} {y}",
            "nav_label": f"{mon_short} {y}",
            "chart_title": f"Sales trend · Daily ({mon_long} {y})",
            "chart_subtitle": f"Y-axis: Sales (RM) · X-axis: Day of {mon_long}",
            "breakdown_title": "Daily sales",
            "breakdown_col": "Date",
        }
    if mode == "year":
        y = today.year + offset
        frm, to = date(y, 1, 1), date(y, 12, 31)
        prev_frm, prev_to = date(y - 1, 1, 1), date(y - 1, 12, 31)
        return {
            "frm": frm, "to": to, "prev_frm": prev_frm, "prev_to": prev_to,
            "header_range": f"1 Jan to 31 Dec {y}",
            "nav_label": f"Year {y}",
            "chart_title": f"Sales trend · Monthly ({y})",
            "chart_subtitle": "Y-axis: Sales (RM) · X-axis: Month (Jan – Dec)",
            "breakdown_title": "Monthly sales",
            "breakdown_col": "Month",
        }
    # default: week (7-day rolling window ending today + offset*7)
    to = today + timedelta(days=offset * 7)
    frm = to - timedelta(days=6)
    prev_to = frm - timedelta(days=1)
    prev_frm = prev_to - timedelta(days=6)
    s_lbl = f"{frm.day} {frm.strftime('%b')}"
    e_lbl = f"{to.day} {to.strftime('%b')}"
    header_range = f"{s_lbl} to {e_lbl} {to.year}"
    nav_label = f"Last 7 days · {s_lbl} to {e_lbl}" if offset == 0 else header_range
    return {
        "frm": frm, "to": to, "prev_frm": prev_frm, "prev_to": prev_to,
        "header_range": header_range,
        "nav_label": nav_label,
        "chart_title": "Sales trend · Daily (Last 7 days)" if offset == 0 else f"Sales trend · Daily ({s_lbl} – {e_lbl})",
        "chart_subtitle": f"Y-axis: Sales (RM) · X-axis: Day ({s_lbl} – {e_lbl})" if offset == 0 else "Y-axis: Sales (RM) · X-axis: Day",
        "breakdown_title": "Daily sales",
        "breakdown_col": "Date",
    }


def analytics(db: Session, mode: str = "week", offset: int = 0, method: str | None = None) -> dict:
    if mode not in ("day", "week", "month", "year"):
        raise ValidationFailed({"mode": "Unsupported report mode."})
    meta = _period_bounds(mode, offset)
    p = {"f": meta["frm"], "t": meta["to"], "m": method or ""}
    where = f"{DAY} between :f and :t and (:m = '' or t.method = :m)"

    tot = db.execute(text(f"""
        select count(*) filter (where t.status <> 'Voided') as bills,
               coalesce(sum(t.total - t.refund_amount) filter (where t.status <> 'Voided'), 0) as revenue,
               count(*) filter (where t.status = 'Voided') as voids,
               coalesce(sum(t.total) filter (where t.status = 'Voided'), 0) as void_amount,
               count(*) filter (where t.refund_amount > 0) as refunds,
               coalesce(sum(t.refund_amount), 0) as refund_amount
          from transaction t where {where}"""), p).mappings().one()

    prev_rev = Decimal(db.execute(text(f"""
        select coalesce(sum(t.total - t.refund_amount), 0)
          from transaction t
         where {DAY} between :pf and :pt and (:m = '' or t.method = :m) and t.status <> 'Voided'"""),
        {"pf": meta["prev_frm"], "pt": meta["prev_to"], "m": method or ""}).scalar() or 0)

    revenue = Decimal(tot["revenue"])
    delta_pct = float(((revenue - prev_rev) / prev_rev * 100).quantize(Decimal("0.1"))) if prev_rev > 0 else None

    # Build time series
    if mode == "day":
        rows = db.execute(text(f"""
            select extract(hour from (t.paid_at at time zone 'Asia/Kuala_Lumpur'))::int as k,
                   count(*) as bills, sum(t.total - t.refund_amount) as revenue
              from transaction t where {where} and t.status <> 'Voided' group by 1 order by 1"""), p).mappings().all()
        by_k = {int(r["k"]): r for r in rows}
        series = [{"hour": h, "label": f"{h:02d}:00",
                   "bills": int(by_k[h]["bills"]) if h in by_k else 0,
                   "revenue": fmt(by_k[h]["revenue"] if h in by_k else 0)} for h in range(24)]
    elif mode == "year":
        rows = db.execute(text(f"""
            select extract(month from (t.paid_at at time zone 'Asia/Kuala_Lumpur'))::int as k,
                   count(*) as bills, sum(t.total - t.refund_amount) as revenue
              from transaction t where {where} and t.status <> 'Voided' group by 1 order by 1"""), p).mappings().all()
        by_k = {int(r["k"]): r for r in rows}
        series = [{"month": m, "label": date(2026, m, 1).strftime("%b"),
                   "bills": int(by_k[m]["bills"]) if m in by_k else 0,
                   "revenue": fmt(by_k[m]["revenue"] if m in by_k else 0)} for m in range(1, 13)]
    else:
        rows = db.execute(text(f"""
            select {DAY} as d, count(*) as bills, sum(t.total - t.refund_amount) as revenue
              from transaction t where {where} and t.status <> 'Voided' group by 1 order by 1"""), p).mappings().all()
        by_d = {r["d"]: r for r in rows}
        series = []
        d = meta["frm"]
        while d <= meta["to"]:
            r = by_d.get(d)
            lbl = f"{d.day} {d.strftime('%b')}" if mode == "month" else f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"
            series.append({"date": d.isoformat(), "label": lbl,
                           "bills": int(r["bills"]) if r else 0,
                           "revenue": fmt(r["revenue"] if r else 0)})
            d += timedelta(days=1)

    peak = max((Decimal(x["revenue"]) for x in series), default=Decimal(0)) or Decimal(1)
    for x in series:
        x["pct"] = int(Decimal(x["revenue"]) / peak * 100)

    # Full payment method breakdown for the period (unfiltered by method so table shows all shares)
    all_methods = db.execute(text(f"""
        select t.method, count(*) as bills, sum(t.total - t.refund_amount) as revenue
          from transaction t
         where {DAY} between :f and :t and t.status <> 'Voided'
         group by 1"""), {"f": meta["frm"], "t": meta["to"]}).mappings().all()
    mrow = {m["method"]: m for m in all_methods}
    unfiltered_rev = sum((Decimal(m["revenue"]) for m in all_methods), Decimal(0))

    best = db.execute(text(f"""
        select m.name, sum(oi.quantity) as sold, sum(oi.quantity * oi.unit_price) as revenue
          from order_item oi join orders o on o.order_id = oi.order_id join transaction t on t.txn_id = o.txn_id
          join menu_item m on m.item_id = oi.item_id
         where {where} and t.status <> 'Voided' and not oi.is_reward
         group by m.name order by sold desc, m.name limit 6"""), p).mappings().all()

    return {
        "mode": mode,
        "offset": offset,
        "from": meta["frm"].isoformat(),
        "to": meta["to"].isoformat(),
        "header_range": meta["header_range"],
        "nav_label": meta["nav_label"],
        "chart_title": meta["chart_title"],
        "chart_subtitle": meta["chart_subtitle"],
        "breakdown_title": meta["breakdown_title"],
        "breakdown_col": meta["breakdown_col"],
        "revenue": fmt(revenue),
        "bills": int(tot["bills"]),
        "average": fmt(revenue / tot["bills"]) if tot["bills"] else "0.00",
        "delta_pct": delta_pct,
        "voids": int(tot["voids"]),
        "refunds": int(tot["refunds"]),
        "voids_refunds_amount": fmt(Decimal(tot["void_amount"]) + Decimal(tot["refund_amount"])),
        "series": series,
        "methods": [{
            "key": k,
            "method": METHOD_TEXT[k],
            "bills": int(mrow[k]["bills"]) if k in mrow else 0,
            "revenue": fmt(mrow[k]["revenue"] if k in mrow else 0),
            "share": round(float(Decimal(mrow[k]["revenue"]) / unfiltered_rev * 100), 1) if k in mrow and unfiltered_rev else 0.0,
        } for k in ("Card", "EWallet", "OnlineBanking", "Cash")],
        "best_sellers": [{"name": b["name"], "sold": int(b["sold"]), "revenue": fmt(b["revenue"])} for b in best],
    }


