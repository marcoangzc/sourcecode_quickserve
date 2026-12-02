"""Step 4 – QR ordering, staff confirmation, kitchen (FR-OR-01..04) and stock deduction (FR-IN-05)."""
from decimal import Decimal

from tests.conftest import sql


def token(db, label="T3"):
    return sql(db, "select qr_token from dining_table where label=:l", l=label).scalar()


def item(db, name):
    return sql(db, "select item_id from menu_item where name=:n", n=name).scalar()


def stock(db, name):
    return sql(db, "select current_stock from ingredient where name=:n", n=name).scalar()


def place(client, db, lines, method="Online", label="T3"):
    r = client.post("/api/public/orders", json={"table_token": token(db, label), "payment_method": method,
                                                "items": [{"item_id": item(db, n), "quantity": q, "note": note} for n, q, note in lines]})
    assert r.status_code == 201, r.text
    return r.json()["order"]


def test_order_starts_pending_and_copies_price(client, db):
    o = place(client, db, [("Nasi Lemak Ayam", 2, "less spicy"), ("Teh Tarik", 3, None)])
    assert o["status"] == "Pending" and o["subtotal"] == "26.50"
    sql(db, "update menu_item set price = 99 where name='Teh Tarik'")
    s = client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()
    assert s["subtotal"] == "26.50" and s["lines"][0]["note"] == "less spicy"


def test_order_total_includes_sc_and_sst(client, db):
    # 35.40 → 41.28 (report case 1): 2 × 9.50 + 1 × 8.90 + 3 × 2.50 = 35.40
    o = place(client, db, [("Nasi Lemak Ayam", 2, None), ("Mee Goreng Mamak", 1, None), ("Teh Tarik", 3, None)])
    assert o["subtotal"] == "35.40" and o["total"] == "41.28"


def test_sold_out_and_expired_token(client, db):
    sql(db, "update menu_item set is_available=false where name='Milo Ais'")
    r = client.post("/api/public/orders", json={"table_token": token(db), "payment_method": "Cash",
                                                "items": [{"item_id": item(db, "Milo Ais"), "quantity": 1}]})
    assert r.status_code == 409 and "sold out" in r.json()["message"]
    r = client.post("/api/public/orders", json={"table_token": "0" * 32, "payment_method": "Cash",
                                                "items": [{"item_id": item(db, "Teh Tarik"), "quantity": 1}]})
    assert r.status_code == 410


def test_quantity_range(client, db):
    r = client.post("/api/public/orders", json={"table_token": token(db), "payment_method": "Cash",
                                                "items": [{"item_id": item(db, "Teh Tarik"), "quantity": 21}]})
    assert r.status_code == 400


def test_kitchen_sees_only_confirmed(client, db, cashier, kitchen):
    o = place(client, db, [("Teh Tarik", 1, None)])
    assert client.get("/api/kitchen/orders", headers=kitchen).json()["orders"] == []
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    k = client.get("/api/kitchen/orders", headers=kitchen).json()["orders"]
    assert [x["order_id"] for x in k] == [o["order_id"]]


def test_confirm_deducts_stock_by_recipe(client, db, cashier):
    o = place(client, db, [("Nasi Lemak Ayam", 2, None)])
    egg, rice = stock(db, "Egg"), stock(db, "Rice")
    r = client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    assert r.status_code == 200 and r.json()["message"] == "Order confirmed"
    assert stock(db, "Egg") == egg - 2 and stock(db, "Rice") == rice - 300
    assert r.json()["order"]["confirmed_by"] == "Aina"
    n = sql(db, "select count(*) from stock_movement where type='Usage' and reason=:r", r=f"Order #{o['order_id']}").scalar()
    assert n == 4                                     # rice, chicken, egg, sambal


def test_confirm_insufficient_changes_nothing(client, db, cashier):
    sql(db, "update ingredient set current_stock = 1 where name='Egg'")
    o = place(client, db, [("Nasi Lemak Ayam", 2, None)])
    rice = stock(db, "Rice")
    r = client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    assert r.status_code == 409 and r.json()["message"] == "Insufficient stock: Egg"
    assert r.json()["hint"] == "Only 1 pcs of egg left. Edit or reject."
    assert stock(db, "Rice") == rice and stock(db, "Egg") == 1
    assert sql(db, "select status from orders where order_id=:o", o=o["order_id"]).scalar() == "Pending"


def test_confirm_reports_low_stock(client, db, cashier):
    o = place(client, db, [("Milo Ais", 1, None)])
    r = client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier).json()
    assert [x["name"] for x in r["low_stock"]] == ["Milo powder"]


def test_edit_keeps_pending_and_shows_change(client, db, cashier):
    o = place(client, db, [("Nasi Lemak Ayam", 2, "less spicy"), ("Teh Tarik", 3, None)])
    r = client.put(f"/api/orders/{o['order_id']}/items", headers=cashier,
                   json={"items": [{"item_id": item(db, "Nasi Lemak Ayam"), "quantity": 1}]})
    assert r.status_code == 200 and r.json()["message"] == "Order updated"
    s = client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()
    assert s["status"] == "Pending" and s["changed"] is True
    assert s["lines"][0]["was_quantity"] == 2 and s["lines"][0]["note"] == "less spicy"
    assert [x["name"] for x in s["removed"]] == ["Teh Tarik"] and s["subtotal"] == "9.50"


def test_reject_needs_reason_and_customer_sees_it(client, db, cashier):
    o = place(client, db, [("Teh Tarik", 1, None)])
    assert client.post(f"/api/orders/{o['order_id']}/reject", headers=cashier, json={"reason": ""}).status_code == 400
    client.post(f"/api/orders/{o['order_id']}/reject", headers=cashier, json={"reason": "Duplicate order"})
    s = client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()
    assert s["status"] == "Rejected" and s["reason"] == "Duplicate order"


def test_serve_and_undo_within_8_seconds(client, db, cashier, kitchen, frozen_clock):
    o = place(client, db, [("Teh Tarik", 1, None)])
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    assert client.post(f"/api/orders/{o['order_id']}/serve", headers=kitchen).json()["message"] == "T3 marked served"
    frozen_clock.advance(seconds=7)
    assert client.post(f"/api/orders/{o['order_id']}/unserve", headers=kitchen).status_code == 200
    client.post(f"/api/orders/{o['order_id']}/serve", headers=kitchen)
    frozen_clock.advance(seconds=9)
    assert client.post(f"/api/orders/{o['order_id']}/unserve", headers=kitchen).status_code == 409


def test_cancel_restores_exact_stock(client, db, cashier):
    o = place(client, db, [("Nasi Lemak Ayam", 2, None)])
    egg = stock(db, "Egg")
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    sql(db, "update recipe set qty_used = 5 where ingredient_id = (select ingredient_id from ingredient where name='Egg')")
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=cashier, json={"reason": "Customer changed mind"})
    assert r.status_code == 200 and stock(db, "Egg") == egg          # what was taken, not the new recipe
    assert {x["name"] for x in r.json()["restored"]} == {"Rice", "Chicken", "Egg", "Sambal"}


def test_cannot_cancel_served(client, db, cashier):
    o = place(client, db, [("Teh Tarik", 1, None)])
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    client.post(f"/api/orders/{o['order_id']}/serve", headers=cashier)
    r = client.post(f"/api/orders/{o['order_id']}/cancel", headers=cashier, json={"reason": "Wrong order"})
    assert r.status_code == 409 and r.json()["message"] == "Order already served"


def test_permissions(client, db, kitchen, cashier):
    o = place(client, db, [("Teh Tarik", 1, None)])
    assert client.post(f"/api/orders/{o['order_id']}/confirm", headers=kitchen).status_code == 403
    assert client.get("/api/orders", headers=kitchen).status_code == 403
    assert client.get("/api/kitchen/orders", headers=cashier).status_code == 200   # Kitchen view is front of house


def test_orders_lists_and_counts(client, db, cashier):
    a = place(client, db, [("Teh Tarik", 1, None)])
    place(client, db, [("Milo Ais", 1, None)], label="T9")
    client.post(f"/api/orders/{a['order_id']}/confirm", headers=cashier)
    r = client.get("/api/orders", params={"status": "Pending"}, headers=cashier).json()
    assert r["pending_count"] == 1 and r["confirmed_count"] == 1 and r["orders"][0]["table_label"] == "T9"


def test_stock_numbers_are_decimal(db):
    assert isinstance(stock(db, "Egg"), Decimal)
