"""Data added for the approved UI board (docs/DECISIONS.md D14–D22)."""
from tests.conftest import sql
from tests.test_menu import JPEG, _id, _upload, dish


def _tid(db, label):
    return sql(db, "select table_id from dining_table where label=:l", l=label).scalar()


def test_pending_photo_keeps_the_live_one(client, cashier, owner, db):
    client.put("/api/settings/photo-rules", headers=owner,
               json={"cashier_photos": True, "photo_approval": True, "cashier_unavailable": True})
    i = _id(db, "Teh Tarik")
    sql(db, "update menu_item set photo_url='memory://dish-photos/old-detail.jpg' where item_id=:i", i=i)
    r = _upload(client, cashier, i).json()
    assert r["message"] == "Sent for approval" and r["approver"] == "Mei Ling"
    item = client.get(f"/api/menu-items/{i}", headers=owner).json()
    assert item["photo_url"] == "memory://dish-photos/old-detail.jpg"        # customers still see the old photo
    assert item["photo_status"] == "Pending" and item["pending_by"] == "Aina" and item["pending_thumb_url"]
    client.post(f"/api/menu-items/{i}/photo/approve", headers=owner)
    item = client.get(f"/api/menu-items/{i}", headers=owner).json()
    assert item["photo_url"] == r["photo_url"] and item["pending_photo_url"] is None


def test_reject_keeps_the_live_photo(client, cashier, owner, db):
    client.put("/api/settings/photo-rules", headers=owner, json={"cashier_photos": True, "photo_approval": True})
    i = _id(db, "Teh Tarik")
    sql(db, "update menu_item set photo_url='memory://dish-photos/old-detail.jpg' where item_id=:i", i=i)
    _upload(client, cashier, i)
    client.post(f"/api/menu-items/{i}/photo/reject", headers=owner, json={"reason": "Too dark"})
    item = client.get(f"/api/menu-items/{i}", headers=owner).json()
    assert item["photo_url"] == "memory://dish-photos/old-detail.jpg" and item["photo_note"] == "Too dark"


def test_spicy_recipe_count_and_available_on_save(client, owner, db):
    r = client.post("/api/menu-items", headers=owner, json=dish(db, is_spicy=True, is_available=False))
    item = r.json()["item"]
    assert item["is_spicy"] is True and item["is_available"] is False and item["recipe_count"] == 2
    rows = {x["name"]: x for x in client.get("/api/menu-items", headers=owner).json()}
    assert rows["Nasi Lemak Ayam"]["recipe_count"] == 4 and rows["Nasi Lemak Ayam"]["is_spicy"] is True


def test_cashier_unavailable_permission(client, cashier, owner, db):
    client.put("/api/settings/photo-rules", headers=owner,
               json={"cashier_photos": True, "photo_approval": False, "cashier_unavailable": False})
    assert client.get("/api/permissions", headers=cashier).json()["cashier_unavailable"] is False
    r = client.put("/api/menu-items/availability", headers=cashier,
                   json={"items": [{"item_id": _id(db, "Milo Ais"), "is_available": False}]})
    assert r.status_code == 403


def test_reset_password_only(client, owner, db):
    aina = sql(db, "select staff_id from staff where login_id='aina'").scalar()
    r = client.patch(f"/api/staff/{aina}", headers=owner, json={"password": "NewPass123"})
    assert r.status_code == 200 and r.json()["name"] == "Aina" and r.json()["role"] == "Cashier"
    assert client.post("/api/auth/login", json={"login_id": "aina", "password": "NewPass123"}).status_code == 200


def test_queue_rule_ask_still_here(client, owner):
    r = client.put("/api/settings/queue-rules", headers=owner,
                   json={"party_limit": None, "hold_minutes": 5, "closed_flag_minutes": 20, "ask_still_here": False})
    assert r.json()["ask_still_here"] is False and r.json()["largest_table_label"] == "T13"


def test_tables_list_has_live_status_and_qr_time(client, owner, db):
    t3 = _tid(db, "T3")
    sql(db, "insert into orders (table_id, status, payment_method) values (:t, 'Pending', 'Cash')", t=t3)
    rows = {t["label"]: t for t in client.get("/api/tables", headers=owner).json()}
    assert rows["T3"]["live_status"] == "Waiting for food" and rows["T1"]["live_status"] == "Free"
    assert rows["T1"]["qr_replaced_at"]


def test_edit_table_replaces_qr_time(client, owner, db, frozen_clock):
    t2 = _tid(db, "T2")
    frozen_clock.advance(minutes=5)
    r = client.patch(f"/api/tables/{t2}", headers=owner, json={"label": "T2", "capacity": 3, "area": "Indoor"})
    assert r.json()["qr_replaced_at"] == "2026-11-19T12:05:00+08:00"


def test_table_bill_with_reward_line(client, cashier, db):
    t7 = _tid(db, "T7")
    o = sql(db, "insert into orders (table_id, status, payment_method, confirmed_at) values (:t,'Confirmed','Cash', now()) "
                "returning order_id", t=t7).scalar()
    sql(db, "insert into order_item values (:o,:i,1,8.50,null,false)", o=o, i=_id(db, "Nasi Goreng Kampung"))
    r = sql(db, "insert into orders (table_id, status, payment_method) values (:t,'Confirmed','Cash') returning order_id",
            t=t7).scalar()
    sql(db, "insert into order_item values (:o,:i,1,0,null,true)", o=r, i=_id(db, "Teh Tarik"))
    b = client.get(f"/api/tables/{t7}/bill", headers=cashier).json()
    assert (b["subtotal"], b["service_charge"], b["sst"], b["bill_total"], b["rounding"], b["total"]) == ("8.50", "0.85", "0.56", "9.91", "-0.01", "9.90")
    assert b["status"] == "Waiting for food" and b["orders"][0]["confirmed_at"]
    assert b["orders"][1]["lines"][0]["is_reward"] is True and b["orders"][1]["lines"][0]["line_total"] == "0.00"


def test_waiter_call_once_until_done(client, cashier, db):
    token = sql(db, "select qr_token from dining_table where label='T7'").scalar()
    r = client.post("/api/public/service-requests", json={"table_token": token})
    assert r.status_code == 200 and r.json()["message"] == "Waiter is coming"
    assert client.post("/api/public/service-requests", json={"table_token": token}).status_code == 409
    assert client.get("/api/public/service-requests", params={"table_token": token}).json() == {"open": True, "minutes_ago": 0}
    grid = client.get("/api/tables/status", headers=cashier).json()
    call = grid["open_calls"][0]
    assert call["label"] == "T7" and call["area"] == "Indoor"
    assert client.post(f"/api/service-requests/{call['request_id']}/done", headers=cashier).status_code == 200
    assert client.get("/api/public/service-requests", params={"table_token": token}).json() == {"open": False}


def test_waiter_call_expired_qr(client):
    assert client.post("/api/public/service-requests", json={"table_token": "0" * 32}).status_code == 410


def test_public_menu_has_spicy(client, db):
    token = sql(db, "select qr_token from dining_table where label='T1'").scalar()
    menu = client.get("/api/public/menu", params={"table_token": token}).json()
    spicy = {d["name"] for c in menu["categories"] for d in c["dishes"] if d["is_spicy"]}
    assert spicy == {"Nasi Lemak Ayam", "Mee Goreng Mamak"}
    assert JPEG  # keep import used
