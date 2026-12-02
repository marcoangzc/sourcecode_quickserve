"""Step 5 – inventory and waste (FR-IN-01..05)."""
from tests.conftest import sql
from tests.test_orders import item, place, stock


def ing(db, name):
    return sql(db, "select ingredient_id from ingredient where name=:n", n=name).scalar()


def test_overview_low_first_and_meter(client, owner, db):
    r = client.get("/api/ingredients/overview", headers=owner).json()
    assert r["ingredients"][0]["name"] == "Milo powder" and r["ingredients"][0]["is_low"] is True
    assert r["low_count"] == 1 and r["count"] == 10
    egg = next(x for x in r["ingredients"] if x["name"] == "Egg")
    assert egg["pct"] == 100 and len(egg["used_in"]) == 3          # 30 / (2 × 12) > 1 → full
    milo = r["ingredients"][0]
    assert milo["pct"] == 25                                        # 150 / 600


def test_add_ingredient_rules(client, owner):
    r = client.post("/api/ingredients", headers=owner, json={"name": "Lemongrass", "unit": "g", "min_level": "500"})
    assert r.status_code == 201 and r.json()["ingredient"]["current_stock"] == "0"
    r = client.post("/api/ingredients", headers=owner, json={"name": "egg", "unit": "piece", "min_level": 0})
    assert r.status_code == 409 and r.json()["fields"]["name"] == "Egg already exists."
    r = client.post("/api/ingredients", headers=owner, json={"name": "Salt", "unit": "kg", "min_level": "-200"})
    assert r.status_code == 400 and r.json()["fields"]["min_level"] == "Enter 0 or more." and "unit" in r.json()["fields"]


def test_stock_in_and_take(client, owner, db):
    e = ing(db, "Egg")
    r = client.post(f"/api/ingredients/{e}/stock-in", headers=owner, json={"quantity": "90", "note": "Pasar Borong, 3 trays"})
    assert r.json() == {"message": "Stock-in recorded", "current_stock": "120"}
    r = client.post(f"/api/ingredients/{e}/stock-take", headers=owner, json={"counted": "118", "reason": "Spoiled"})
    assert r.json()["message"] == "Stock adjusted" and r.json()["difference"] == "-2"
    assert client.post(f"/api/ingredients/{e}/stock-in", headers=owner, json={"quantity": "0"}).status_code == 400
    ov = client.get("/api/ingredients/overview", headers=owner).json()
    assert ov["last_stock_in"]["note"] == "Pasar Borong, 3 trays"


def test_waste_deducts_and_checks_stock(client, kitchen, db):
    e = ing(db, "Egg")
    r = client.post("/api/waste", headers=kitchen, json={"ingredient_id": e, "quantity": 2, "reason": "Dropped"})
    assert r.status_code == 200 and r.json()["message"] == "Waste recorded" and stock(db, "Egg") == 28
    r = client.post("/api/waste", headers=kitchen, json={"ingredient_id": e, "quantity": 99, "reason": "Dropped"})
    assert r.status_code == 400 and r.json()["fields"]["quantity"] == "Only 28 pcs left."
    assert client.post("/api/waste", headers=kitchen, json={"ingredient_id": e, "quantity": 1, "reason": "Lost"}).status_code == 400


def test_kitchen_waste_form_only(client, kitchen):
    r = client.get("/api/waste/ingredients", headers=kitchen).json()
    assert set(r["ingredients"][0]) == {"ingredient_id", "name", "unit", "current_stock"}
    assert client.get("/api/ingredients", headers=kitchen).status_code == 403


def test_history_lines(client, owner, cashier, db):
    o = place(client, db, [("Nasi Lemak Ayam", 2, None)])
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    e = ing(db, "Egg")
    client.post("/api/waste", headers=owner, json={"ingredient_id": e, "quantity": 1, "reason": "Extra in a dish", "order_id": o["order_id"]})
    client.post(f"/api/ingredients/{e}/stock-take", headers=owner, json={"counted": "25", "reason": "Counting error"})
    h = client.get(f"/api/ingredients/{e}/history", headers=owner).json()
    kinds = [x["kind"] for x in h["lines"]]
    assert "Usage" in kinds and "Waste" in kinds and "Adjust" in kinds
    usage = next(x for x in h["lines"] if x["kind"] == "Usage")
    assert usage["what"] == f"Order #{o['order_id']}, 2 × Nasi Lemak Ayam, by recipe" and usage["change"] == "-2"
    assert h["used"] == {"quantity": "2", "orders": 1} and h["waste"]["quantity"] == "1" and h["unexplained"] == "2"
    assert h["lines"][-1]["after"] == "25"


def test_remove_blocked_by_recipe(client, owner, db):
    r = client.delete(f"/api/ingredients/{ing(db, 'Rice')}", headers=owner)
    assert r.status_code == 409 and r.json()["message"] == "Used in recipe: Nasi Goreng Kampung, Nasi Lemak Ayam"
    assert r.json()["hint"] == "Remove it from 2 recipes first."
    new = client.post("/api/ingredients", headers=owner, json={"name": "Lemongrass", "unit": "g", "min_level": 0}).json()
    assert client.delete(f"/api/ingredients/{new['ingredient']['ingredient_id']}", headers=owner).status_code == 200


def test_cashier_cannot_use_inventory(client, cashier, db):
    assert client.get("/api/ingredients/overview", headers=cashier).status_code == 403
    assert client.post("/api/waste", headers=cashier, json={"ingredient_id": ing(db, "Egg"), "quantity": 1, "reason": "Dropped"}).status_code != 403   # cashier can use the Kitchen view
    assert item(db, "Teh Tarik")
