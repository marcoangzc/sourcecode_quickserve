"""Issue #26: the cashier is told when a customer chose "Pay at the counter"."""
from tests.conftest import sql
from tests.test_orders import place, token
from tests.test_payments import CASE_35_40, tid


def tile(client, cashier, label):
    g = client.get("/api/tables/status", headers=cashier).json()
    return next(t for a in g["areas"] for t in a["tables"] if t["label"] == label), g


def ready(client, db, cashier, label="T3", serve=False):
    o = place(client, db, CASE_35_40, label=label)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    if serve:
        client.post(f"/api/orders/{o['order_id']}/serve", headers=cashier)
    return o


def test_pay_at_counter_shows_awaiting_payment_at_counter(client, db, cashier, owner):
    ready(client, db, cashier)                                   # confirmed, still in the kitchen
    t, _ = tile(client, cashier, "T3")
    assert t["status"] == "Waiting for food" and t["at_counter"] is False
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db)})
    t, g = tile(client, cashier, "T3")
    assert t["status"] == "Awaiting payment" and t["at_counter"] is True and t["at_counter_minutes"] == 0
    assert g["counter_requests"] == [{"table_id": tid(db, "T3"), "label": "T3", "area": t["area"],
                                      "amount": "41.30", "minutes_ago": 0}]
    home = client.get("/api/home/summary", headers=owner).json()
    assert [r["label"] for r in home["counter_requests"]] == ["T3"]


def test_signal_clears_when_the_table_pays(client, db, cashier):
    ready(client, db, cashier)
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db)})
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    t, g = tile(client, cashier, "T3")
    assert t["at_counter"] is False and g["counter_requests"] == []
    assert sql(db, "select pay_at_counter_since from dining_table where label='T3'").scalar() is None


def test_signal_clears_when_customer_pays_online_instead(client, db, cashier):
    ready(client, db, cashier)
    tok = token(db)
    client.post("/api/public/payments/cash-intent", json={"table_token": tok})
    assert client.post("/api/public/payments/online", json={"table_token": tok, "method": "Card"}).status_code == 200
    assert tile(client, cashier, "T3")[0]["at_counter"] is False


def test_signal_expires_after_30_minutes(client, db, cashier, frozen_clock):
    ready(client, db, cashier, serve=True)
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db)})
    frozen_clock.advance(minutes=29)
    assert tile(client, cashier, "T3")[0]["at_counter_minutes"] == 29
    frozen_clock.advance(minutes=1)
    t, g = tile(client, cashier, "T3")
    assert t["at_counter"] is False and t["status"] == "Awaiting payment" and g["counter_requests"] == []   # served: still unpaid


def test_nothing_to_pay_does_not_raise_the_signal(client, db, cashier):
    place(client, db, CASE_35_40)                                # pending only: not billable yet
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db)})
    assert sql(db, "select pay_at_counter_since from dining_table where label='T3'").scalar() is None


def test_orders_list_carries_counter_requests(client, db, cashier):
    """The Orders page shows the banner from its own poll (no extra /api/tables/status call)."""
    ready(client, db, cashier)
    assert client.get("/api/orders?status=Pending", headers=cashier).json()["counter_requests"] == []
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db)})
    for st in ("Pending", "Confirmed", "Served"):
        r = client.get(f"/api/orders?status={st}", headers=cashier).json()
        assert [c["label"] for c in r["counter_requests"]] == ["T3"] and r["counter_requests"][0]["amount"] == "41.30"


# ---------------------------------------------------------------- issue #40: the Pay page's phone and voucher reach the cashier
def test_cash_intent_passes_phone_and_voucher_to_the_cashier(client, db, cashier):
    from tests.test_orders import place, token
    from tests.test_payments import tid
    o = place(client, db, [("Teh Tarik", 2, None)], label="T6")
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    t6 = tid(db, "T6")
    assert client.get(f"/api/bill/{t6}", headers=cashier).json()["counter"] is None
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db, "T6"), "member_phone": "012-345 6789", "voucher_code": " raya5 "})
    assert client.get(f"/api/bill/{t6}", headers=cashier).json()["counter"] == {"member_phone": "0123456789", "voucher_code": "RAYA5", "join_name": None}
    # paid: cleared with the new QR
    client.post("/api/payments/cash", headers=cashier, json={"table_id": t6, "cash_tendered": "50"})
    o2 = place(client, db, [("Teh Tarik", 1, None)], label="T6")
    client.post(f"/api/orders/{o2['order_id']}/confirm", headers=cashier)
    assert client.get(f"/api/bill/{t6}", headers=cashier).json()["counter"] is None


def test_cash_intent_ignores_a_bad_phone(client, db, cashier):
    from tests.test_orders import place, token
    from tests.test_payments import tid
    o = place(client, db, [("Teh Tarik", 2, None)], label="T6")
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    client.post("/api/public/payments/cash-intent", json={"table_token": token(db, "T6"), "member_phone": "12345"})
    assert client.get(f"/api/bill/{tid(db, 'T6')}", headers=cashier).json()["counter"] is None


# the counter banner shows what the customer will pay: voucher and 5 sen rounding included
def test_counter_banner_amount_matches_the_customer_screen(client, db, cashier):
    from tests.test_orders import place, token
    from tests.test_payments import tid
    o = place(client, db, [("Teh Tarik", 14, None)], label="T6")      # over the voucher's RM30 minimum
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    r = client.post("/api/public/payments/cash-intent", json={"table_token": token(db, "T6"), "voucher_code": "RAYA5"}).json()
    banner = client.get("/api/orders", headers=cashier).json()["counter_requests"]
    panel = client.get(f"/api/bill/{tid(db, 'T6')}", headers=cashier, params={"voucher_code": "RAYA5"}).json()
    assert [c["amount"] for c in banner if c["label"] == "T6"] == [r["total"]] == [panel["total"]]
    assert panel["discount"] != "0.00" and r["total"].endswith(("0", "5"))


# the table detail shows the same amount as the banner (voucher from the Pay page applied)
def test_table_detail_uses_the_counter_voucher(client, db, cashier):
    from tests.test_orders import place, token
    from tests.test_payments import tid
    o = place(client, db, [("Teh Tarik", 14, None)], label="T6")
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    plain = client.get(f"/api/tables/{tid(db, 'T6')}/bill", headers=cashier).json()
    assert plain["voucher_code"] is None and plain["discount"] is None
    r = client.post("/api/public/payments/cash-intent", json={"table_token": token(db, "T6"), "voucher_code": "RAYA5"}).json()
    b = client.get(f"/api/tables/{tid(db, 'T6')}/bill", headers=cashier).json()
    assert b["voucher_code"] == "RAYA5" and b["discount"] == "5.00" and b["total"] == r["total"] != plain["total"]
