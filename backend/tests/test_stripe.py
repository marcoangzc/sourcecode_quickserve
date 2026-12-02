"""StripeGateway (test mode) – no network: Stripe's API is faked with httpx.MockTransport."""
import hashlib
import hmac
import json
from urllib.parse import parse_qsl

import httpx
import pytest

from app.core import clock
from app.services import payment_gateway
from app.services.payment_gateway import StripeGateway, stripe_signature_ok
from tests.conftest import sql
from tests.test_orders import place
from tests.test_payments import CASE_35_40, tid

WHSEC = "whsec_test_secret"


def sign(body: bytes, t: int | None = None, secret: str = WHSEC) -> str:
    t = int(clock.now().timestamp()) if t is None else t     # the app's (test) clock checks the timestamp
    v1 = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={v1},v0=ignored,destination=we_123"


# ---------------------------------------------------------------- signature header
def test_signature_needs_matching_v1_and_fresh_timestamp():
    body, now = b'{"id":"evt_1"}', clock.now().timestamp()
    assert stripe_signature_ok(body, sign(body), WHSEC, now)
    assert not stripe_signature_ok(body + b" ", sign(body), WHSEC, now)                 # body changed
    assert not stripe_signature_ok(body, sign(body, secret="whsec_other"), WHSEC, now)   # other secret
    assert not stripe_signature_ok(body, sign(body, t=int(now) - 301), WHSEC, now)       # too old (replay)
    v1 = sign(body).split(",")[1].split("=")[1]
    assert not stripe_signature_ok(body, f"t={int(now)},v0={v1}", WHSEC, now)           # v0 never counts
    assert stripe_signature_ok(body, f"t={int(now)},v1={'0' * 64},v1={v1}", WHSEC, now) # any v1 may match
    assert not stripe_signature_ok(body, "", WHSEC, now)


# ---------------------------------------------------------------- end-to-end with a fake Stripe
@pytest.fixture()
def stripe():
    state = {"calls": [], "sessions": {}, "expired": [], "refunds": []}

    def handler(request: httpx.Request):
        state["calls"].append(request)
        if request.method == "POST" and request.url.path == "/v1/refunds":
            form = dict(parse_qsl(request.content.decode()))
            state["refunds"].append({**form, "key": request.headers.get("idempotency-key")})
            if state.get("refuse_refunds"):
                return httpx.Response(400, json={"error": {"message": "Charge has already been refunded."}})
            return httpx.Response(200, json={"id": f"re_{len(state['refunds'])}", "object": "refund",
                                             "status": state.get("refund_status", "succeeded")})
        if request.method == "POST" and request.url.path.endswith("/expire"):
            sid = request.url.path.split("/")[-2]
            state["expired"].append(sid)
            if state["sessions"].get(sid, {}).get("status") != "open":
                return httpx.Response(400, json={"error": {"message": "Only open sessions can be expired."}})
            state["sessions"][sid]["status"] = "expired"
            return httpx.Response(200, json=state["sessions"][sid])
        if request.method == "POST":
            n = len(state["sessions"]) + 1
            sid = f"cs_test_{n}"
            form = dict(parse_qsl(request.content.decode()))
            state["sessions"][sid] = {"id": sid, "object": "checkout.session", "status": "open", "payment_status": "unpaid",
                                      "amount_total": int(form["line_items[0][price_data][unit_amount]"]),
                                      "url": f"https://checkout.stripe.com/c/pay/{sid}", "payment_intent": None}
            return httpx.Response(200, json=state["sessions"][sid])
        sid = request.url.path.rsplit("/", 1)[-1]
        if sid not in state["sessions"]:
            return httpx.Response(404, json={"error": {"message": "No such checkout.session"}})
        s = dict(state["sessions"][sid])
        if "expand[]" in request.url.params and s.get("pm_type"):
            pm = {"id": "pm_1", "type": s["pm_type"]}
            if s["pm_type"] == "card":
                pm["card"] = {"brand": "visa", "last4": "4242"}
            s["payment_intent"] = {"id": "pi_1", "payment_method": pm}
        return httpx.Response(200, json=s)

    gw = StripeGateway("https://api.stripe.com", "sk_test_123", WHSEC,
                       return_url="http://api/api/payments/stripe/return",
                       client=httpx.Client(transport=httpx.MockTransport(handler)))
    old, payment_gateway._gw = payment_gateway._gw, gw
    yield state
    payment_gateway._gw = old


def start(client, db, cashier, label="T3"):
    o = place(client, db, CASE_35_40, label=label)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    tok = sql(db, "select qr_token from dining_table where label=:l", l=label).scalar()
    r = client.post("/api/public/payments/online", json={"table_token": tok})
    assert r.status_code == 200, r.text
    return tok, r.json()["checkout_url"]


def pay(stripe, sid, pm_type="fpx", paid=True):
    stripe["sessions"][sid].update(status="complete", payment_status="paid" if paid else "unpaid", pm_type=pm_type,
                                   payment_intent=f"pi_{sid}")


def event(client, sid, stripe, kind="checkout.session.completed", t=None):
    body = json.dumps({"id": "evt_1", "object": "event", "type": kind,
                       "data": {"object": stripe["sessions"][sid]}}).encode()
    return client.post("/api/payments/gateway-webhook", content=body,
                       headers={"Content-Type": "application/json", "Stripe-Signature": sign(body, t)})


def back(client, sid, cancelled=False):
    q = f"session_id={sid}" + ("&cancelled=1" if cancelled else "")
    return client.get(f"/api/payments/stripe/return?{q}", follow_redirects=False)


def txns(db):
    return sql(db, "select count(*) from transaction").scalar()


def method_of(db, receipt_token):
    return sql(db, "select method from transaction where receipt_token=:t", t=receipt_token).scalar()


def test_create_session_sends_myr_cents_and_return_urls(client, db, cashier, stripe):
    _, url = start(client, db, cashier)
    assert url == "https://checkout.stripe.com/c/pay/cs_test_1"
    req = stripe["calls"][0]
    form = dict(parse_qsl(req.content.decode()))
    assert req.url.path == "/v1/checkout/sessions" and req.headers["authorization"].startswith("Basic ")
    assert form["mode"] == "payment" and form["line_items[0][price_data][currency]"] == "myr"
    assert form["line_items[0][price_data][unit_amount]"] == "4130" and form["line_items[0][quantity]"] == "1"
    assert form["success_url"] == "http://api/api/payments/stripe/return?session_id={CHECKOUT_SESSION_ID}"
    assert form["cancel_url"].endswith("{CHECKOUT_SESSION_ID}&cancelled=1") and form["metadata[table]"] == "T3"
    assert sql(db, "select gateway, status from gateway_checkout where ref='cs_test_1'").first() == ("stripe", "open")


def test_paid_event_records_once_with_the_method_used(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "fpx")
    before = txns(db)
    r = event(client, "cs_test_1", stripe)
    assert r.status_code == 200 and r.json()["recorded"] is True
    rt = r.json()["receipt_token"]
    assert method_of(db, rt) == "OnlineBanking"
    assert event(client, "cs_test_1", stripe).json()["receipt_token"] == rt          # Stripe retries: no second payment
    assert txns(db) == before + 1
    red = back(client, "cs_test_1")
    assert red.status_code == 303 and red.headers["location"].endswith(f"/r/{rt}")


@pytest.mark.parametrize("pm_type, method", [("card", "Card"), ("grabpay", "EWallet")])
def test_card_and_grabpay_methods(client, db, cashier, stripe, pm_type, method):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", pm_type)
    assert method_of(db, event(client, "cs_test_1", stripe).json()["receipt_token"]) == method


def test_return_before_event_records_the_payment(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "card")
    red = back(client, "cs_test_1")
    rt = sql(db, "select receipt_token from gateway_checkout where ref='cs_test_1'").scalar()
    assert rt and red.headers["location"].endswith(f"/r/{rt}")
    assert event(client, "cs_test_1", stripe).json()["receipt_token"] == rt and txns(db) == 1


def test_cancel_sends_customer_back_to_the_bill(client, db, cashier, stripe):
    tok, _ = start(client, db, cashier)
    red = back(client, "cs_test_1", cancelled=True)                  # session still open: left Stripe's page
    assert red.headers["location"].endswith(f"/t/{tok}/pay?failed=1") and txns(db) == 0
    assert sql(db, "select status from gateway_checkout where ref='cs_test_1'").scalar() == "failed"


def test_delayed_payment_waits_on_payment_check(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "fpx", paid=False)                       # complete, still processing
    assert event(client, "cs_test_1", stripe).json() == {"recorded": False}   # completed but unpaid: wait
    assert back(client, "cs_test_1").headers["location"].endswith("/payment-check/cs_test_1")
    assert client.get("/api/public/payment-check/cs_test_1").json()["status"] == "open"
    stripe["sessions"]["cs_test_1"]["payment_status"] = "paid"
    c = client.get("/api/public/payment-check/cs_test_1").json()      # asks Stripe: now paid
    assert c["status"] == "paid" and c["receipt_token"] and txns(db) == 1
    assert event(client, "cs_test_1", stripe, "checkout.session.async_payment_succeeded").json()["receipt_token"] == c["receipt_token"]


def test_async_failure_and_expiry_mark_failed(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "fpx", paid=False)
    assert event(client, "cs_test_1", stripe, "checkout.session.async_payment_failed").status_code == 200
    assert sql(db, "select status from gateway_checkout where ref='cs_test_1'").scalar() == "failed" and txns(db) == 0


def test_forged_or_stale_event_changes_nothing(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1")
    body = json.dumps({"type": "checkout.session.completed", "data": {"object": stripe["sessions"]["cs_test_1"]}}).encode()
    r = client.post("/api/payments/gateway-webhook", content=body, headers={"Stripe-Signature": f"t={int(clock.now().timestamp())},v1={'0' * 64}"})
    assert r.status_code == 403 and txns(db) == 0
    assert event(client, "cs_test_1", stripe, t=int(clock.now().timestamp()) - 600).status_code == 403 and txns(db) == 0


def test_other_events_are_acknowledged_only(client, db, cashier, stripe):
    body = json.dumps({"type": "payment_intent.created", "data": {"object": {"object": "payment_intent", "id": "pi_1"}}}).encode()
    r = client.post("/api/payments/gateway-webhook", content=body, headers={"Stripe-Signature": sign(body)})
    assert r.status_code == 200 and r.json() == {"recorded": False}


def test_return_with_unknown_or_bad_session_changes_nothing(client, db, cashier, stripe):
    start(client, db, cashier)
    assert back(client, "cs_test_nope").headers["location"].endswith("/")
    assert back(client, "../etc").headers["location"].endswith("/") and txns(db) == 0


def test_paid_after_cashier_took_cash_needs_review(client, db, cashier, stripe):
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    pay(stripe, "cs_test_1", "card")
    r = event(client, "cs_test_1", stripe)
    assert r.json()["status"] == "needs_review" and txns(db) == 1
    assert back(client, "cs_test_1").headers["location"].endswith("/payment-check/cs_test_1")


def test_wrong_amount_needs_review(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "card")
    stripe["sessions"]["cs_test_1"]["amount_total"] = 100
    assert event(client, "cs_test_1", stripe).json()["status"] == "needs_review"


def test_gateway_info_and_missing_keys(monkeypatch):
    from app.core.config import get_config
    c = get_config()
    monkeypatch.setattr(c, "payment_gateway", "stripe")
    monkeypatch.setattr(c, "stripe_secret_key", "sk_test_abc")
    assert payment_gateway.gateway_info()["name"] == "sandbox"          # webhook secret missing: not used yet
    monkeypatch.setattr(c, "stripe_webhook_secret", "whsec_abc")
    assert payment_gateway.gateway_info() == {"name": "stripe", "test_mode": True}
    monkeypatch.setattr(c, "stripe_secret_key", "sk_live_abc")
    assert payment_gateway.gateway_info() == {"name": "stripe", "test_mode": False}
    with pytest.raises(RuntimeError):
        StripeGateway("https://api.stripe.com", "", "", return_url="x")


def test_half_configured_stripe_falls_back_to_the_sandbox(monkeypatch, client, db, cashier):
    """PAYMENT_GATEWAY=stripe before the keys are added must not break online payments."""
    from app.core.config import get_config
    c = get_config()
    monkeypatch.setattr(c, "payment_gateway", "stripe")
    monkeypatch.setattr(c, "stripe_secret_key", "")
    old, payment_gateway._gw = payment_gateway._gw, None
    try:
        assert payment_gateway.get_gateway().name == "sandbox"
        _, url = start(client, db, cashier)
        assert "/sandbox/checkout/" in url
    finally:
        payment_gateway._gw = old


# ---------------------------------------------------------------- two payment pages for one table
def second_page(client, db, tok):
    r = client.post("/api/public/payments/online", json={"table_token": tok})     # another diner, same table
    assert r.status_code == 200, r.text
    return r.json()["checkout_url"]


def status(db, ref):
    return sql(db, "select status from gateway_checkout where ref=:r", r=ref).scalar()


def test_paying_one_page_closes_the_other_diners_page(client, db, cashier, stripe):
    tok, _ = start(client, db, cashier)
    second_page(client, db, tok)                                       # cs_test_2
    pay(stripe, "cs_test_1", "card")
    assert event(client, "cs_test_1", stripe).json()["recorded"] is True
    assert stripe["expired"] == ["cs_test_2"] and stripe["sessions"]["cs_test_2"]["status"] == "expired"
    assert status(db, "cs_test_2") == "failed" and status(db, "cs_test_1") == "paid"
    assert event(client, "cs_test_2", stripe, "checkout.session.expired").status_code == 200   # Stripe's notice: no change
    assert status(db, "cs_test_2") == "failed" and txns(db) == 1


def test_counter_payment_closes_an_open_online_page(client, db, cashier, stripe):
    start(client, db, cashier)
    r = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    assert r.status_code == 200, r.text
    assert stripe["expired"] == ["cs_test_1"] and status(db, "cs_test_1") == "failed"


def test_closed_page_tells_the_customer_the_table_was_paid(client, db, cashier, stripe):
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    r = client.get("/api/public/payment-check/cs_test_1")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "closed" and body["table_label"] == "T3" and body["receipt_token"] is None
    assert "note" not in body                                         # staff notes stay private


def test_expiry_notice_arriving_first_still_marks_the_page_closed(client, db, cashier, stripe, monkeypatch):
    """Live run: Stripe's checkout.session.expired webhook landed while the backend was still closing the page."""
    start(client, db, cashier)
    real = payment_gateway._gw.expire

    def expire_then_notice(ref):
        ok = real(ref)
        sql(db, "update gateway_checkout set status='failed', updated_at=now() where ref=:r", r=ref)
        db.commit()
        return ok
    monkeypatch.setattr(payment_gateway._gw, "expire", expire_then_notice)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    assert client.get("/api/public/payment-check/cs_test_1").json()["status"] == "closed"


def test_declined_page_is_still_not_found(client, db, cashier, stripe):
    start(client, db, cashier)
    event(client, "cs_test_1", stripe, "checkout.session.expired")    # expired on its own, table not paid
    assert client.get("/api/public/payment-check/cs_test_1").status_code == 404


def test_page_paid_at_the_same_moment_still_needs_review(client, db, cashier, stripe):
    tok, _ = start(client, db, cashier)
    second_page(client, db, tok)
    pay(stripe, "cs_test_1", "card")
    pay(stripe, "cs_test_2", "card")                                   # both paid before either was recorded
    event(client, "cs_test_1", stripe)
    assert stripe["expired"] == ["cs_test_2"] and status(db, "cs_test_2") == "open"   # Stripe refused: already paid
    assert event(client, "cs_test_2", stripe).json()["status"] == "needs_review" and txns(db) == 1


def test_closing_problems_never_fail_the_payment(client, db, cashier, stripe, monkeypatch):
    tok, _ = start(client, db, cashier)
    second_page(client, db, tok)
    def boom(ref):
        raise RuntimeError("network down")
    monkeypatch.setattr(payment_gateway._gw, "expire", boom)
    pay(stripe, "cs_test_1", "card")
    assert event(client, "cs_test_1", stripe).json()["recorded"] is True and status(db, "cs_test_2") == "open"


# ---------------------------------------------------------------- refunds through Stripe (D61)
OWNER = {"owner_login_id": "meiling", "owner_password": "Demo@1234"}


def paid_online(client, db, cashier, stripe):
    start(client, db, cashier)
    pay(stripe, "cs_test_1", "card")
    rt = event(client, "cs_test_1", stripe).json()["receipt_token"]
    return sql(db, "select txn_id from transaction where receipt_token=:t", t=rt).scalar()


def test_owner_refund_goes_back_through_stripe(client, db, cashier, owner, stripe):
    txn = paid_online(client, db, cashier, stripe)
    r = client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "10.00", "reason": "Cold dish"})
    assert r.status_code == 200, r.text
    g = r.json()["gateway_refund"]
    assert g["gateway"] == "stripe" and g["status"] == "succeeded" and g["id"] == "re_1"
    assert stripe["refunds"][0]["payment_intent"] == "pi_cs_test_1" and stripe["refunds"][0]["amount"] == "1000"
    assert stripe["refunds"][0]["key"] == "quickserve-refund-cs_test_1-1"
    client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "5.00", "reason": "Late"})
    assert stripe["refunds"][1]["key"] == "quickserve-refund-cs_test_1-2"           # each refund its own key
    assert sql(db, "select jsonb_array_length(payload->'refunds') from gateway_checkout where ref='cs_test_1'").scalar() == 2
    assert sql(db, "select refund_amount from transaction where txn_id=:t", t=txn).scalar() == 15


def test_refused_refund_records_nothing(client, db, cashier, owner, stripe):
    txn = paid_online(client, db, cashier, stripe)
    stripe["refuse_refunds"] = True
    r = client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "10.00", "reason": "Cold dish"})
    assert r.status_code == 409 and "Stripe refused the refund" in r.json()["message"]
    assert sql(db, "select status, refund_amount from transaction where txn_id=:t", t=txn).first() == ("Paid", 0)


def test_pending_refund_is_reported_as_started(client, db, cashier, owner, stripe):
    txn = paid_online(client, db, cashier, stripe)
    stripe["refund_status"] = "pending"
    g = client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "1.00", "reason": "x"}).json()["gateway_refund"]
    assert g["status"] == "pending" and "started" in g["message"]


def test_void_of_online_payment_refunds_it_in_full(client, db, cashier, stripe):
    txn = paid_online(client, db, cashier, stripe)
    r = client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": "Wrong table", **OWNER})
    assert r.status_code == 200, r.text
    assert r.json()["gateway_refund"]["status"] == "succeeded" and stripe["refunds"][0]["amount"] == "4130"


def test_void_is_refused_when_stripe_refuses_the_refund(client, db, cashier, stripe):
    txn = paid_online(client, db, cashier, stripe)
    stripe["refuse_refunds"] = True
    r = client.post(f"/api/transactions/{txn}/void", headers=cashier, json={"reason": "Wrong table", **OWNER})
    assert r.status_code == 409 and "not voided" in r.json()["message"]
    assert sql(db, "select status from transaction where txn_id=:t", t=txn).scalar() == "Paid"
    assert sql(db, "select count(*) from orders where txn_id=:t", t=txn).scalar() == 1     # orders still paid


def test_counter_payment_refund_does_not_touch_stripe(client, db, cashier, owner, stripe):
    from tests.test_orders import place as place_order
    o = place_order(client, db, CASE_35_40)
    client.post(f"/api/orders/{o['order_id']}/confirm", headers=cashier)
    rt = client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"}).json()["receipt_token"]
    txn = sql(db, "select txn_id from transaction where receipt_token=:t", t=rt).scalar()
    r = client.post(f"/api/transactions/{txn}/refund", headers=owner, json={"amount": "1.00", "reason": "x"})
    assert r.json()["gateway_refund"] is None and stripe["refunds"] == []


def test_payment_needing_review_can_be_refunded_in_one_step(client, db, cashier, stripe):
    start(client, db, cashier)
    client.post("/api/payments/cash", headers=cashier, json={"table_id": tid(db, "T3"), "cash_tendered": "50"})
    pay(stripe, "cs_test_1", "card")
    assert event(client, "cs_test_1", stripe).json()["status"] == "needs_review"
    r = client.post("/api/payments/review/cs_test_1/refund", headers=cashier)
    assert r.status_code == 200, r.text
    assert stripe["refunds"][0]["amount"] == "4130" and stripe["refunds"][0]["reason"] == "duplicate"
    row = sql(db, "select status, resolution from gateway_checkout where ref='cs_test_1'").first()
    assert row[0] == "resolved" and row[1].startswith("Refunded RM41.30 through Stripe (re_1)")
    assert client.post("/api/payments/review/cs_test_1/refund", headers=cashier).status_code == 409   # only once


PHONE_A, PHONE_B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


def test_payment_left_off_the_bill_shows_in_that_phones_records(client, db, cashier, stripe):
    """Two phones pay at the same moment: the second payment needs a refund. The phone that made it keeps the
    record (reference, card) in My records; the other phone does not see it."""
    tok, _ = start(client, db, cashier)
    r = client.post("/api/public/payments/online", json={"table_token": tok}, headers={"X-Device-Id": PHONE_B})
    assert r.status_code == 200
    pay(stripe, "cs_test_1", "grabpay")
    pay(stripe, "cs_test_2", "card")                                   # phone B, at the same moment
    event(client, "cs_test_1", stripe)
    assert event(client, "cs_test_2", stripe).json()["status"] == "needs_review"
    mine = client.get("/api/public/my-orders", headers={"X-Device-Id": PHONE_B}).json()["payments"]
    assert [(p["ref"], p["status"], p["paid_with"], p["table_label"]) for p in mine] == \
        [("cs_test_2", "needs_review", "Visa ending 4242", "T3")]
    assert client.get("/api/public/my-orders", headers={"X-Device-Id": PHONE_A}).json()["payments"] == []
    staff = client.get("/api/payments/review", headers=cashier).json()["open"]
    assert staff[0]["paid_with"] == "Visa ending 4242"
    client.post("/api/payments/review/cs_test_2/refund", headers=cashier)
    mine = client.get("/api/public/my-orders", headers={"X-Device-Id": PHONE_B}).json()["payments"]
    assert mine[0]["status"] == "resolved" and mine[0]["resolved_at"]
    assert client.get("/api/public/payment-check/cs_test_2").json()["paid_with"] == "Visa ending 4242"


def test_wallet_payment_label(client, db, cashier, stripe):
    tok, _ = start(client, db, cashier)
    pay(stripe, "cs_test_1", "grabpay")
    event(client, "cs_test_1", stripe)
    assert sql(db, "select payload->>'paid_with' from gateway_checkout where ref='cs_test_1'").scalar() == "GrabPay"
