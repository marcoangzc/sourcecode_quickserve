"""Step 9 – transactions, refunds and reports (FR-PY-02, FR-PY-03)."""
from tests.conftest import sql
from tests.test_payments import CASE_21_50, CASE_35_40, confirmed, tid


def pay(client, db, cashier, lines, label, **extra):
    confirmed(client, db, cashier, lines, label=label)
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, label), "cash_tendered": "100", **extra})
    return sql(db, "select txn_id from transaction where receipt_token=:r", r=r.json()["receipt_token"]).scalar()


def test_history_keeps_voided(client, db, cashier, owner):
    a = pay(client, db, cashier, CASE_35_40, "T3")
    b = pay(client, db, cashier, CASE_21_50, "T9")
    client.post(f"/api/transactions/{b}/void", headers=cashier, json={"reason": "Wrong table", "owner_login_id": "meiling", "owner_password": "Demo@1234"})
    h = client.get("/api/transactions", headers=owner).json()["transactions"]
    assert [t["txn_id"] for t in h] == [b, a] and h[0]["status"] == "Voided" and h[0]["voided_by"] == "Mei Ling"
    assert h[1]["staff"] == "Aina" and h[1]["receipt_no"].startswith("R-20261119-")
    assert client.get("/api/transactions", headers=cashier).status_code == 403


def test_refund_rules(client, db, cashier, owner):
    a = pay(client, db, cashier, CASE_35_40, "T3")                    # bill 41.28, paid 41.30 in cash
    r = client.post(f"/api/transactions/{a}/refund", headers=owner, json={"amount": "50.00", "reason": "x"})
    assert r.status_code == 400 and r.json()["fields"]["amount"] == "Refund can't exceed RM41.30."
    assert client.post(f"/api/transactions/{a}/refund", headers=owner, json={"amount": "9.50", "reason": ""}).status_code == 400
    r = client.post(f"/api/transactions/{a}/refund", headers=owner, json={"amount": "9.50", "reason": "Nasi Lemak Ayam served cold"})
    assert r.json()["message"] == "Refund recorded"
    t = client.get("/api/transactions", headers=owner).json()["transactions"][0]
    assert t["status"] == "Refunded" and t["refund_amount"] == "9.50" and t["total"] == "41.30" and t["refunded_by"] == "Mei Ling"
    r = client.post(f"/api/transactions/{a}/refund", headers=owner, json={"amount": "31.81", "reason": "more"})
    assert r.json()["fields"]["amount"] == "Refund can't exceed RM31.80."
    assert client.post(f"/api/transactions/{a}/refund", headers=cashier, json={"amount": "1", "reason": "x"}).status_code == 403


def test_daily_sales(client, db, cashier, owner):
    a = pay(client, db, cashier, CASE_35_40, "T3")                    # 41.28 → cash 41.30
    pay(client, db, cashier, CASE_21_50, "T9")                        # 25.07 → cash 25.05
    c = pay(client, db, cashier, [("Teh Tarik", 1, None)], "T5")       # 2.92 → cash 2.90
    client.post(f"/api/transactions/{c}/void", headers=cashier, json={"reason": "Test", "owner_login_id": "meiling", "owner_password": "Demo@1234"})
    client.post(f"/api/transactions/{a}/refund", headers=owner, json={"amount": "1.28", "reason": "x"})
    r = client.get("/api/reports/daily-sales", headers=owner, params={"from": "2026-11-13", "to": "2026-11-19"}).json()
    assert r["empty"] is False and r["bills"] == 2 and r["revenue"] == "65.07"                  # 41.30 − 1.28 + 25.05
    assert r["voids"] == 1 and r["refunds"] == 1 and r["voids_refunds_amount"] == "4.18"     # void 2.90 + refund 1.28
    assert len(r["days"]) == 7 and r["days"][-1]["revenue"] == "65.07"
    assert {m["method"]: m["bills"] for m in r["methods"]} == {"Card": 0, "E-wallet": 0, "Online banking": 0, "Cash": 2}
    assert r["best_sellers"][0]["name"] == "Teh Tarik" and r["best_sellers"][0]["sold"] == 3


def test_empty_range(client, db, cashier, owner):
    pay(client, db, cashier, CASE_21_50, "T9")
    r = client.get("/api/reports/daily-sales", headers=owner, params={"from": "2026-06-01", "to": "2026-06-07"}).json()
    assert r == {"empty": True, "from": "2026-06-01", "to": "2026-06-07", "first_sale": "2026-11-19"}


def test_daily_sales_chart_grouping(client, db, cashier, owner):
    """The chart groups by hour for one day, by day up to 62 days, and by month for longer ranges."""
    pay(client, db, cashier, CASE_35_40, "T3")                        # paid 19 Nov 12:00, cash 41.30
    get = lambda f, t: client.get("/api/reports/daily-sales", headers=owner, params={"from": f, "to": t}).json()["chart"]
    day = get("2026-11-19", "2026-11-19")
    assert day["group"] == "hour" and len(day["points"]) == 24
    assert day["points"][12] == {"label": "12:00", "bills": 1, "revenue": "41.30"}
    week = get("2026-11-13", "2026-11-19")
    assert week["group"] == "day" and len(week["points"]) == 7 and week["points"][-1]["label"] == "19 Nov"
    year = get("2026-01-01", "2026-12-31")
    assert year["group"] == "month" and len(year["points"]) == 12
    assert year["points"][10] == {"label": "Nov 2026", "bills": 1, "revenue": "41.30"}
