"""Step 6 – payment, e-receipt, void, members and vouchers (FR-PY-01/04, FR-MB-01..04).
Uses the report's bill cases with 10 % service charge and 6 % SST."""
import re

from tests.conftest import sql
from tests.test_orders import item, place, token


def confirmed(client, db, cashier, lines, label="T3", method="Online"):
    o = place(client, db, lines, method=method, label=label)
    assert client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier).status_code == 200
    return o


CASE_35_40 = [("Nasi Lemak Ayam", 2, None), ("Mee Goreng Mamak", 1, None), ("Teh Tarik", 3, None)]
CASE_21_50 = [("Nasi Goreng Kampung", 1, None), ("Roti Canai (2 pcs)", 2, None), ("Milo Ais", 2, None)]


def tid(db, label):
    return sql(db, "select table_id from dining_table where label=:l", l=label).scalar()


def siti(db):
    return sql(db, "select member_id from member where name='Siti Aminah'").scalar()


def test_bill_quote_and_voucher(client, db, cashier):
    confirmed(client, db, cashier, CASE_35_40)
    b = client.get("/api/public/bill", params={"table_token": token(db)}).json()
    assert (b["subtotal"], b["service_charge"], b["sst"], b["bill_total"], b["rounding"], b["total"]) == ("35.40", "3.54", "2.34", "41.28", "0.02", "41.30")
    b = client.get("/api/public/bill", params={"table_token": token(db), "voucher_code": "raya5", "member_phone": "012-345 6789"}).json()
    assert (b["discount"], b["service_charge"], b["sst"], b["total"]) == ("5.00", "3.04", "2.01", "35.45")
    assert b["member"]["name"] == "Siti Aminah" and b["points"] == 35 and b["errors"] == {}


def test_expired_voucher_keeps_bill(client, db, cashier):
    confirmed(client, db, cashier, CASE_35_40)
    b = client.get("/api/public/bill", params={"table_token": token(db), "voucher_code": "MERDEKA10"}).json()
    assert b["errors"] == {"voucher_code": "MERDEKA10 expired on 31 Aug 2026."} and b["total"] == "41.30"
    b = client.get("/api/public/bill", params={"table_token": token(db), "voucher_code": "MEMBER10"}).json()
    assert b["errors"]["voucher_code"] == "MEMBER10 is for members. Enter a member phone first."


def test_cash_payment_change_token_and_points(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9", method="Cash")
    old = token(db, "T9")
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "cash_tendered": "50", "member_phone": "0167788990"})
    assert r.status_code == 200 and r.json()["message"] == "Payment successful"
    assert r.json()["total"] == "25.05" and r.json()["change"] == "24.95"      # bill 25.07, rounded to 5 sen
    assert client.get("/api/public/table", params={"table_token": old}).status_code == 410       # old QR expired
    assert sql(db, "select count(*) from orders where txn_id is null and table_id=:t and status in ('Confirmed','Served')", t=tid(db, "T9")).scalar() == 0
    assert sql(db, "select points from member where name='Kavitha Raj'").scalar() == 120 + 25
    rc = client.get(f"/api/public/receipts/{r.json()['receipt_token']}").json()
    assert re.match(r"^R-20261119-\d{4}$", rc["receipt_no"]) and rc["points_earned"] == 25 and rc["table_label"] == "T9"


def test_cash_less_than_total(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "cash_tendered": "20"})
    assert r.status_code == 400 and r.json()["fields"]["cash_tendered"] == "Cash is less than RM25.05."


def test_nothing_to_pay(client, db, cashier):
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T2"), "cash_tendered": "20"})
    assert r.status_code == 409


def test_reward_redeem_then_bill(client, db, cashier):
    r = client.post(f"/api/members/{siti(db)}/redeem", headers=cashier, json={"item_id": item(db, "Teh Tarik"), "table_id": tid(db, "T7")})
    assert r.status_code == 200 and r.json()["message"] == "Reward added to T7" and r.json()["points"] == 1040
    confirmed(client, db, cashier, [("Roti Canai (2 pcs)", 1, None), ("Teh Tarik", 2, None)], label="T7")
    b = client.get("/api/bill/%d" % tid(db, "T7"), headers=cashier, params={"member_phone": "0123456789"}).json()
    assert (b["subtotal"], b["service_charge"], b["sst"], b["bill_total"], b["total"], b["points"]) == ("8.00", "0.80", "0.53", "9.33", "9.35", 9)
    assert any(l["is_reward"] and l["line_total"] == "0.00" for l in b["lines"])
    hist = client.get(f"/api/members/{siti(db)}", headers=cashier).json()["history"]
    assert hist[0]["what"] == "Redeemed: Teh Tarik reward" and hist[0]["points"] == -200 and hist[0]["after"] == 1040


def test_not_enough_points_and_inactive(client, db, cashier, owner):
    kav = sql(db, "select member_id from member where name='Kavitha Raj'").scalar()
    r = client.post(f"/api/members/{kav}/redeem", headers=cashier, json={"item_id": item(db, "Teh Tarik"), "table_id": tid(db, "T3")})
    assert r.status_code == 409 and r.json()["message"] == "Not enough points" and r.json()["hint"] == "Need 80 more. Choose another reward."
    client.post(f"/api/members/{siti(db)}/deactivate", headers=owner)
    r = client.post(f"/api/members/{siti(db)}/redeem", headers=cashier, json={"item_id": item(db, "Teh Tarik"), "table_id": tid(db, "T3")})
    assert r.status_code == 409
    d = client.get(f"/api/members/{siti(db)}", headers=owner).json()
    assert d["status"] == "Inactive" and d["deactivated_by"] == "Mei Ling"


def test_rewards_affordable(client, db, cashier):
    kav = sql(db, "select member_id from member where name='Kavitha Raj'").scalar()
    rw = {r["name"]: r for r in client.get("/api/rewards", headers=cashier, params={"member_id": kav}).json()}
    assert rw["Teh Tarik"]["affordable"] is False and rw["Teh Tarik"]["points_missing"] == 80


def test_online_sandbox_success_and_fail(client, db, cashier):
    confirmed(client, db, cashier, CASE_35_40)
    r = client.post("/api/public/payments/online", json={"table_token": token(db), "voucher_code": "RAYA5", "member_phone": "0123456789", "method": "Card"})
    session = r.json()["checkout_url"].rsplit("/", 1)[1]
    assert client.get(f"/api/sandbox/checkout/{session}").json()["amount"] == "35.45"
    bad = client.post(f"/api/sandbox/checkout/{session}/pay", json={"outcome": "declined"}).json()
    assert "failed=1" in bad["redirect"] and sql(db, "select count(*) from transaction").scalar() == 0
    # the declined page can't be paid again (#17): back to the bill, start a new payment
    assert client.post(f"/api/sandbox/checkout/{session}/pay", json={"outcome": "success"}).status_code == 410
    r = client.post("/api/public/payments/online", json={"table_token": token(db), "voucher_code": "RAYA5", "member_phone": "0123456789", "method": "Card"})
    session = r.json()["checkout_url"].rsplit("/", 1)[1]
    ok = client.post(f"/api/sandbox/checkout/{session}/pay", json={"outcome": "success"}).json()
    assert ok["redirect"].startswith("/r/")
    rc = client.get(f"/api/public/receipts/{ok['redirect'][3:]}").json()
    assert rc["total"] == "35.45" and rc["voucher_code"] == "RAYA5" and rc["points_earned"] == 35 and rc["member"]["points"] == 1275
    assert rc["method_text"] == "Card"


def test_webhook_needs_signature(client):
    r = client.post("/api/payments/gateway-webhook", content=b'{"type":"payment.succeeded"}', headers={"X-Signature": "bad"})
    assert r.status_code == 403


def test_cash_wait_finds_receipt(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    intent = client.post("/api/public/payments/cash-intent", json={"table_token": token(db, "T9")}).json()
    assert intent["total"] == "25.05"                      # bill 25.07, rounded
    assert client.get(f"/api/public/payments/wait/{intent['intent']}").json()["paid"] is False
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "cash_tendered": "30"})
    assert client.get(f"/api/public/payments/wait/{intent['intent']}").json()["paid"] is True


def test_void_needs_owner(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9")
    t = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "cash_tendered": "30"}).json()
    txn = sql(db, "select txn_id from transaction where receipt_token=:r", r=t["receipt_token"]).scalar()
    r = client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": "Charged to the wrong table", "owner_login_id": "meiling", "owner_password": "x"})
    assert r.status_code == 403 and r.json()["message"] == "Supervisor approval failed"
    r = client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": "Charged to the wrong table", "owner_login_id": "aina", "owner_password": "Demo@1234"})
    assert r.status_code == 403                                    # a cashier cannot approve
    r = client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": "Charged to the wrong table", "owner_login_id": "meiling", "owner_password": "Demo@1234"})
    v = r.json()["transaction"]
    assert v["status"] == "Voided" and v["voided_by"] == "Mei Ling" and v["void_requested_by"] == "Aina" and v["reason"] == "Charged to the wrong table"
    assert sql(db, "select count(*) from transaction where txn_id=:t", t=txn).scalar() == 1   # never deleted


def test_member_rules(client, db, cashier, owner):
    r = client.post("/api/members", headers=cashier, json={"name": "Kavitha Raj", "phone": "012-345 6789"})
    assert r.status_code == 409 and r.json()["fields"]["phone"] == "Already registered to Siti Aminah." and r.json()["member_id"] == siti(db)
    r = client.post("/api/members", headers=cashier, json={"name": "", "phone": "0312345678", "email": "nope"})
    f = r.json()["fields"]
    assert set(f) == {"name", "phone", "email"}
    r = client.post("/api/members", headers=cashier, json={"name": "Nurul Izzah", "phone": "+60 11-2345 6789"})
    assert r.status_code == 201 and r.json()["member"]["phone"] == "011-2345 6789"
    assert [m["name"] for m in client.get("/api/members", headers=cashier, params={"q": "345"}).json()] == ["Nurul Izzah", "Siti Aminah"]
    r = client.post(f"/api/members/{siti(db)}/adjust-points", headers=owner, json={"points": -1500, "reason": "Wrong member"})
    assert r.status_code == 400 and r.json()["fields"]["points"] == "Balance can't go below 0."
    assert client.post(f"/api/members/{siti(db)}/adjust-points", headers=cashier, json={"points": 5, "reason": "x"}).status_code == 403
    r = client.post(f"/api/members/{siti(db)}/adjust-points", headers=owner, json={"points": 100, "reason": "Points missed"})
    assert r.json()["points"] == 1340


def test_voucher_rules(client, owner, cashier):
    base = {"code": "CNY8", "discount_type": "Amount", "value": "8", "min_bill": "40", "start_date": "2027-01-29", "end_date": "2027-02-12"}
    assert client.post("/api/vouchers", headers=owner, json=base).status_code == 201
    r = client.post("/api/vouchers", headers=owner, json={**base, "code": "merdeka10"})
    assert r.status_code == 409 and r.json()["fields"]["code"] == "MERDEKA10 already exists. Choose another code."
    r = client.post("/api/vouchers", headers=owner, json={**base, "code": "CNY9", "end_date": "2027-01-20"})
    assert r.json()["fields"]["end_date"] == "End date is before the start date."
    assert client.post("/api/vouchers", headers=owner, json={**base, "code": "FOREVER", "end_date": None}).status_code == 201
    r = client.post("/api/vouchers", headers=owner, json={**base, "code": "BIG", "discount_type": "Percent", "value": "120"})
    assert r.json()["fields"]["value"] == "Enter 100% or less."
    lst = {v["code"]: v for v in client.get("/api/vouchers", headers=owner).json()["vouchers"]}
    assert lst["MERDEKA10"]["status"] == "Expired" and lst["MEMBER10"]["valid"] == "No end date"
    assert lst["RAYA5"]["describe"] == "RM5.00 off" and lst["MEMBER10"]["describe"] == "10% off, members only"
    assert lst["RAYA5"]["valid"] == "1 Nov to 31 Dec 2026" and lst["MERDEKA10"]["valid"] == "25 to 31 Aug 2026"
    vid = lst["RAYA5"]["voucher_id"]
    client.post(f"/api/vouchers/{vid}/deactivate", headers=owner)
    assert client.get("/api/vouchers/search", headers=cashier, params={"code": "raya5"}).json()["status"] == "Deactivated"


# ---------------------------------------------------------------- membership rules (Settings · Membership)
def test_phone_not_found_shows_error_and_can_join(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9", method="Cash")
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "0199999999"}).json()
    assert b["errors"]["member_phone"].startswith("No member with this number") and b["can_join"] is True
    b = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "123"}).json()
    assert b["errors"]["member_phone"].startswith("Enter a Malaysian mobile number")


def test_rate_fee_and_join_while_paying_by_card(client, db, cashier, owner):
    r = client.put("/api/settings/membership", headers=owner, json={"rm_per_point": 10, "membership_fee": "10.00"})
    assert r.status_code == 200 and r.json()["rm_per_point"] == 10
    confirmed(client, db, cashier, CASE_21_50, label="T9", method="Cash")
    q = client.get(f"/api/bill/{tid(db, 'T9')}", headers=cashier, params={"member_phone": "019-999 9999", "join_name": "Ali"}).json()
    assert q["join"]["name"] == "Ali" and q["membership_fee"] == "10.00" and q["total"] == "35.05" and q["points"] == 2
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "member_phone": "0199999999",
                                                               "join_name": "Ali", "method": "Card"})
    assert r.status_code == 200, r.text
    assert sql(db, "select points from member where phone='0199999999'").scalar() == 2      # RM25.07 → 2 points
    rc = client.get(f"/api/public/receipts/{r.json()['receipt_token']}").json()
    assert rc["membership_fee"] == "10.00" and rc["method"] == "Card" and rc["total"] == "35.05" and rc["points_earned"] == 2


def test_cash_needs_tendered(client, db, cashier):
    confirmed(client, db, cashier, CASE_21_50, label="T9", method="Cash")
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T9"), "method": "Cash"})
    assert r.status_code == 400 and r.json()["fields"]["cash_tendered"] == "Enter the cash received."


def test_refunded_transaction_cannot_be_voided(client, db, cashier, owner):
    """Issue #6: Paid → Refunded or Paid → Voided, never Refunded → Voided."""
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    rt = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"}).json()["receipt_token"]
    txn_id = sql(db, "select txn_id from transaction where receipt_token=:r", r=rt).scalar()
    assert client.post(f"/api/transactions/{txn_id}/refund", headers=owner, json={"amount": "5.00", "reason": "Cold food"}).status_code == 200
    r = client.post(f"/api/transactions/{txn_id}/void", headers=cashier,
                    json={"reason": "Mistake", "owner_login_id": "meiling", "owner_password": "Demo@1234"})
    assert r.status_code == 409 and r.json()["message"] == "A refunded transaction cannot be voided."
    assert sql(db, "select status from transaction where txn_id=:t", t=txn_id).scalar() == "Refunded"
