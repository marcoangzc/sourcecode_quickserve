"""Device records (issues #5, #28): no login, the phone sends a random X-Device-Id."""
import uuid
from datetime import datetime

from app.core import clock
from tests.conftest import _login, sql
from tests.test_orders import item, token
from tests.test_payments import tid

A, B = str(uuid.uuid4()), str(uuid.uuid4())


def order(client, db, dev, label="T3", dish="Teh Tarik", qty=1):
    h = {"X-Device-Id": dev} if dev else {}
    r = client.post("/api/public/orders", headers=h, json={"table_token": token(db, label), "payment_method": "Cash",
                                                           "items": [{"item_id": item(db, dish), "quantity": qty}]})
    assert r.status_code == 201, r.text
    return r.json()


def pay_cash(client, db, cashier, label="T3"):
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, label), "cash_tendered": "100"})
    assert r.status_code == 200, r.text
    return r.json()["receipt_token"]


def test_ticket_opens_this_orders_receipt_not_the_next_partys(client, db, frozen_clock):
    """Issue #5: phone A orders, its table pays; later a new party at the same table pays too.
    A's old ticket must open A's receipt, never the next party's."""
    frozen_clock.t = datetime.now(clock.MY_TZ)        # the ticket's JWT expiry is checked against the real clock
    cashier = _login(client, "aina")
    a = order(client, db, A)
    client.post(f"/api/orders/{a['order']['order_id']}/confirm", headers=cashier)
    receipt_a = pay_cash(client, db, cashier)
    frozen_clock.advance(minutes=30)
    b = order(client, db, B)
    client.post(f"/api/orders/{b['order']['order_id']}/confirm", headers=cashier)
    receipt_b = pay_cash(client, db, cashier)
    w = client.get(f"/api/public/payments/wait/{a['ticket']}").json()
    assert w == {"paid": True, "receipt_token": receipt_a} and receipt_a != receipt_b


def test_ticket_not_paid_until_its_order_is_paid(client, db, frozen_clock):
    frozen_clock.t = datetime.now(clock.MY_TZ)
    a = order(client, db, A)
    assert client.get(f"/api/public/payments/wait/{a['ticket']}").json() == {"paid": False, "receipt_token": None}


def test_your_orders_hides_other_phones_rejected_orders(client, db, frozen_clock):
    """Issue #28: a new party must not see an earlier party's rejected orders and staff reasons."""
    frozen_clock.t = datetime.now(clock.MY_TZ)        # the sitting starts at the table's QR time (real clock in the seed)
    cashier = _login(client, "aina")
    gone = order(client, db, A)["order"]["order_id"]
    client.post(f"/api/orders/{gone}/reject", headers=cashier, json={"reason": "QA cleanup"})
    live = order(client, db, B)["order"]["order_id"]
    mine = client.get("/api/public/table-orders", params={"table_token": token(db)}, headers={"X-Device-Id": B}).json()
    assert [o["order_id"] for o in mine["orders"]] == [live]
    theirs = client.get("/api/public/table-orders", params={"table_token": token(db)}, headers={"X-Device-Id": A}).json()
    assert {o["order_id"] for o in theirs["orders"]} == {gone, live}          # A still sees its own rejection
    anon = client.get("/api/public/table-orders", params={"table_token": token(db)}).json()
    assert [o["order_id"] for o in anon["orders"]] == [live]                 # no device: active orders only


def test_my_orders_lists_only_this_phones_orders_and_receipts(client, db, cashier):
    a1 = order(client, db, A)["order"]["order_id"]
    b1 = order(client, db, B)["order"]["order_id"]
    for o in (a1, b1):
        client.post(f"/api/orders/{o}/confirm", headers=cashier)
    rt = pay_cash(client, db, cashier)
    a2 = order(client, db, A, label="T4")["order"]["order_id"]               # still open, another table
    r = client.get("/api/public/my-orders", headers={"X-Device-Id": A}).json()
    assert [o["order_id"] for o in r["orders"]] == [a2, a1]                  # newest first, only A's
    assert r["orders"][0]["receipt_token"] is None and r["orders"][1]["receipt_token"] == rt
    assert [x["receipt_token"] for x in r["receipts"]] == [rt]
    assert r["receipts"][0]["orders"] == [a1] and r["receipts"][0]["table_label"] == "T3"


def test_my_orders_needs_a_device_id(client):
    assert client.get("/api/public/my-orders").status_code == 400
    assert client.get("/api/public/my-orders", headers={"X-Device-Id": "not-a-uuid"}).status_code == 400


def test_bad_or_missing_device_id_never_blocks_ordering(client, db):
    order(client, db, None)
    order(client, db, "not-a-uuid")
    assert sql(db, "select count(*) from orders where device_id is not null").scalar() == 0


# #39 – an old table link says why it stopped working, and leads the phone that ordered to its receipt
def test_qr_status_after_payment_and_after_edit(client, db, cashier, owner):
    old = token(db, "T7")
    order(client, db, A, "T7")
    oid = sql(db, "select max(order_id) from orders").scalar()
    client.post(f"/api/orders/{oid}/confirm", headers=cashier)
    rt = pay_cash(client, db, cashier, "T7")
    st = lambda tok, dev=None: client.get("/api/public/qr-status", params={"table_token": tok},
                                          headers={"X-Device-Id": dev} if dev else {}).json()
    assert st(old, A) == {"reason": "Paid", "table_label": "T7", "receipt_token": rt}
    assert st(old, B)["receipt_token"] is None and st(old)["receipt_token"] is None
    assert st(token(db, "T7"))["reason"] == "Current"
    # staff edit the table: the QR is replaced, not paid
    before = token(db, "T7")
    client.patch(f"/api/tables/{tid(db, 'T7')}", headers=owner, json={"label": "T7", "capacity": 5, "area": "Indoor"})
    assert st(before, A) == {"reason": "Replaced", "table_label": "T7", "receipt_token": None}
    assert st("nonsense")["reason"] == "Unknown"
