"""Step 8 – live multi-device split bill (FR-PY-05)."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

from app.services.split_service import shares
from tests.conftest import sql
from tests.test_orders import place
from tests.test_payments import CASE_35_40, tid


def test_report_case_shares_add_up():
    """Split of 35.45 (RAYA5 bill): 12.32 + 12.32 + 10.81, leftover cent to the last share."""
    txn = NS(subtotal=D("35.40"), discount=D("5.00"), service_charge=D("3.04"), sst=D("2.01"), total=D("35.45"))
    people = [NS(participant_id=i) for i in (1, 2, 3)]
    portions = [{"order_id": 1, "item_id": i, "portion_no": 1, "name": str(i), "price": p} for i, p in ((1, D("12.30")), (2, D("12.30")), (3, D("10.80")))]
    claims = {(1, 1, 1): [1], (1, 2, 1): [2], (1, 3, 1): [3]}
    s = shares(txn, people, portions, claims)
    assert [s[i]["share"] for i in (1, 2, 3)] == [D("12.32"), D("12.32"), D("10.81")]
    assert sum(s[i]["share"] for i in (1, 2, 3)) == D("35.45")
    assert (s[2]["discount"], s[2]["service_charge"], s[2]["sst"]) == (D("1.74"), D("1.06"), D("0.70"))


def test_shared_portion_divided_equally():
    txn = NS(subtotal=D("8.00"), discount=D("0"), service_charge=D("0"), sst=D("0"), total=D("8.00"))
    people = [NS(participant_id=1), NS(participant_id=2)]
    portions = [{"order_id": 1, "item_id": 1, "portion_no": 1, "name": "Mee", "price": D("8.00")}]
    s = shares(txn, people, portions, {(1, 1, 1): [1, 2]})
    assert s[1]["share"] == s[2]["share"] == D("4.00")


def paid(client, db, cashier):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50", "voucher_code": "RAYA5"})
    return r.json()["receipt_token"]


def test_full_split_flow(client, db, cashier):
    rt = paid(client, db, cashier)
    tok = client.post("/api/public/splits", json={"receipt_token": rt}).json()["split_token"]
    assert client.post("/api/public/splits", json={"receipt_token": rt}).json()["split_token"] == tok     # one split per bill
    payer = client.post(f"/api/public/splits/{tok}/participants", json={"name": "Nurul", "payer_token": rt}).json()
    assert payer["participant_receipt_token"] == rt
    wei = client.post(f"/api/public/splits/{tok}/participants", json={"name": "Wei Jie"}).json()
    r = client.post(f"/api/public/splits/{tok}/participants", json={"name": "nurul"})
    assert r.status_code == 409 and r.json()["fields"]["name"] == "Nurul is taken. Try Nurul A."
    v = client.get(f"/api/public/splits/{tok}").json()
    assert v["payer"] == "Nurul" and len(v["portions"]) == 6 and v["portions"][0]["name"] == "Nasi Lemak Ayam (1)"
    p = v["portions"]
    mine = [x for x in p if x["name"] in ("Nasi Lemak Ayam (2)", "Teh Tarik (2)")]
    v = client.put(f"/api/public/splits/{tok}/claims", json={"participant_receipt_token": wei["participant_receipt_token"],
                                                            "claims": [{k: x[k] for k in ("order_id", "item_id", "portion_no")} for x in mine]}).json()
    assert v["me"]["name"] == "Wei Jie" and v["all_claimed"] is False
    assert D(v["me"]["share_so_far"]) < D("20")                      # only what Wei Jie ticked, not the leftover
    r = client.post(f"/api/public/splits/{tok}/complete", json={"payer_token": rt})
    assert r.status_code == 409
    assert client.post(f"/api/public/splits/{tok}/complete", json={"payer_token": wei["participant_receipt_token"]}).status_code == 403
    kav = client.post(f"/api/public/splits/{tok}/payer/add-diner", json={"payer_token": rt, "name": "Kavitha"}).json()
    rest = [x for x in p if x not in mine]
    for x in rest:
        who = kav["participant_id"] if x["name"].startswith("Mee") else payer["participant_id"]
        client.post(f"/api/public/splits/{tok}/payer/assign", json={"payer_token": rt, "participant_id": who,
                                                                  "portion": {k: x[k] for k in ("order_id", "item_id", "portion_no")}})
    r = client.post(f"/api/public/splits/{tok}/complete", json={"payer_token": rt})
    assert r.status_code == 200
    shares_ = {k: D(v) for k, v in r.json()["shares"].items()}
    assert sum(shares_.values()) == D("35.45")
    mr = client.get(f"/api/public/split-receipts/{wei['participant_receipt_token']}").json()
    assert mr["status"] == "Completed" and mr["payer"] == "Nurul" and D(mr["share"]) == shares_["Wei Jie"]
    assert client.put(f"/api/public/splits/{tok}/claims", json={"participant_receipt_token": wei["participant_receipt_token"], "claims": []}).status_code == 409


def test_split_expires_after_24h(client, db, cashier, frozen_clock):
    rt = paid(client, db, cashier)
    tok = client.post("/api/public/splits", json={"receipt_token": rt}).json()["split_token"]
    frozen_clock.advance(hours=24, minutes=1)
    assert client.get(f"/api/public/splits/{tok}").status_code == 410
    assert sql(db, "select count(*) from bill_split").scalar() == 1
