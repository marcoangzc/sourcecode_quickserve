"""API gaps 1 and 2 (docs/frontend-payment-notes.md): the Pay page learns which gateway is on, and an
online payment is recorded with the method the customer actually used on the gateway's page."""
import httpx
import pytest

from app.services import payment_gateway
from app.services.payment_gateway import BillplzGateway, channel_to_method
from tests.conftest import sql
from tests.test_billplz import KEY, callback, txns
from tests.test_orders import place
from tests.test_payments import CASE_35_40


def token(db, label="T3"):
    return sql(db, "select qr_token from dining_table where label=:l", l=label).scalar()


# ---------------------------------------------------------------- gap 1: gateway on the bill
def test_bill_says_which_gateway_and_test_mode(client, db):
    b = client.get("/api/public/bill", params={"table_token": token(db)}).json()
    assert b["gateway"] == {"name": "sandbox", "test_mode": True}


def test_billplz_production_url_is_not_test_mode(monkeypatch):
    from app.core import config
    c = config.get_config()
    monkeypatch.setattr(c, "payment_gateway", "billplz")
    for k in ("billplz_api_key", "billplz_x_signature_key", "billplz_collection_id"):
        monkeypatch.setattr(c, k, "set")
    monkeypatch.setattr(c, "billplz_base_url", "https://www.billplz.com/api")
    assert payment_gateway.gateway_info() == {"name": "billplz", "test_mode": False}
    monkeypatch.setattr(c, "billplz_base_url", "https://www.billplz-sandbox.com/api")
    assert payment_gateway.gateway_info() == {"name": "billplz", "test_mode": True}


# ---------------------------------------------------------------- gap 2: method from the gateway
def test_channel_mapping():
    assert channel_to_method("MB2U0227") == "OnlineBanking"          # FPX bank code
    assert channel_to_method("FPX") == "OnlineBanking"
    assert channel_to_method("TOUCHNGO") == "EWallet" and channel_to_method("Boost") == "EWallet"
    assert channel_to_method("VISA") == "Card" and channel_to_method("credit_card") == "Card"
    assert channel_to_method("") is None and channel_to_method("SOMETHING") is None
    # every payment_channel the Billplz docs list
    docs = {"AMEXMBB": "Card", "BANKISLAM": "Card", "BOOST": "EWallet", "TOUCHNGO": "EWallet", "EBPGMBB": "Card",
            "FPX": "OnlineBanking", "FPXB2B1": "OnlineBanking", "ISUPAYPAL": "EWallet", "MPGS": "Card", "OCBC": "Card",
            "RAZERPAYWALLET": "EWallet", "SECUREACCEPTANCE": "Card", "SENANGPAY": "Card", "TWOCTWOP": "Card",
            "TWOCTWOPIPP": "Card", "TWOCTWOPWALLET": "EWallet", "BILLPLZ": None, "PAYDEE": None}
    assert {c: channel_to_method(c) for c in docs} == docs


def test_online_payment_needs_no_method(client, db, cashier):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    r = client.post("/api/public/payments/online", json={"table_token": token(db)})
    assert r.status_code == 200 and r.json()["checkout_url"]


def test_sandbox_records_the_channel_used(client, db, cashier):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    url = client.post("/api/public/payments/online", json={"table_token": token(db)}).json()["checkout_url"]
    session = url.rsplit("/", 1)[1]
    r = client.post(f"/api/sandbox/checkout/{session}/pay", json={"outcome": "success", "channel": "OnlineBanking"})
    rt = r.json()["redirect"].rsplit("/", 1)[1]
    assert sql(db, "select method from transaction where receipt_token=:t", t=rt).scalar() == "OnlineBanking"
    assert client.get(f"/api/public/receipts/{rt}").json()["method_text"] == "Online banking"


@pytest.fixture()
def billplz_fpx():
    def handler(request: httpx.Request):
        if request.url.path.endswith("/transactions"):
            return httpx.Response(200, json={"bill_id": "bill1", "transactions": [
                {"id": "t1", "status": "completed", "completed_at": "2026-11-19T12:00:00.000+08:00", "payment_channel": "MB2U0227"}]})
        return httpx.Response(200, json={"id": "bill1", "url": "https://www.billplz-sandbox.com/bills/bill1"})
    gw = BillplzGateway("https://www.billplz-sandbox.com/api", "api-key", KEY, "col123", "customer@quickserve.test",
                        callback_url="http://api/cb", redirect_url="http://api/ret",
                        client=httpx.Client(transport=httpx.MockTransport(handler)))
    old, payment_gateway._gw = payment_gateway._gw, gw
    yield
    payment_gateway._gw = old


def test_billplz_records_fpx_as_online_banking(client, db, cashier, billplz_fpx):
    o = place(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    client.post("/api/public/payments/online", json={"table_token": token(db)})
    before = txns(db)
    assert callback(client, "bill1").status_code == 200
    assert txns(db) == before + 1
    assert sql(db, "select t.method from transaction t join gateway_checkout g on g.receipt_token = t.receipt_token "
                   "where g.ref='bill1'").scalar() == "OnlineBanking"


def test_billplz_lookup_failure_still_records(client, db, cashier):
    def handler(request: httpx.Request):
        if request.url.path.endswith("/transactions"):
            return httpx.Response(500, text="down")
        return httpx.Response(200, json={"id": "bill9", "url": "https://www.billplz-sandbox.com/bills/bill9"})
    gw = BillplzGateway("https://www.billplz-sandbox.com/api", "api-key", KEY, "col123", "c@q.test", callback_url="x", redirect_url="y",
                        client=httpx.Client(transport=httpx.MockTransport(handler)))
    old, payment_gateway._gw = payment_gateway._gw, gw
    try:
        o = place(client, db, CASE_35_40)
        client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
        client.post("/api/public/payments/online", json={"table_token": token(db)})
        before = txns(db)
        callback(client, "bill9")
        assert txns(db) == before + 1                                    # recorded anyway, as Card
        assert sql(db, "select method from transaction order by txn_id desc limit 1").scalar() == "Card"
    finally:
        payment_gateway._gw = old


# ---------------------------------------------------------------- review fixes: raw channel kept, lookup outside the lock
def _gw_with_channel(channel):
    def handler(request: httpx.Request):
        if request.url.path.endswith("/transactions"):
            return httpx.Response(200, json={"transactions": [{"status": "completed", "payment_channel": channel}]})
        return httpx.Response(200, json={"id": "bill1", "url": "https://www.billplz-sandbox.com/bills/bill1"})
    return BillplzGateway("https://www.billplz-sandbox.com/api", "api-key", KEY, "col123", "c@q.test", callback_url="x",
                          redirect_url="y", client=httpx.Client(transport=httpx.MockTransport(handler)))


def _paid(client, db, cashier, gw):
    old, payment_gateway._gw = payment_gateway._gw, gw
    try:
        o = place(client, db, CASE_35_40)
        client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
        client.post("/api/public/payments/online", json={"table_token": token(db)})
        return callback(client, "bill1").json()
    finally:
        payment_gateway._gw = old


def test_known_channel_is_kept_raw_with_its_source(client, db, cashier):
    _paid(client, db, cashier, _gw_with_channel("MB2U0227"))
    p = sql(db, "select payload from gateway_checkout where ref='bill1'").scalar()
    assert (p["method"], p["channel_raw"], p["method_source"]) == ("OnlineBanking", "MB2U0227", "gateway")


def test_unknown_channel_falls_back_but_raw_code_is_kept(client, db, cashier):
    _paid(client, db, cashier, _gw_with_channel("WEIRDCODE"))
    p = sql(db, "select payload from gateway_checkout where ref='bill1'").scalar()
    assert (p["method"], p["channel_raw"], p["method_source"]) == ("Card", "WEIRDCODE", "default")
    assert sql(db, "select method from transaction order by txn_id desc limit 1").scalar() == "Card"


def test_channel_lookup_happens_before_the_row_lock(client, db, cashier, monkeypatch):
    """The gateway is asked how the customer paid while the checkout row is NOT locked (no FOR UPDATE yet)."""
    seen = []
    real_execute = type(db).execute

    def spy(self, stmt, *a, **kw):
        if "for update" in str(stmt).lower() and "gateway_checkout" in str(stmt).lower():
            seen.append("lock")
        return real_execute(self, stmt, *a, **kw)
    gw = _gw_with_channel("TOUCHNGO")
    real_lookup = gw.paid_channel
    gw.paid_channel = lambda ref: (seen.append("lookup"), real_lookup(ref))[1]
    monkeypatch.setattr(type(db), "execute", spy)
    _paid(client, db, cashier, gw)
    assert seen[:2] == ["lookup", "lock"]


def test_staff_review_shows_channel_but_customer_page_does_not(client, db, cashier):
    gw = _gw_with_channel("TOUCHNGO")
    old, payment_gateway._gw = payment_gateway._gw, gw
    try:
        o = place(client, db, CASE_35_40)
        client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
        client.post("/api/public/payments/online", json={"table_token": token(db)})
        client.post("/api/payments/cash", headers=cashier, json={"table_id": sql(db, "select table_id from dining_table where label='T3'").scalar(),
                                                                 "cash_tendered": "50"})
        callback(client, "bill1")                                       # paid at Billplz after the cashier → needs_review
    finally:
        payment_gateway._gw = old
    item = client.get("/api/payments/review", headers=cashier).json()["open"][0]
    assert (item["channel_raw"], item["method_source"], item["method_text"]) == ("TOUCHNGO", "gateway", "E-wallet")
    pub = client.get("/api/public/payment-check/bill1").json()
    assert "channel_raw" not in pub and "method_source" not in pub and pub["method_text"] == "E-wallet"


def test_failed_earlier_attempt_does_not_decide_the_method(client, db, cashier):
    """Customer tried FPX (failed), then paid by e-wallet: record EWallet, not online banking."""
    def handler(request: httpx.Request):
        if request.url.path.endswith("/transactions"):
            return httpx.Response(200, json={"transactions": [
                {"status": "failed", "payment_channel": "MB2U0227"},
                {"status": "completed", "payment_channel": "TOUCHNGO"}]})
        return httpx.Response(200, json={"id": "bill1", "url": "https://www.billplz-sandbox.com/bills/bill1"})
    gw = BillplzGateway("https://www.billplz-sandbox.com/api", "k", KEY, "col123", "c@q.test", callback_url="x",
                        redirect_url="y", client=httpx.Client(transport=httpx.MockTransport(handler)))
    _paid(client, db, cashier, gw)
    p = sql(db, "select payload from gateway_checkout where ref='bill1'").scalar()
    assert (p["method"], p["channel_raw"]) == ("EWallet", "TOUCHNGO")


def test_no_completed_attempt_yet_means_unknown_channel(client, db, cashier):
    p = _paid(client, db, cashier, _gw_with_channel(None)) and sql(db, "select payload from gateway_checkout where ref='bill1'").scalar()
    assert p["channel_raw"] is None and p["method_source"] == "default"


# ---------------------------------------------------------------- issue #17: a sandbox page works once
def _sandbox_session(client, db, cashier, label="T3"):
    o = place(client, db, CASE_35_40, label=label)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    url = client.post("/api/public/payments/online", json={"table_token": token(db, label)}).json()["checkout_url"]
    return url.rsplit("/", 1)[1]


def test_sandbox_page_cannot_be_paid_after_a_decline(client, db, cashier):
    s = _sandbox_session(client, db, cashier)
    assert client.get(f"/api/sandbox/checkout/{s}").status_code == 200
    r = client.post(f"/api/sandbox/checkout/{s}/pay", json={"outcome": "declined"})
    assert r.json()["redirect"].endswith("/pay?failed=1")
    before = txns(db)
    again = client.post(f"/api/sandbox/checkout/{s}/pay", json={"outcome": "success"})
    assert again.status_code == 410 and "already been used" in again.json()["message"]
    assert client.get(f"/api/sandbox/checkout/{s}").status_code == 410
    assert txns(db) == before


def test_sandbox_page_pays_once(client, db, cashier):
    s = _sandbox_session(client, db, cashier)
    before = txns(db)
    assert client.post(f"/api/sandbox/checkout/{s}/pay", json={"outcome": "success"}).json()["redirect"].startswith("/r/")
    assert client.post(f"/api/sandbox/checkout/{s}/pay", json={"outcome": "success"}).status_code == 410
    assert txns(db) == before + 1
    # a sandbox page never shows up in the staff "Online payments to check" list
    assert client.get("/api/payments/review", headers=cashier).json()["open"] == []
