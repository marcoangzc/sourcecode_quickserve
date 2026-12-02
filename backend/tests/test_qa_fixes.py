"""Regression tests for QA issues (marcoangzc/quickserve #2, #4, #8, #14, #16, ...)."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

from app.services.split_service import shares
from tests.conftest import sql
from tests.test_inventory import ing
from tests.test_orders import place, token
from tests.test_payments import tid


# #4 – nobody gets a negative share, a diner with no food owes RM0.00, shares add up
def test_split_never_negative_and_no_food_owes_nothing():
    txn = NS(subtotal=D("2.00"), discount=D("0"), service_charge=D("0.20"), sst=D("0.13"), total=D("2.33"))
    people = [NS(participant_id=i) for i in (1, 2, 3)]
    portions = [{"order_id": 1, "item_id": 1, "portion_no": 1, "name": "Teh", "price": D("2.00")}]
    s = shares(txn, people, portions, {(1, 1, 1): [1, 2]})
    assert s[3]["share"] == D("0.00")
    assert all(s[i]["share"] >= 0 for i in (1, 2, 3))
    assert sum(s[i]["share"] for i in (1, 2, 3)) == D("2.33")


def test_split_rounding_down_goes_to_eaters_only():
    # three equal eaters of 10.00 at total 10.01 → shares 3.34/3.34/3.33, idle diner 0
    txn = NS(subtotal=D("10.00"), discount=D("0"), service_charge=D("0"), sst=D("0.01"), total=D("10.01"))
    people = [NS(participant_id=i) for i in (1, 2, 3, 4)]
    portions = [{"order_id": 1, "item_id": 1, "portion_no": 1, "name": "Mee", "price": D("10.00")}]
    s = shares(txn, people, portions, {(1, 1, 1): [1, 2, 3]})
    assert s[4]["share"] == D("0.00")
    assert sum(s[i]["share"] for i in (1, 2, 3, 4)) == D("10.01")
    assert sorted(s[i]["share"] for i in (1, 2, 3)) == [D("3.33"), D("3.34"), D("3.34")]


# #2 – an order sent before the QR was replaced is still in the list and the pending check
def test_pending_order_before_qr_rotation_still_blocks_payment(client, db, owner, cashier):
    o = place(client, db, [("Teh Tarik", 1, None)], label="T6")
    t = tid(db, "T6")
    r = client.patch(f"/api/tables/{t}", headers=owner, json={"label": "T6", "capacity": 4, "area": "Indoor"})
    assert r.status_code == 200
    new = token(db, "T6")
    lst = client.get("/api/public/table-orders", params={"table_token": new}).json()
    assert [x["order_id"] for x in lst["orders"]] == [o["order_id"]] and lst["pending_orders"] == [o["order_id"]]
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": t, "cash_tendered": "50"})
    assert r.status_code == 409


# #8 – letters plus digits search names only
def test_member_search_text_with_digits_is_not_a_phone_search(client, cashier):
    assert client.get("/api/members", headers=cashier, params={"q": "zzqq2345"}).json() == []
    assert len(client.get("/api/members", headers=cashier, params={"q": "012-345"}).json()) == 1


# #14 – a second remove of the same table is refused
def test_remove_table_twice(client, db, owner):
    r = client.post("/api/tables", headers=owner, json={"label": "Q99", "capacity": 2, "area": "Indoor"})
    t = r.json()["table_id"]
    assert client.delete(f"/api/tables/{t}", headers=owner).status_code == 200
    assert client.delete(f"/api/tables/{t}", headers=owner).status_code == 404


# #16 – "expected" is the stock before the count
def test_stock_take_history_expected(client, db, owner):
    e = ing(db, "Egg")
    before = sql(db, "select current_stock from ingredient where ingredient_id=:i", i=e).scalar()
    client.post(f"/api/ingredients/{e}/stock-take", headers=owner, json={"counted": str(before - 2), "reason": "Spoiled"})
    h = client.get(f"/api/ingredients/{e}/history", headers=owner).json()
    line = next(x["what"] for x in h["lines"] if x["kind"] == "Adjust")
    assert f"counted {int(before - 2)}, expected {int(before)}." in line, line


# #20 – blank passwords
def test_spaces_are_not_a_password(client, owner):
    r = client.post("/api/staff", headers=owner, json={"name": "QA", "login_id": "qa.blank", "password": "        ", "role": "Cashier"})
    assert r.status_code == 400 and "password" in r.json()["fields"]


# #21 – a recipe line with no ingredient is refused; a removed dish frees its name
def test_recipe_line_without_ingredient(client, owner, db):
    from tests.test_menu import dish
    body = dish(db)
    body["recipe"] = body["recipe"] + [{"ingredient_id": None, "qty_used": "1"}]
    r = client.post("/api/menu-items", headers=owner, json=body)
    assert r.status_code == 400
    assert any(k.endswith(".ingredient_id") for k in r.json()["fields"]), r.json()


def test_removed_dish_name(client, owner, db):
    from tests.test_menu import dish
    sql(db, "update menu_item set status='Inactive' where name='Teh Tarik'")
    body = dish(db)
    body["name"] = "Teh Tarik"
    r = client.post("/api/menu-items", headers=owner, json=body)
    assert r.status_code == 201, r.text                                     # the name is free again
    r = client.post("/api/menu-items", headers=owner, json=body)            # but not twice among active dishes
    assert r.status_code == 409 and r.json()["fields"]["name"] == "Teh Tarik already exists. Choose another name."


# #22 – payer adds a diner with an empty name: 400, not 500
def test_split_add_diner_empty_name(client, db, cashier):
    from tests.test_split import paid
    rt = paid(client, db, cashier)
    tok = client.post("/api/public/splits", json={"receipt_token": rt}).json()["split_token"]
    client.post(f"/api/public/splits/{tok}/participants", json={"name": "Nurul", "payer_token": rt})
    r = client.post(f"/api/public/splits/{tok}/payer/add-diner", json={"payer_token": rt, "name": "  "})
    assert r.status_code == 400 and r.json()["fields"]["name"] == "Enter your name."
    r = client.post(f"/api/public/splits/{tok}/payer/add-diner", json={"payer_token": rt, "name": "x" * 41})
    assert r.status_code == 400


# #10 – staff edit back to what the customer sent is not shown as a change
def test_edit_back_to_original_is_not_changed(client, db, cashier):
    from tests.test_orders import item
    o = place(client, db, [("Teh Tarik", 2, None)])
    url = f"/api/orders/{o['order_id']}/items"
    client.put(url, headers=cashier, json={"items": [{"item_id": item(db, "Teh Tarik"), "quantity": 1}]})
    assert client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()["changed"] is True
    client.put(url, headers=cashier, json={"items": [{"item_id": item(db, "Teh Tarik"), "quantity": 2}]})
    assert client.get(f"/api/public/orders/{o['order_id']}", params={"table_token": token(db)}).json()["changed"] is False


# #23 – daily rows for a range longer than 62 days
def test_long_range_has_daily_rows(client, db, cashier, owner):
    from tests.test_reports import pay
    pay(client, db, cashier, [("Teh Tarik", 1, None)], "T5")
    r = client.get("/api/reports/daily-sales", headers=owner, params={"from": "2026-08-01", "to": "2026-11-19"}).json()
    assert len(r["days"]) == 111 and r["days"][-1]["revenue"] != "0.00"


# #37 – Popular is the top 3 best sellers, best first, all of them flagged
def test_public_menu_popular_top3(client, db, cashier):
    from tests.test_reports import pay
    pay(client, db, cashier, [("Teh Tarik", 5, None)], "T5")
    m = client.get("/api/public/menu", params={"table_token": token(db, "T5")}).json()
    best = {d["item_id"] for c in m["categories"] for d in c["dishes"] if d["is_best_seller"]}
    assert 1 <= len(m["popular"]) <= 3 and set(m["popular"]) <= best
    teh = next(d["item_id"] for c in m["categories"] for d in c["dishes"] if d["name"] == "Teh Tarik")
    assert m["popular"][0] == teh
