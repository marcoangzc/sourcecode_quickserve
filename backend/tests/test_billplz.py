"""BillplzGateway (sandbox) – no network: Billplz's API is faked with httpx.MockTransport."""
from urllib.parse import parse_qsl, urlencode

import httpx
import pytest

from app.services import payment_gateway
from app.services.payment_gateway import BillplzGateway, billplz_mobile, x_signature, x_signature_source
from tests.conftest import sql
from tests.test_orders import place
from tests.test_payments import CASE_35_40, tid

KEY = "test-x-signature-key"


# ---------------------------------------------------------------- X Signature source string
def test_source_string_sorts_case_insensitively_and_longer_prefix_first():
    d = {"paid": "false", "amount": "200", "paid_at": "", "id": "abc", "paid_amount": "0", "mobile": "", "x_signature": "x"}
    assert x_signature_source(d) == "amount200|idabc|mobile|paid_amount0|paid_at|paidfalse"


def test_redirect_source_string_uses_billplz_prefix():
    d = {"billplz": {"paid": "true", "id": "abc", "paid_at": "2026-11-24 10:00:00 +0800", "x_signature": "x"}}
    assert x_signature_source(d) == "billplzidabc|billplzpaid_at2026-11-24 10:00:00 +0800|billplzpaidtrue"


# The worked examples in the Billplz API docs (support.billplz.com/api, "X Signature verification")
DOCS_KEY = "S-s7b4yWpp9h7rrkNM1i3Z_g"


def test_callback_signature_matches_billplz_docs_example():
    d = {"id": "zq0tm2wc", "collection_id": "yhx5t1pp", "paid": "true", "state": "paid", "amount": "100",
         "paid_amount": "100", "due_at": "2018-9-27", "email": "tester@test.com", "mobile": "", "name": "TESTER",
         "url": "http://www.billplz-sandbox.com/bills/zq0tm2wc", "paid_at": "2018-09-27 15:15:09 +0800"}
    assert x_signature(d, DOCS_KEY) == "0fe0a20b8d557eeae570377783d062a3816a9ea80f368860bacfa7ec3ca4d00e"


def test_redirect_signature_matches_billplz_docs_example():
    d = {"billplz": {"id": "zq0tm2wc", "paid": "true", "paid_at": "2018-09-27 15:15:09 +0800"}}
    assert x_signature(d, DOCS_KEY) == "4aab095fe5a39b1d534500988f9a0cb085cd1b6d5bbb55dd4e02ea6fa102b47b"


def test_mobile_gets_country_code_or_is_left_out():
    assert billplz_mobile("0123456789") == "60123456789" and billplz_mobile("011-2345 6789") == "601123456789"
    assert billplz_mobile(None) is None and billplz_mobile("12345") is None


# ---------------------------------------------------------------- end-to-end with a fake Billplz
@pytest.fixture()
def billplz():
    calls = []

    def handler(request: httpx.Request):
        calls.append(request)
        n = len(calls)
        return httpx.Response(200, json={"id": f"bill{n}", "url": f"https://www.billplz-sandbox.com/bills/bill{n}"})

    gw = BillplzGateway("https://www.billplz-sandbox.com/api", "api-key", KEY, "col123", "customer@quickserve.test",
                        callback_url="http://api/api/payments/gateway-webhook",
                        redirect_url="http://api/api/payments/billplz/return",
                        client=httpx.Client(transport=httpx.MockTransport(handler)))
    old, payment_gateway._gw = payment_gateway._gw, gw
    yield calls
    payment_gateway._gw = old


def start(client, db, cashier, label="T3"):
    o = place(client, db, CASE_35_40, label=label)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    tok = sql(db, "select qr_token from dining_table where label=:l", l=label).scalar()
    r = client.post("/api/public/payments/online", json={"table_token": tok, "method": "EWallet"})
    assert r.status_code == 200, r.text
    return tok, r.json()["checkout_url"]


def callback(client, ref, paid=True, amount=4130):          # bill 41.28, rounded to 41.30
    d = {"id": ref, "collection_id": "col123", "paid": "true" if paid else "false", "state": "paid" if paid else "due",
         "amount": str(amount), "paid_amount": str(amount if paid else 0), "due_at": "2026-11-19", "email": "customer@quickserve.test",
         "mobile": "", "name": "Table T3", "url": f"https://www.billplz-sandbox.com/bills/{ref}", "paid_at": "2026-11-19 12:00:00 +0800"}
    d["x_signature"] = x_signature(d, KEY)
    return client.post("/api/payments/gateway-webhook", content=urlencode(d),
                       headers={"Content-Type": "application/x-www-form-urlencoded"})


def returned(client, ref, paid=True):
    d = {"id": ref, "paid": "true" if paid else "false", "paid_at": "2026-11-19 12:00:00 +0800"}
    d["x_signature"] = x_signature({"billplz": d}, KEY)
    q = urlencode({f"billplz[{k}]": v for k, v in d.items()})
    return client.get(f"/api/payments/billplz/return?{q}", follow_redirects=False)


def txns(db):
    return sql(db, "select count(*) from transaction").scalar()


def test_create_bill_sends_cents_collection_and_basic_auth(client, db, cashier, billplz):
    _, url = start(client, db, cashier)
    assert url == "https://www.billplz-sandbox.com/bills/bill1"
    req = billplz[0]
    form = dict(parse_qsl(req.content.decode()))
    assert req.url.path.endswith("/v3/bills") and req.headers["authorization"].startswith("Basic ")
    assert form["amount"] == "4130" and form["collection_id"] == "col123" and form["deliver"] == "false"
    assert form["callback_url"].endswith("/api/payments/gateway-webhook")
    assert sql(db, "select status from gateway_checkout where ref='bill1'").scalar() == "open"


def test_paid_callback_records_once_and_redirect_opens_receipt(client, db, cashier, billplz):
    start(client, db, cashier)
    before = txns(db)
    r = callback(client, "bill1")
    assert r.status_code == 200 and r.json()["recorded"] is True
    rt = r.json()["receipt_token"]
    assert callback(client, "bill1").json()["receipt_token"] == rt         # retried callback: no second payment
    assert txns(db) == before + 1
    red = returned(client, "bill1")
    assert red.status_code == 303 and red.headers["location"].endswith(f"/r/{rt}")


def test_redirect_before_callback_records_the_payment(client, db, cashier, billplz):
    start(client, db, cashier)
    red = returned(client, "bill1")
    rt = sql(db, "select receipt_token from gateway_checkout where ref='bill1'").scalar()
    assert rt and red.headers["location"].endswith(f"/r/{rt}")
    assert callback(client, "bill1").json()["receipt_token"] == rt


def test_forged_signature_changes_nothing(client, db, cashier, billplz):
    start(client, db, cashier)
    before = txns(db)
    body = urlencode({"id": "bill1", "paid": "true", "amount": "4130", "x_signature": "0" * 64})
    r = client.post("/api/payments/gateway-webhook", content=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code != 200 and txns(db) == before
    assert returned(client, "bill1").status_code == 303 and txns(db) == before + 1   # genuine redirect still works


def test_paid_after_cashier_already_took_payment_needs_review_not_lost(client, db, cashier, billplz):
    """Issue #7: the gateway says PAID but the table was paid in cash meanwhile → flag it, don't drop it."""
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    before = txns(db)
    r = callback(client, "bill1")
    assert r.json()["recorded"] is False and r.json()["status"] == "needs_review"
    assert txns(db) == before
    assert sql(db, "select status from gateway_checkout where ref='bill1'").scalar() == "needs_review"
    assert returned(client, "bill1").headers["location"].endswith("/payment-check/bill1")


def test_wrong_amount_needs_review(client, db, cashier, billplz):
    start(client, db, cashier)
    assert callback(client, "bill1", amount=100).json()["status"] == "needs_review"


def test_failed_payment_sends_customer_back_to_the_bill(client, db, cashier, billplz):
    tok, _ = start(client, db, cashier)
    before = txns(db)
    assert callback(client, "bill1", paid=False).json()["status"] == "failed"
    red = returned(client, "bill1", paid=False)
    assert red.headers["location"].endswith(f"/t/{tok}/pay?failed=1") and txns(db) == before


def test_staff_review_list_and_resolve(client, db, cashier, kitchen, billplz):
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    callback(client, "bill1")
    # customer page: no staff-only details
    pc = client.get("/api/public/payment-check/bill1").json()
    assert pc["status"] == "needs_review" and pc["amount"] == "41.30" and "note" not in pc
    # staff list
    assert client.get("/api/payments/review", headers=kitchen).status_code == 403
    lst = client.get("/api/payments/review", headers=cashier).json()
    assert [i["ref"] for i in lst["open"]] == ["bill1"] and "not recorded" in lst["open"][0]["note"]
    # resolve needs a reason, then moves to "resolved"
    assert client.post("/api/payments/review/bill1/resolve", headers=cashier, json={"resolution": "  "}).status_code == 400
    r = client.post("/api/payments/review/bill1/resolve", headers=cashier, json={"resolution": "Refunded RM41.30 in Billplz"})
    assert r.status_code == 200
    lst = client.get("/api/payments/review", headers=cashier).json()
    assert lst["open"] == [] and lst["resolved"][0]["resolved_by"] == "Aina"
    assert client.post("/api/payments/review/bill1/resolve", headers=cashier, json={"resolution": "again"}).status_code == 409
    # a late duplicate callback does not reopen it
    assert callback(client, "bill1").json()["status"] == "resolved"
    assert client.get("/api/public/payment-check/bill1").json()["status"] == "resolved"


def test_payment_check_open_waits_and_unknown_is_404(client, db, cashier, billplz):
    start(client, db, cashier)
    c = client.get("/api/public/payment-check/bill1").json()           # no result yet; Billplz says not paid
    assert c["status"] == "open" and c["receipt_token"] is None and "note" not in c
    assert client.get("/api/public/payment-check/nope").status_code == 404


def test_payment_check_asks_billplz_when_the_callback_is_late(client, db, cashier, billplz):
    tok, _ = start(client, db, cashier)
    gw = payment_gateway._gw
    gw.get_bill = lambda ref: {"id": ref, "paid": True, "state": "paid", "amount": 4130, "paid_amount": 4130}
    c = client.get("/api/public/payment-check/bill1").json()
    assert c["status"] == "paid" and c["receipt_token"] and txns(db) == 1
    assert callback(client, "bill1").status_code == 200 and txns(db) == 1      # the late callback changes nothing


def test_paid_amount_zero_on_a_paid_bill_uses_amount(client, db, cashier, billplz):
    start(client, db, cashier)
    d = {"id": "bill1", "paid": "true", "amount": "4130", "paid_amount": "0"}
    assert payment_gateway._gw._event(d)["amount_cents"] == 4130


def test_home_summary_counts_payments_to_check(client, db, cashier, owner, billplz):
    assert client.get("/api/home/summary", headers=owner).json()["payments_to_check"] == 0
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    callback(client, "bill1")                                         # → needs_review
    assert client.get("/api/home/summary", headers=owner).json()["payments_to_check"] == 1
    assert client.get("/api/home/summary", headers=cashier).json()["payments_to_check"] == 1
    client.post("/api/payments/review/bill1/resolve", headers=cashier, json={"resolution": "Refunded in Billplz"})
    assert client.get("/api/home/summary", headers=owner).json()["payments_to_check"] == 0


def test_paying_one_bill_deletes_the_other_open_bill_of_the_table(client, db, cashier, billplz):
    tok, _ = start(client, db, cashier)
    assert client.post("/api/public/payments/online", json={"table_token": tok}).status_code == 200   # bill2
    assert callback(client, "bill1").json()["recorded"] is True
    deletes = [r.url.path for r in billplz if r.method == "DELETE"]
    assert deletes == ["/api/v3/bills/bill2"]
    assert sql(db, "select status from gateway_checkout where ref='bill2'").scalar() == "failed"



def test_billplz_has_no_refund_api_so_staff_refund_by_hand(client, db, cashier, owner, billplz):
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    callback(client, "bill1")                                           # needs_review
    r = client.post("/api/payments/review/bill1/refund", headers=cashier)
    assert r.status_code == 409 and "Billplz dashboard" in r.json()["message"]
    assert sql(db, "select status from gateway_checkout where ref='bill1'").scalar() == "needs_review"


def test_billplz_refund_is_recorded_with_a_manual_reminder(client, db, cashier, owner, billplz):
    start(client, db, cashier)
    rt = callback(client, "bill1").json()["receipt_token"]
    txn = sql(db, "select txn_id from transaction where receipt_token=:t", t=rt).scalar()
    r = client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "1.00", "reason": "x"})
    assert r.status_code == 200 and r.json()["gateway_refund"]["status"] == "manual"
