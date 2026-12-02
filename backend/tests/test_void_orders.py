"""D56: voiding a payment puts its orders back on the table's bill; the voided receipt keeps its lines;
points earned on the voided bill are taken back."""
from tests.conftest import sql
from tests.test_orders import place
from tests.test_payments import CASE_21_50, confirmed, tid

OWNER = {"owner_login_id": "meiling", "owner_password": "Demo@1234"}


def pay(client, db, cashier, label="T9", **extra):
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, label), "cash_tendered": "50", **extra})
    assert r.status_code == 200, r.text
    rt = r.json()["receipt_token"]
    return rt, sql(db, "select txn_id from transaction where receipt_token=:r", r=rt).scalar()


def void(client, cashier, txn, reason="Charged to the wrong table"):
    return client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": reason, **OWNER})


def test_void_puts_orders_back_on_the_bill(client, db, cashier):
    o = confirmed(client, db, cashier, CASE_21_50, label="T9")
    rt, txn = pay(client, db, cashier)
    assert client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier).json()["orders"] == []
    r = void(client, cashier, txn).json()
    assert r["restored"] == {"table_id": tid(db, "T9"), "label": "T9", "orders": [o["order_id"]], "other_unpaid_orders": []}
    # back on T9's bill: same amount, payable again
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier).json()
    assert b["orders"] == [o["order_id"]] and b["total"] == "25.05"
    assert sql(db, "select txn_id from orders where order_id=:o", o=o["order_id"]).scalar() is None
    # the voided receipt still lists what it covered
    rc = client.get(f"/api/public/receipts/{rt}").json()
    assert rc["status"] == "Voided" and rc["table_label"] == "T9" and [l["name"] for l in rc["lines"]]
    # charged again correctly → a new receipt; the voided one keeps its lines
    rt2, txn2 = pay(client, db, cashier)
    assert txn2 != txn and sql(db, "select txn_id from orders where order_id=:o", o=o["order_id"]).scalar() == txn2
    assert client.get(f"/api/public/receipts/{rt}").json()["lines"] == client.get(f"/api/public/receipts/{rt2}").json()["lines"]


def test_void_then_cancel_restores_the_order(client, db, cashier):
    o = confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier)
    assert client.post(f"/api/orders/{o['order_id']}/cancel", headers=cashier, json={"reason": "Paid twice"}).status_code == 409
    void(client, cashier, txn, "Recorded twice")
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=cashier, json={"reason": "Customer never paid"})
    assert r.status_code == 200, r.text


def test_void_takes_back_points_once(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    before = sql(db, "select points from member where phone='0167788990'").scalar()
    _, txn = pay(client, db, cashier, member_phone="0167788990")
    assert sql(db, "select points from member where phone='0167788990'").scalar() == before + 25
    assert void(client, cashier, txn).json()["points_reversed"] == 25
    assert sql(db, "select points from member where phone='0167788990'").scalar() == before
    mv = sql(db, "select type, points from points_movement where txn_id=:t order by movement_id", t=txn).all()
    assert [tuple(x) for x in mv] == [("Earn", 25), ("Adjust", -25)]
    pay(client, db, cashier, member_phone="0167788990")                       # paid again: earned once in total
    assert sql(db, "select points from member where phone='0167788990'").scalar() == before + 25


def test_void_reports_other_unpaid_orders_on_the_table(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier)
    n = place(client, db, [("Teh Tarik", 1, None)], label="T9")                # next party already ordering
    r = void(client, cashier, txn).json()
    assert r["restored"]["other_unpaid_orders"] == [n["order_id"]]


def test_history_keeps_the_table_of_a_voided_payment(client, db, cashier, owner):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier)
    void(client, cashier, txn)
    row = next(t for t in client.get("/api/transactions", headers=owner).json()["transactions"] if t["txn_id"] == txn)
    assert row["status"] == "Voided" and row["table_label"] == "T9"


# D57 – a customer who joined while paying is no longer a member once that payment is voided
def test_void_undoes_a_join_made_in_that_payment(client, db, cashier, owner):
    client.put("/api/settings/membership", headers=owner, json={"rm_per_point": 1, "membership_fee": "10.00"})
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")
    assert sql(db, "select status from member where phone='0199999999'").scalar() == "Active"
    r = void(client, cashier, txn, "Charged to the wrong table").json()
    assert r["membership"] == {"name": "Ali", "phone": "0199999999", "undone": True}
    assert sql(db, "select status, points from member where phone='0199999999'").one() == ("Inactive", 0)
    # charging again: the phone counts as "not a member" and can join again (same row, fee on the new bill)
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "0199999999"}).json()
    assert b["can_join"] is True and b["member"] is None
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "0199999999", "join_name": "Ali"}).json()
    assert b["membership_fee"] == "10.00" and "member_phone" not in b["errors"]
    _, txn2 = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")
    assert sql(db, "select count(*) from member where phone='0199999999'").scalar() == 1
    assert sql(db, "select status, joined_txn_id from member where phone='0199999999'").one() == ("Active", txn2)


def test_void_keeps_a_membership_that_was_used_since(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")
    confirmed(client, db, cashier, [("Teh Tarik", 1, None)], label="T8")
    pay(client, db, cashier, label="T8", member_phone="0199999999")             # used the membership again
    r = void(client, cashier, txn).json()
    assert r["membership"] == {"name": "Ali", "phone": "0199999999", "undone": False}
    assert sql(db, "select status from member where phone='0199999999'").scalar() == "Active"


def test_staff_can_register_a_phone_whose_join_was_undone(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")
    void(client, cashier, txn)
    r = client.post("/api/members", headers=cashier, json={"name": "Ali Bin Abu", "phone": "0199999999"})
    assert r.status_code in (200, 201), r.text
    assert sql(db, "select count(*), max(status), max(name) from member where phone='0199999999'").one() == (1, "Active", "Ali Bin Abu")


def test_void_without_join_reports_no_membership(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier, member_phone="0167788990")
    assert void(client, cashier, txn).json()["membership"] is None


def test_kept_member_deactivated_later_is_not_an_undone_join(client, db, cashier, owner):
    """A membership kept by a void is no longer tied to it: deactivating it later must not free the phone."""
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    _, txn = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")
    confirmed(client, db, cashier, [("Teh Tarik", 1, None)], label="T8")
    pay(client, db, cashier, label="T8", member_phone="0199999999")
    assert void(client, cashier, txn).json()["membership"]["undone"] is False
    assert sql(db, "select joined_txn_id from member where phone='0199999999'").scalar() is None
    mid = sql(db, "select member_id from member where phone='0199999999'").scalar()
    sql(db, "update member set status='Inactive' where member_id=:m", m=mid)          # owner deactivates later
    r = client.post("/api/members", headers=cashier, json={"name": "Somebody Else", "phone": "0199999999"})
    assert r.status_code == 409
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "0199999999"}).json()
    assert b["errors"]["member_phone"] == "Ali's membership is inactive."


def test_transaction_says_when_the_customer_joined_in_it(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    rt, txn = pay(client, db, cashier, member_phone="0199999999", join_name="Ali")    # fee RM0 by default
    assert client.get(f"/api/transactions/{txn}", headers=cashier).json()["member_joined"] is True
    confirmed(client, db, cashier, [("Teh Tarik", 1, None)], label="T8")
    _, txn2 = pay(client, db, cashier, label="T8", member_phone="0199999999")
    assert client.get(f"/api/transactions/{txn2}", headers=cashier).json()["member_joined"] is False
