"""Backend parts of QA round 2 (regression run 2026-11-24T17-29-46Z): #21 #44 #46 #48 #50 #53."""
from tests.conftest import sql
from tests.test_menu import dish
from tests.test_orders import item, place, token
from tests.test_payments import CASE_35_40, tid


# #44 – the staff bill says when an order is still waiting, before the cashier clicks
def test_staff_bill_reports_pending_orders(client, db, cashier):
    a = place(client, db, CASE_35_40)
    b = client.get(f"/api/bill/{tid(db, 'T3')}", headers=cashier).json()
    assert b["has_pending"] is True and b["pending_orders"] == [a["order_id"]] and b["orders"] == []
    client.post(f"/api/orders/{a['order_id']}/confirm", headers=cashier)
    c = place(client, db, [("Teh Tarik", 1, None)])                      # a second order, still pending
    b = client.get(f"/api/bill/{tid(db, 'T3')}", headers=cashier).json()
    assert b["has_pending"] is True and b["pending_orders"] == [c["order_id"]] and b["orders"] == [a["order_id"]]
    client.post(f"/api/orders/{c['order_id']}/confirm", headers=cashier)
    b = client.get(f"/api/bill/{tid(db, 'T3')}", headers=cashier).json()
    assert b["has_pending"] is False and b["pending_orders"] == []


# #48 – a dish staff added comes back with was_quantity 0
def test_added_line_has_was_quantity_zero(client, db, cashier):
    o = place(client, db, [("Roti Canai (2 pcs)", 1, None)])
    client.put(f"/api/orders/{o['order_id']}/items", headers=cashier,
               json={"items": [{"item_id": item(db, "Roti Canai (2 pcs)"), "quantity": 3}, {"item_id": item(db, "Teh Tarik"), "quantity": 1}]})
    s = client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()
    by = {l["name"]: l for l in s["lines"]}
    assert by["Roti Canai (2 pcs)"]["was_quantity"] == 1 and by["Teh Tarik"]["was_quantity"] == 0 and by["Teh Tarik"]["was_total"] == "0.00"


def test_unedited_order_has_no_was_quantity(client, db):
    o = place(client, db, [("Roti Canai (2 pcs)", 1, None)])
    s = client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()
    assert s["lines"][0]["was_quantity"] is None and s["changed"] is False


# #46 – saving a table unchanged keeps its QR; PATCH returns live_status
def test_save_table_unchanged_keeps_qr(client, owner, db):
    t = tid(db, "T2")
    old = token(db, "T2")
    r = client.patch(f"/api/tables/{t}", headers=owner, json={"label": "T2", "capacity": 2, "area": "Indoor"})
    assert r.status_code == 200 and r.json()["qr_token"] == old and r.json()["live_status"] == "Free"
    assert client.get("/api/public/table", params={"table_token": old}).status_code == 200
    r = client.patch(f"/api/tables/{t}", headers=owner, json={"label": "T2", "capacity": 3, "area": "Indoor"})
    assert r.json()["qr_token"] != old and r.json()["live_status"] == "Free"


# #50 – a customer joining on this bill can use a members-only voucher
def test_members_voucher_while_joining(client, db, cashier):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    base = {"table_token": token(db), "voucher_code": "MEMBER10"}
    b = client.get("/api/public/bill", params=base).json()
    assert b["errors"]["voucher_code"] == "MEMBER10 is for members. Enter a member phone first."
    b = client.get("/api/public/bill", params={**base, "member_phone": "0199999999", "join_name": "Ali"}).json()
    assert "voucher_code" not in b["errors"] and b["voucher"]["code"] == "MEMBER10" and b["discount"] != "0.00"
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "100",
                    "voucher_code": "MEMBER10", "member_phone": "0199999999", "join_name": "Ali"})
    assert r.status_code == 200, r.text
    assert sql(db, "select status from member where phone='0199999999'").scalar() == "Active"


# #53 – whole-number messages name the field
def test_seats_must_be_whole(client, owner):
    for v in ("2.5", 2.5, "abc"):
        r = client.post("/api/tables", headers=owner, json={"label": "T30", "capacity": v, "area": "Indoor"})
        assert r.status_code == 400 and r.json()["fields"]["capacity"] == "Seats must be a whole number.", v
    assert client.post("/api/tables", headers=owner, json={"label": "T30", "capacity": "4", "area": "Indoor"}).status_code == 201


def test_rm_per_point_must_be_whole(client, owner):
    r = client.put("/api/settings/membership", headers=owner, json={"rm_per_point": "1.5", "membership_fee": "0.00"})
    assert r.status_code == 400 and r.json()["fields"]["rm_per_point"] == "RM per point must be a whole number."
    assert client.put("/api/settings/membership", headers=owner, json={"rm_per_point": 2, "membership_fee": "0.00"}).status_code == 200


# #21 – also renaming a dish to a removed dish's name
def test_rename_to_removed_dish_name(client, owner, db):
    sql(db, "update menu_item set status='Inactive' where name='Teh Tarik'")
    r = client.post("/api/menu-items", headers=owner, json=dish(db, name="QA Rename Me"))
    assert r.status_code == 201
    r = client.put(f"/api/menu-items/{r.json()['item']['item_id']}", headers=owner, json=dish(db, name="teh tarik"))
    assert r.status_code == 200, r.text


# #58 – Undo on an order that was paid meanwhile says so (not "8 seconds")
def test_unserve_paid_order_says_paid(client, db, cashier, kitchen):
    o = place(client, db, [("Teh Tarik", 1, None)])
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    assert client.post(f"/api/orders/{o['order_id']}/serve", headers=kitchen).status_code == 200
    assert client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"}).status_code == 200
    r = client.post(f"/api/orders/{o['order_id']}/unserve", headers=kitchen)
    assert r.status_code == 409 and r.json()["message"] == f"Order #{o['order_id']} is already paid, so it can't go back to the kitchen."
    assert sql(db, "select status from orders where order_id=:o", o=o["order_id"]).scalar() == "Served"
