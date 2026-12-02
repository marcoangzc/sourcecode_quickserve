"""Step 1 – sign in, roles and staff accounts (FR-SH-01..04, NFR-08, NFR-09)."""
from tests.conftest import sql


def test_login_ok_returns_token_and_role(client):
    r = client.post("/api/auth/login", json={"login_id": "meiling", "password": "Demo@1234"})
    assert r.status_code == 200
    body = r.json()
    assert body["staff"] == {"staff_id": body["staff"]["staff_id"], "name": "Mei Ling", "role": "Owner"}
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["role"] == "Owner"


def test_login_updates_last_sign_in(client, db):
    client.post("/api/auth/login", json={"login_id": "aina", "password": "Demo@1234"})
    assert sql(db, "select last_sign_in from staff where login_id='aina'").scalar() is not None


def test_wrong_password_and_unknown_id_give_same_message(client):
    a = client.post("/api/auth/login", json={"login_id": "meiling", "password": "wrong"})
    b = client.post("/api/auth/login", json={"login_id": "nobody", "password": "Demo@1234"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert a.json()["message"] == "Staff ID or password is incorrect"
    assert a.json()["error"] == "BAD_CREDENTIALS"


def test_inactive_account_refused(client):
    r = client.post("/api/auth/login", json={"login_id": "farah", "password": "Demo@1234"})
    assert r.status_code == 403
    assert r.json()["message"] == "This account is inactive. Ask the owner to reactivate it."


def test_inactive_wrong_password_does_not_reveal_account(client):
    r = client.post("/api/auth/login", json={"login_id": "farah", "password": "nope"})
    assert r.status_code == 401


def test_empty_fields_named(client):
    r = client.post("/api/auth/login", json={"login_id": "", "password": ""})
    assert r.status_code == 400
    assert set(r.json()["fields"]) == {"login_id", "password"}


def test_no_token_is_401(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["error"] == "NOT_SIGNED_IN"


def test_bad_token_is_401(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401


def test_token_of_deactivated_staff_stops_working(client, owner, cashier, db):
    aina = sql(db, "select staff_id from staff where login_id='aina'").scalar()
    client.post(f"/api/staff/{aina}/deactivate", headers=owner)
    assert client.get("/api/auth/me", headers=cashier).status_code == 403


def test_kitchen_blocked_from_staff_pages(client, kitchen):
    for path in ("/api/home/summary", "/api/staff", "/api/settings", "/api/alerts/low-stock"):
        r = client.get(path, headers=kitchen)
        assert r.status_code == 403, path
        assert r.json()["message"] == "Not available for this account"


def test_cashier_blocked_from_owner_pages(client, cashier):
    assert client.get("/api/staff", headers=cashier).status_code == 403
    assert client.get("/api/settings", headers=cashier).status_code == 403
    assert client.put("/api/settings/rates", headers=cashier,
                      json={"service_charge_rate": "5", "sst_rate": "6"}).status_code == 403


def test_home_summary_owner_vs_cashier(client, owner, cashier):
    o = client.get("/api/home/summary", headers=owner).json()
    c = client.get("/api/home/summary", headers=cashier).json()
    assert "takings_today" in o and o["low_stock"] == 1
    assert o["low_stock_items"][0]["name"] == "Milo powder"
    assert o["low_stock_items"][0]["current_stock"] == "150"
    # Cashier home shows the low-stock alert and the dishes it affects, but no sales
    assert "sales" not in c and "takings_today" not in c
    assert [d["name"] for d in c["affected_dishes"]] == ["Milo Ais"]
    assert c["affected_dishes"][0]["plates_left"] == 6
    assert c["tables_total"] == 15 and c["open_tables"] == 0
    assert [m["method"] for m in o["sales"]["by_method"]] == ["Card", "E-wallet", "Online banking", "Cash"]


def test_home_summary_attention_and_sub_lines(client, cashier, db, frozen_clock):
    from datetime import timedelta
    t7 = sql(db, "select table_id from dining_table where label='T7'").scalar()
    sql(db, "insert into service_request (table_id, status, created_at) values (:t, 'Open', :c)",
        t=t7, c=frozen_clock() - timedelta(minutes=1))
    sql(db, "insert into queue_ticket (ticket_no, name, party_size, status, called_at, created_at) "
            "values ('A019','Hafiz',2,'Called',:c,:w)", c=frozen_clock() - timedelta(minutes=2),
        w=frozen_clock() - timedelta(minutes=18))
    sql(db, "insert into orders (table_id, status, payment_method) values (:t, 'Pending', 'Cash')", t=t7)
    s = client.get("/api/home/summary", headers=cashier).json()
    assert s["waiter_calls"] == [{"request_id": s["waiter_calls"][0]["request_id"], "table_id": t7, "label": "T7",
                                  "area": "Indoor", "minutes_ago": 1}]
    assert s["called_tickets"][0]["ticket_no"] == "A019" and s["called_tickets"][0]["minutes_ago"] == 2
    assert s["longest_wait_min"] == 18 and s["queue_waiting"] == 1
    assert s["pending_orders"] == 1 and s["open_tables"] == 1


def test_create_staff_and_sign_in(client, owner):
    r = client.post("/api/staff", headers=owner,
                    json={"name": "Ravi", "login_id": "ravi", "password": "Secret123", "role": "Cashier"})
    assert r.status_code == 201
    assert client.post("/api/auth/login", json={"login_id": "ravi", "password": "Secret123"}).status_code == 200


def test_password_stored_as_bcrypt(client, owner, db):
    client.post("/api/staff", headers=owner,
                json={"name": "Ravi", "login_id": "ravi", "password": "Secret123", "role": "Cashier"})
    h = sql(db, "select password_hash from staff where login_id='ravi'").scalar()
    assert h.startswith("$2") and "Secret123" not in h


def test_staff_id_unique_including_inactive(client, owner):
    r = client.post("/api/staff", headers=owner,
                    json={"name": "Farah 2", "login_id": "farah", "password": "Secret123", "role": "Cashier"})
    assert r.status_code == 409
    assert r.json()["fields"]["login_id"] == "farah is taken. Try farah2."


def test_staff_validation_messages(client, owner):
    r = client.post("/api/staff", headers=owner,
                    json={"name": " ", "login_id": "a b", "password": "short", "role": "Waiter"})
    f = r.json()["fields"]
    assert r.status_code == 400
    assert f["name"] == "Name is required."
    assert "Staff ID" in f["login_id"]
    assert f["password"] == "Use at least 8 characters."
    assert "role" in f


def test_edit_staff_empty_password_keeps_current(client, owner, db):
    aina = sql(db, "select staff_id from staff where login_id='aina'").scalar()
    r = client.patch(f"/api/staff/{aina}", headers=owner, json={"name": "Aina Z", "role": "Cashier", "password": ""})
    assert r.status_code == 200 and r.json()["name"] == "Aina Z"
    assert client.post("/api/auth/login", json={"login_id": "aina", "password": "Demo@1234"}).status_code == 200


def test_reactivate(client, owner, db):
    farah = sql(db, "select staff_id from staff where login_id='farah'").scalar()
    assert client.post(f"/api/staff/{farah}/reactivate", headers=owner).json()["status"] == "Active"
    assert client.post("/api/auth/login", json={"login_id": "farah", "password": "Demo@1234"}).status_code == 200


def test_owner_cannot_deactivate_self(client, owner, db):
    me = sql(db, "select staff_id from staff where login_id='meiling'").scalar()
    assert client.post(f"/api/staff/{me}/deactivate", headers=owner).status_code == 409


def test_settings_rates_range(client, owner):
    r = client.put("/api/settings/rates", headers=owner, json={"service_charge_rate": "25", "sst_rate": "6"})
    assert r.status_code == 400
    assert r.json()["fields"] == {"service_charge_rate": "Enter a rate from 0 to 20%."}
    ok = client.put("/api/settings/rates", headers=owner, json={"service_charge_rate": "8", "sst_rate": "6"})
    assert ok.json()["service_charge_rate"] == "8.00"


def test_settings_queue_and_photo_rules(client, owner):
    r = client.put("/api/settings/queue-rules", headers=owner,
                   json={"party_limit": None, "hold_minutes": 5, "closed_flag_minutes": 20})
    assert r.status_code == 200 and r.json()["largest_table"] == 8
    r = client.put("/api/settings/photo-rules", headers=owner, json={"cashier_photos": False, "photo_approval": True})
    assert r.json()["cashier_photos"] is False


def test_token_expires_after_8_hours(client, owner, frozen_clock):
    frozen_clock.advance(hours=7, minutes=59)
    assert client.get("/api/auth/me", headers=owner).status_code == 200
    frozen_clock.advance(minutes=2)
    assert client.get("/api/auth/me", headers=owner).status_code == 401
