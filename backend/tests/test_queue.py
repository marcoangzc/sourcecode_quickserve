"""Step 7 – walk-in queue (FR-TB-06)."""


def join(client, name="Nurul", pax=4):
    r = client.post("/api/public/queue", json={"name": name, "party_size": pax})
    assert r.status_code == 201, r.text
    return r.json()


def test_join_numbers_and_limit(client):
    assert client.get("/api/public/queue/info").json()["party_limit"] == 8          # largest table T13
    a, b = join(client, "Hafiz", 2), join(client, "Farid", 2)
    assert (a["ticket_no"], b["ticket_no"]) == ("A001", "A002") and len(a["token"]) == 32
    r = client.post("/api/public/queue", json={"name": "Big", "party_size": 9})
    assert r.status_code == 400 and r.json()["fields"]["party_size"] == "More than 8 people? Please ask staff at the counter."
    assert client.post("/api/public/queue", json={"name": " ", "party_size": 2}).json()["fields"]["name"] == "Enter your name so we can call you."


def test_own_party_limit(client, owner):
    client.put("/api/settings/queue-rules", headers=owner, json={"party_limit": 12, "hold_minutes": 5, "closed_flag_minutes": 20})
    assert client.get("/api/public/queue/info").json()["party_limit"] == 12


def test_groups_ahead_and_still_here(client):
    for n in ("A", "B"):
        join(client, n)
    me = join(client, "Nurul")
    p = client.get(f"/api/public/queue/{me['token']}").json()
    assert p["groups_ahead"] == 2 and p["ask_still_here"] is True and "wait" not in str(p.keys()).replace("waiting", "")
    client.post(f"/api/public/queue/{me['token']}/here")
    assert client.get(f"/api/public/queue/{me['token']}").json()["ask_still_here"] is False


def test_call_seat_and_no_show(client, cashier, frozen_clock):
    a, b = join(client, "Hafiz", 2), join(client, "Farid", 2)
    lst = client.get("/api/queue", headers=cashier).json()["tickets"]
    ia, ib = lst[0]["ticket_id"], lst[1]["ticket_id"]
    assert client.post(f"/api/queue/{ia}/call", headers=cashier).status_code == 200
    p = client.get(f"/api/public/queue/{a['token']}").json()
    assert p["status"] == "Called" and p["held_until"] == "2026-11-19T12:05:00+08:00"
    assert client.post(f"/api/queue/{ia}/no-show", headers=cashier).status_code == 200     # right after calling
    assert client.get(f"/api/public/queue/{b['token']}").json()["groups_ahead"] == 0
    client.post(f"/api/queue/{ib}/call", headers=cashier)
    assert client.post(f"/api/queue/{ib}/seat", headers=cashier, json={}).status_code == 200
    assert client.post(f"/api/queue/{ib}/no-show", headers=cashier).status_code == 409


def test_remove_and_restore_old_place(client, cashier, frozen_clock):
    a, b, c = join(client, "A"), join(client, "B"), join(client, "C")
    ib = client.get("/api/queue", headers=cashier).json()["tickets"][1]["ticket_id"]
    r = client.post(f"/api/queue/{ib}/remove", headers=cashier, json={"reason": "Took two numbers"})
    assert r.status_code == 200
    assert client.get(f"/api/public/queue/{c['token']}").json()["groups_ahead"] == 1
    removed = client.get("/api/queue", headers=cashier).json()["removed"]
    assert removed[0]["ticket_no"] == "A002" and removed[0]["restore_by"] == "2026-11-19T12:15:00+08:00"
    frozen_clock.advance(minutes=14)
    assert client.post(f"/api/queue/{ib}/restore", headers=cashier).status_code == 200
    assert client.get(f"/api/public/queue/{b['token']}").json()["groups_ahead"] == 1          # old place
    assert client.get(f"/api/public/queue/{c['token']}").json()["groups_ahead"] == 2


def test_restore_after_15_min_refused(client, cashier, frozen_clock):
    join(client, "A")
    i = client.get("/api/queue", headers=cashier).json()["tickets"][0]["ticket_id"]
    client.post(f"/api/queue/{i}/remove", headers=cashier, json={"reason": "Asked to cancel"})
    frozen_clock.advance(minutes=16)
    assert client.post(f"/api/queue/{i}/restore", headers=cashier).status_code == 409


def test_page_closed_flag_and_heartbeat(client, cashier, frozen_clock):
    me = join(client, "A")
    frozen_clock.advance(minutes=21)
    t = client.get("/api/queue", headers=cashier).json()["tickets"][0]
    assert t["page_closed"] is True and t["page_closed_min"] == 21
    client.get(f"/api/public/queue/{me['token']}")                     # page opened again → heartbeat
    assert client.get("/api/queue", headers=cashier).json()["tickets"][0]["page_closed"] is False


def test_leave_and_edit_pax(client):
    me = join(client, "A", 4)
    assert client.patch(f"/api/public/queue/{me['token']}", json={"party_size": 5}).json()["party_size"] == 5
    assert client.post(f"/api/public/queue/{me['token']}/leave").json()["status"] == "Left"


def test_kitchen_cannot_run_queue(client, kitchen):
    assert client.get("/api/queue", headers=kitchen).status_code == 403
