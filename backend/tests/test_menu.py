"""Step 3 – menu and photos (FR-MN-01..04)."""
from tests.conftest import sql

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200


def _id(db, name):
    return sql(db, "select item_id from menu_item where name=:n", n=name).scalar()


def _ing(db, name):
    return sql(db, "select ingredient_id from ingredient where name=:n", n=name).scalar()


def _cat(db, name):
    return sql(db, "select category_id from menu_category where name=:n", n=name).scalar()


def _token(db, label="T1"):
    return sql(db, "select qr_token from dining_table where label=:l", l=label).scalar()


def dish(db, **kw):
    body = {"category_id": _cat(db, "Rice"), "name": "Nasi Ayam Penyet", "price": "12.90",
            "description": "Smashed fried chicken", "recipe": [{"ingredient_id": _ing(db, "Rice"), "qty_used": "150"},
                                                               {"ingredient_id": _ing(db, "Chicken"), "qty_used": 150}]}
    body.update(kw)
    return body


def test_list_has_best_seller_flag_and_plates_left(client, cashier, db):
    rows = client.get("/api/menu-items", headers=cashier).json()
    assert len(rows) == 6
    nl = next(r for r in rows if r["name"] == "Nasi Lemak Ayam")
    # Egg 30 / 1 = 30, Chicken 4000 / 120 = 33, Sambal 1500/40 = 37, Rice 8000/150 = 53 -> 30
    assert nl["plates_left"] == 30 and nl["is_best_seller"] is False and nl["price"] == "9.50"
    milo = next(r for r in rows if r["name"] == "Milo Ais")
    assert milo["plates_left"] == 6      # 150 g / 25 g


def test_filters(client, cashier, db):
    assert [r["name"] for r in client.get("/api/menu-items?q=teh", headers=cashier).json()] == ["Teh Tarik"]
    # the seed has no real photo files, so give every dish but Roti Canai a photo first
    sql(db, "update menu_item set photo_url='memory://dish-photos/x-detail.jpg' where name <> 'Roti Canai (2 pcs)'")
    assert [r["name"] for r in client.get("/api/menu-items?no_photo=true", headers=cashier).json()] == ["Roti Canai (2 pcs)"]
    assert len(client.get(f"/api/menu-items?category_id={_cat(db, 'Drinks')}", headers=cashier).json()) == 2


def test_add_dish_with_recipe(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json=dish(db))
    assert r.status_code == 201 and r.json()["message"] == "Dish added successfully"
    item = r.json()["item"]
    assert {(x["name"], x["qty_used"]) for x in item["recipe"]} == {("Rice", "150"), ("Chicken", "150")}


def test_add_dish_validation(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json={"name": "", "price": "0", "category_id": None})
    f = r.json()["fields"]
    assert r.status_code == 400
    assert f["name"] == "Enter a dish name."
    assert f["price"] == "Enter a price above RM0.00."
    assert f["category_id"] == "Choose a category."


def test_price_format(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json=dish(db, price="9.999"))
    assert r.json()["fields"]["price"] == "Use at most 2 decimal places, for example 12.50."
    r = client.post("/api/menu-items", headers=owner, json=dish(db, price=""))
    assert r.json()["fields"]["price"] == "Enter a price above RM0.00."


def test_duplicate_name(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json=dish(db, name="teh tarik"))
    assert r.status_code == 409 and r.json()["fields"]["name"] == "Teh Tarik already exists. Choose another name."


def test_unknown_ingredient_and_bad_qty(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json=dish(db, recipe=[{"ingredient_id": 99999, "qty_used": "5"}]))
    assert r.status_code == 400 and r.json()["fields"]["recipe.0.ingredient_id"] == "Choose an ingredient."
    r = client.post("/api/menu-items", headers=owner, json=dish(db, recipe=[{"ingredient_id": _ing(db, "Rice"), "qty_used": "0"}]))
    assert r.json()["fields"]["recipe.0.qty_used"] == "Enter more than 0."


def test_duplicate_ingredient_in_recipe(client, owner, db):
    rice = _ing(db, "Rice")
    r = client.post("/api/menu-items", headers=owner, json=dish(db, recipe=[{"ingredient_id": rice, "qty_used": 1},
                                                                            {"ingredient_id": rice, "qty_used": 2}]))
    assert r.json()["fields"]["recipe"] == "Each ingredient can appear only once in the recipe."


def test_update_replaces_recipe(client, owner, db):
    i = _id(db, "Teh Tarik")
    r = client.put(f"/api/menu-items/{i}", headers=owner, json=dish(db, name="Teh Tarik", category_id=_cat(db, "Drinks"),
                   price="2.80", recipe=[{"ingredient_id": _ing(db, "Tea leaves"), "qty_used": "6"}]))
    assert r.status_code == 200 and r.json()["message"] == "Dish updated"
    assert sql(db, "select count(*) from recipe where item_id=:i", i=i).scalar() == 1
    assert r.json()["item"]["price"] == "2.80"


def test_cashier_cannot_edit_dish(client, cashier, db):
    i = _id(db, "Teh Tarik")
    assert client.put(f"/api/menu-items/{i}", headers=cashier, json=dish(db)).status_code == 403
    assert client.post("/api/menu-items", headers=cashier, json=dish(db)).status_code == 403
    assert client.delete(f"/api/menu-items/{i}", headers=cashier).status_code == 403


def test_availability_batch(client, cashier, db):
    i = _id(db, "Milo Ais")
    r = client.put("/api/menu-items/availability", headers=cashier, json={"items": [{"item_id": i, "is_available": False}]})
    assert r.status_code == 200
    assert sql(db, "select is_available from menu_item where item_id=:i", i=i).scalar() is False


def test_soft_delete_and_active_order_block(client, owner, db):
    i = _id(db, "Milo Ais")
    t = sql(db, "select table_id from dining_table where label='T1'").scalar()
    o = sql(db, "insert into orders (table_id,status,payment_method) values (:t,'Pending','Cash') returning order_id", t=t).scalar()
    sql(db, "insert into order_item values (:o,:i,1,3.50,null,false)", o=o, i=i)
    r = client.delete(f"/api/menu-items/{i}", headers=owner)
    assert r.status_code == 409 and r.json()["message"] == "This dish is in an active order"
    assert r.json()["hint"] == f"Order #{o} has it. Mark it unavailable instead." and r.json()["order_id"] == o
    j = _id(db, "Roti Canai (2 pcs)")
    assert client.delete(f"/api/menu-items/{j}", headers=owner).status_code == 200
    assert sql(db, "select status from menu_item where item_id=:i", i=j).scalar() == "Inactive"
    assert all(r["item_id"] != j for r in client.get("/api/menu-items", headers=owner).json())


def test_best_seller_top5_30_days(client, cashier, db, frozen_clock):
    from datetime import timedelta
    t = sql(db, "select table_id from dining_table where label='T1'").scalar()
    names = ["Nasi Lemak Ayam", "Nasi Goreng Kampung", "Mee Goreng Mamak", "Roti Canai (2 pcs)", "Teh Tarik", "Milo Ais"]
    qtys = [6, 5, 4, 3, 2, 1]
    for n, q in zip(names, qtys):
        o = sql(db, "insert into orders (table_id,status,payment_method,created_at) values (:t,'Served','Cash',:c) returning order_id",
                t=t, c=frozen_clock() - timedelta(days=2)).scalar()
        sql(db, "insert into order_item values (:o,:i,:q,1,null,false)", o=o, i=_id(db, n), q=q)
    # old sales and reward lines and rejected orders do not count
    o = sql(db, "insert into orders (table_id,status,payment_method,created_at) values (:t,'Served','Cash',:c) returning order_id",
            t=t, c=frozen_clock() - timedelta(days=31)).scalar()
    sql(db, "insert into order_item values (:o,:i,20,1,null,false)", o=o, i=_id(db, "Milo Ais"))
    o = sql(db, "insert into orders (table_id,status,payment_method) values (:t,'Confirmed','Cash') returning order_id", t=t).scalar()
    sql(db, "insert into order_item values (:o,:i,20,0,null,true)", o=o, i=_id(db, "Milo Ais"))
    o = sql(db, "insert into orders (table_id,status,payment_method) values (:t,'Rejected','Cash') returning order_id", t=t).scalar()
    sql(db, "insert into order_item values (:o,:i,20,1,null,false)", o=o, i=_id(db, "Milo Ais"))
    rows = client.get("/api/menu-items", headers=cashier).json()
    best = {r["name"] for r in rows if r["is_best_seller"]}
    assert best == set(names[:5])
    menu = client.get("/api/public/menu", params={"table_token": _token(db)}).json()
    pub_best = {d["name"] for c in menu["categories"] for d in c["dishes"] if d["is_best_seller"]}
    assert pub_best == best


def test_public_menu_shows_sold_out_and_hides_inactive(client, db):
    sql(db, "update menu_item set is_available=false where name='Milo Ais'")
    sql(db, "update menu_item set status='Inactive' where name='Teh Tarik'")
    r = client.get("/api/public/menu", params={"table_token": _token(db)})
    assert r.status_code == 200 and r.json()["table"]["label"] == "T1"
    dishes = {d["name"]: d for c in r.json()["categories"] for d in c["dishes"]}
    assert dishes["Milo Ais"]["is_available"] is False      # sold out stays visible
    assert "Teh Tarik" not in dishes
    assert "price" in dishes["Milo Ais"] and dishes["Milo Ais"]["price"] == "3.50"


def test_public_menu_expired_token(client):
    r = client.get("/api/public/menu", params={"table_token": "f" * 32})
    assert r.status_code == 410 and r.json()["message"] == "This QR code has expired"


def _upload(client, headers, item, data=JPEG, thumb=JPEG):
    files = {"photo": ("p.jpg", data, "image/jpeg")}
    if thumb:
        files["thumbnail"] = ("t.jpg", thumb, "image/jpeg")
    return client.post(f"/api/menu-items/{item}/photo", headers=headers, files=files)


def test_cashier_photo_live_when_no_approval(client, cashier, db):
    i = _id(db, "Roti Canai (2 pcs)")
    r = _upload(client, cashier, i)
    assert r.status_code == 200 and r.json()["message"] == "Photo added" and r.json()["photo_status"] == "Live"
    assert r.json()["thumb_url"].endswith("-thumb.jpg")


def test_only_images(client, cashier, db):
    r = _upload(client, cashier, _id(db, "Roti Canai (2 pcs)"), data=b"%PDF-1.4 hello", thumb=None)
    assert r.status_code == 400 and r.json()["fields"]["photo"] == "Only JPG, PNG or WebP photos"


def test_cashier_photos_off(client, cashier, owner, db):
    client.put("/api/settings/photo-rules", headers=owner, json={"cashier_photos": False, "photo_approval": False})
    assert _upload(client, cashier, _id(db, "Roti Canai (2 pcs)")).status_code == 403


def test_photo_approval_flow(client, cashier, owner, db):
    client.put("/api/settings/photo-rules", headers=owner, json={"cashier_photos": True, "photo_approval": True})
    i = _id(db, "Roti Canai (2 pcs)")
    r = _upload(client, cashier, i)
    assert r.json()["message"] == "Sent for approval" and r.json()["photo_status"] == "Pending"
    menu = client.get("/api/public/menu", params={"table_token": _token(db)}).json()
    roti = next(d for c in menu["categories"] for d in c["dishes"] if d["item_id"] == i)
    assert roti["photo_url"] is None                           # customers do not see pending photos
    assert client.post(f"/api/menu-items/{i}/photo/reject", headers=owner, json={"reason": "Too dark"}).status_code == 200
    item = client.get(f"/api/menu-items/{i}", headers=cashier).json()
    assert item["photo_status"] == "None" and item["photo_note"] == "Too dark"
    _upload(client, cashier, i)
    assert client.post(f"/api/menu-items/{i}/photo/approve", headers=owner).status_code == 200
    assert client.get(f"/api/menu-items/{i}", headers=cashier).json()["photo_status"] == "Live"


def test_owner_upload_never_needs_approval(client, owner, db):
    client.put("/api/settings/photo-rules", headers=owner, json={"cashier_photos": True, "photo_approval": True})
    r = _upload(client, owner, _id(db, "Roti Canai (2 pcs)"))
    assert r.json()["photo_status"] == "Live"


def test_cashier_undo_within_8_seconds_restores_previous(client, cashier, db, frozen_clock):
    i = _id(db, "Teh Tarik")
    sql(db, "update menu_item set photo_url='memory://dish-photos/old-detail.jpg', photo_status='Live' where item_id=:i", i=i)
    r = _upload(client, cashier, i, data=PNG, thumb=PNG).json()
    frozen_clock.advance(seconds=7)
    u = client.delete(f"/api/menu-items/{i}/photo", headers=cashier, params={"undo_token": r["undo_token"]})
    assert u.status_code == 200
    assert sql(db, "select photo_url from menu_item where item_id=:i", i=i).scalar() == "memory://dish-photos/old-detail.jpg"


def test_cashier_undo_after_8_seconds_refused(client, cashier, db, frozen_clock):
    i = _id(db, "Teh Tarik")
    r = _upload(client, cashier, i).json()
    frozen_clock.advance(seconds=9)
    u = client.delete(f"/api/menu-items/{i}/photo", headers=cashier, params={"undo_token": r["undo_token"]})
    assert u.status_code == 409
    assert client.delete(f"/api/menu-items/{i}/photo", headers=cashier).status_code == 403   # cannot just remove


def test_owner_removes_photo(client, owner, db):
    i = _id(db, "Teh Tarik")
    assert client.delete(f"/api/menu-items/{i}/photo", headers=owner).status_code == 200
    assert sql(db, "select photo_status from menu_item where item_id=:i", i=i).scalar() == "None"


def test_categories(client, owner, cashier):
    assert client.post("/api/categories", headers=owner, json={"name": "Desserts"}).status_code == 201
    r = client.post("/api/categories", headers=owner, json={"name": "rice"})
    assert r.status_code == 409 and r.json()["fields"]["name"] == "rice already exists. Choose another name."
    assert client.post("/api/categories", headers=cashier, json={"name": "X"}).status_code == 403
    assert len(client.get("/api/categories", headers=cashier).json()) == 5
