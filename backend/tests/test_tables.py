"""Step 2 – tables and QR (FR-TB-01..04, TB-02, NFR-10)."""
from tests.conftest import sql


def _t(db, label):
    return sql(db, "select table_id, qr_token from dining_table where label=:l", l=label).one()


def test_list_and_qr_link(client, owner):
    r = client.get("/api/tables", headers=owner).json()
    assert len(r) == 15
    t1 = next(t for t in r if t["label"] == "T1")
    assert len(t1["qr_token"]) == 32 and t1["qr_link"].endswith("/t/" + t1["qr_token"])


def test_create_table(client, owner):
    r = client.post("/api/tables", headers=owner, json={"label": "T16", "capacity": 4, "area": "Outdoor"})
    assert r.status_code == 201
    assert len(r.json()["qr_token"]) == 32


def test_create_validation(client, owner):
    r = client.post("/api/tables", headers=owner, json={"label": "", "capacity": 0, "area": ""})
    f = r.json()["fields"]
    assert r.status_code == 400
    assert f == {"label": "Enter a table number, for example T16.", "capacity": "Enter 1 to 20 seats.",
                 "area": "Choose a dining area."}


def test_label_unique(client, owner):
    r = client.post("/api/tables", headers=owner, json={"label": "t3", "capacity": 4, "area": "Indoor"})
    assert r.status_code == 409 and r.json()["fields"]["label"] == "T3 already exists. Choose another number."


def test_edit_issues_new_token_and_old_qr_expires(client, owner, db):
    tid, old = _t(db, "T2")
    assert client.get("/api/public/table", params={"table_token": old}).json()["label"] == "T2"
    r = client.patch(f"/api/tables/{tid}", headers=owner, json={"label": "T2", "capacity": 3, "area": "Indoor"})
    assert r.status_code == 200 and r.json()["qr_token"] != old
    old_r = client.get("/api/public/table", params={"table_token": old})
    assert old_r.status_code == 410 and old_r.json()["message"] == "This QR code has expired"


def test_remove_is_soft(client, owner, db):
    tid, _ = _t(db, "T15")
    assert client.delete(f"/api/tables/{tid}", headers=owner).status_code == 200
    assert sql(db, "select status from dining_table where table_id=:t", t=tid).scalar() == "Removed"
    assert all(t["label"] != "T15" for t in client.get("/api/tables", headers=owner).json())


def test_remove_blocked_by_active_order(client, owner, db):
    tid, _ = _t(db, "T4")
    o = sql(db, "insert into orders (table_id, status, payment_method) values (:t, 'Pending', 'Cash') returning order_id",
            t=tid).scalar()
    r = client.delete(f"/api/tables/{tid}", headers=owner)
    assert r.status_code == 409 and r.json()["message"] == "T4 has an unpaid order"
    assert r.json()["hint"] == f"Order #{o} is still open. Close it first."


def test_cashier_can_manage_tables(client, cashier, kitchen):
    assert client.post("/api/tables", headers=cashier, json={"label": "X", "capacity": 2, "area": "A"}).status_code == 201   # Tables & QR: cashier too
    assert client.get("/api/tables/status", headers=kitchen).status_code == 403
    assert client.get("/api/tables/status", headers=cashier).status_code == 200
    assert client.get("/api/tables", headers=cashier).status_code == 200


def test_status_grid(client, cashier, db, frozen_clock):
    t3, _ = _t(db, "T3")
    t5, _ = _t(db, "T5")
    item = sql(db, "select item_id from menu_item where name='Nasi Lemak Ayam'").scalar()
    o1 = sql(db, "insert into orders (table_id, status, payment_method, created_at) values (:t,'Confirmed','Cash', :c) returning order_id",
             t=t3, c=frozen_clock() .replace(minute=0) - __import__('datetime').timedelta(minutes=12)).scalar()
    sql(db, "insert into order_item values (:o, :i, 2, 9.50, null, false)", o=o1, i=item)
    o2 = sql(db, "insert into orders (table_id, status, payment_method) values (:t,'Served','Cash') returning order_id", t=t5).scalar()
    sql(db, "insert into order_item values (:o, :i, 1, 21.50, null, false)", o=o2, i=item)
    g = client.get("/api/tables/status", headers=cashier).json()
    tables = {t["label"]: t for a in g["areas"] for t in a["tables"]}
    assert tables["T1"]["status"] == "Free"
    assert tables["T3"]["status"] == "Waiting for food" and tables["T3"]["minutes_waiting"] == 12
    assert tables["T5"]["status"] == "Awaiting payment" and tables["T5"]["amount"] == "25.05"   # rounded to 5 sen
    assert [a["area"] for a in g["areas"]] == ["Indoor", "Outdoor"]
    assert tables["T3"]["to_confirm"] is False                                  # confirmed: in the kitchen
    t6, _ = _t(db, "T6")
    sql(db, "insert into orders (table_id, status, payment_method) values (:t,'Pending','Cash')", t=t6)
    tables = {t["label"]: t for a in client.get("/api/tables/status", headers=cashier).json()["areas"] for t in a["tables"]}
    assert tables["T6"]["status"] == "Waiting for food" and tables["T6"]["to_confirm"] is True   # only waits for staff
