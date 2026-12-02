"""PaymentGateway interface (SYSTEM_CONTEXT 3.1: the gateway is not chosen yet).

The code only talks to `get_gateway()`. Today it returns SandboxGateway, a built-in
test gateway: its checkout page is /sandbox/checkout/<session> in the React app and it
"calls back" our webhook with an HMAC-signed body, exactly like a real gateway would.
To use a real gateway (e.g. Stripe, Billplz, iPay88 sandbox), write one class with the
same two methods and return it from get_gateway(). Card and e-wallet details never
reach our server (NFR-11).
"""
import hashlib
import hmac
import json
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qsl

import httpx
import jwt

from app.core import clock
from app.core.config import get_config


class GatewayRefused(Exception):
    """The gateway refused a refund (message from the gateway, for staff)."""


@dataclass(frozen=True)
class Checkout:
    url: str                    # where to send the customer
    ref: str | None = None      # the gateway's own id (bill id); None = everything is inside the url (sandbox)


# How the customer actually paid an online bill. Stored in transaction.method (03_online_banking.sql).
ONLINE_METHODS = ("Card", "EWallet", "OnlineBanking")


# Billplz's documented payment_channel values (API "Get transaction index", checked 2026-11-29) → our method.
BILLPLZ_CHANNELS = {
    "FPX": "OnlineBanking", "FPXB2B1": "OnlineBanking",                         # FPX online banking (B2C, B2B)
    "TOUCHNGO": "EWallet", "BOOST": "EWallet", "RAZERPAYWALLET": "EWallet",
    "TWOCTWOPWALLET": "EWallet", "ISUPAYPAL": "EWallet",                         # e-wallets (PayPal counted here)
    "AMEXMBB": "Card", "EBPGMBB": "Card", "MPGS": "Card", "OCBC": "Card", "BANKISLAM": "Card",
    "SECUREACCEPTANCE": "Card", "SENANGPAY": "Card", "TWOCTWOP": "Card", "TWOCTWOPIPP": "Card",   # card acquirers
}
# Stripe payment_method.type values (lower case in Stripe; upper-cased here) that the name rules below miss.
STRIPE_TYPES = {"LINK": "Card", "ALIPAY": "EWallet", "WECHATPAY": "EWallet", "GRABPAY": "EWallet"}


def channel_to_method(channel: str | None) -> str | None:
    """Billplz payment channel or Stripe payment method type (card, fpx, grabpay …) → Card / EWallet / OnlineBanking. Documented codes first; then a best guess by
    name for codes Billplz adds later (FPX bank codes are 4 letters + 4 digits, e.g. MB2U0227).
    Unknown (e.g. BILLPLZ, PAYDEE) → None, and the caller keeps the customer's choice (or Card)."""
    c = re.sub(r"[^A-Z0-9]", "", (channel or "").upper())
    if not c:
        return None
    if c in BILLPLZ_CHANNELS or c in STRIPE_TYPES:
        return BILLPLZ_CHANNELS.get(c) or STRIPE_TYPES[c]
    if "FPX" in c or re.fullmatch(r"[A-Z0-9]{4}\d{4}", c):
        return "OnlineBanking"
    if any(k in c for k in ("TNG", "TOUCHNGO", "BOOST", "GRAB", "SHOPEE", "WALLET", "MCASH", "SETEL")):
        return "EWallet"
    if any(k in c for k in ("CARD", "VISA", "MASTER", "AMEX", "CREDIT", "DEBIT", "2C2P", "TWOCTWOP")):
        return "Card"
    return None


def billplz_mobile(phone: str | None) -> str | None:
    """Our member numbers are 01XXXXXXXX; Billplz wants the country code (60…) and rejects other formats."""
    d = re.sub(r"\D", "", phone or "")
    return "6" + d if re.fullmatch(r"01\d{8,9}", d) else None


log = logging.getLogger(__name__)


def active_gateway_name() -> str:
    """PAYMENT_GATEWAY, but only when its keys are all set: a half-configured real gateway falls back to the
    built-in sandbox (logged) instead of breaking every online payment, e.g. while keys are still being added."""
    c = get_config()
    need = {"billplz": (c.billplz_api_key, c.billplz_x_signature_key, c.billplz_collection_id),
            "stripe": (c.stripe_secret_key, c.stripe_webhook_secret)}.get(c.payment_gateway)
    if need is None:
        return "sandbox"
    if not all(need):
        log.warning("PAYMENT_GATEWAY=%s but its keys are not all set: using the built-in sandbox gateway.",
                    c.payment_gateway)
        return "sandbox"
    return c.payment_gateway


def gateway_info() -> dict:
    """For the customer's Pay page (GET /api/public/bill): which gateway, and whether it is a test one."""
    c = get_config()
    name = active_gateway_name()
    test = {"sandbox": True, "billplz": "sandbox" in c.billplz_base_url.lower(),
            "stripe": not c.stripe_secret_key.startswith("sk_live_")}[name]
    return {"name": name, "test_mode": test}


class PaymentGateway:
    name = "base"

    def paid_channel(self, ref: str) -> str | None:
        """The gateway's own code for how the customer paid this bill (e.g. an FPX bank code, TOUCHNGO), if known.
        Mapped to Card / EWallet / OnlineBanking by channel_to_method; the raw code is kept for audit."""
        return None

    def paid_info(self, ref: str) -> tuple[str | None, str | None]:
        """(raw channel, what the customer will recognise, e.g. "Visa ending 4242"). The second part lets staff and
        the customer match a payment without reading the long reference; None when the gateway does not say."""
        return self.paid_channel(ref), None

    def create_checkout(self, payload: dict) -> Checkout:
        """Start a payment; return where to send the customer (and the gateway's id for it)."""
        raise NotImplementedError

    can_refund = False                  # True: refund() sends money back through the gateway's API

    def refund(self, ref: str, amount_cents: int, key: str, reason: str | None = None) -> dict:
        """Send money back to the customer for the paid checkout `ref`: {"id", "status"} (status as the gateway
        reports it, e.g. succeeded or pending). Raises GatewayRefused when the gateway refuses. `key` makes a
        retry of the same refund safe (it is not paid out twice)."""
        raise GatewayRefused("This payment gateway has no refund API. Refund it in the gateway's dashboard.")

    def expire(self, ref: str) -> bool:
        """Close a checkout nobody has paid yet, so it can't be paid any more (the table was paid another way).
        True when the gateway closed it; False when it could not (e.g. it was paid a moment ago)."""
        return False

    def lookup(self, ref: str) -> dict | None:
        """Ask the gateway itself (our own API call, so trusted without a signature) whether this bill is paid.
        → a 'payment.succeeded' event, or None when not paid (yet) or unknown. Used when the callback is late."""
        return None

    def verify_webhook(self, body: bytes, signature: str) -> dict | None:
        """Check the gateway's signature; return the event or None if it is not genuine.
        Event: {"type": "payment.succeeded" | "payment.failed", "session": {...}}  (sandbox)
            or {"type": ..., "ref": <bill id>, "amount_cents": int}               (real gateways:
               payment_service looks the session up in gateway_checkout)."""
        raise NotImplementedError


class SandboxGateway(PaymentGateway):
    SESSION_MINUTES = 30
    can_refund = True

    def refund(self, ref: str, amount_cents: int, key: str, reason: str | None = None) -> dict:
        """The test gateway has no real money: a refund always succeeds at once."""
        return {"id": "sbx_re_" + hashlib.sha256(key.encode()).hexdigest()[:16], "status": "succeeded"}

    def _key(self) -> str:
        return get_config().gateway_webhook_secret + ":sandbox-session"

    name = "sandbox"

    def create_checkout(self, payload: dict) -> Checkout:
        exp = clock.now() + timedelta(minutes=self.SESSION_MINUTES)
        # jti: every checkout page is unique, even for the same bill in the same second (a page works once, #17)
        session = jwt.encode({**payload, "exp": int(exp.timestamp()), "jti": secrets.token_hex(8)}, self._key(), algorithm="HS256")
        return Checkout(f"{get_config().public_app_url.rstrip('/')}/sandbox/checkout/{session}")

    def read_session(self, session: str) -> dict | None:
        try:
            p = jwt.decode(session, self._key(), algorithms=["HS256"], options={"verify_exp": False})
        except jwt.PyJWTError:
            return None
        return p if p["exp"] >= clock.now().timestamp() else None

    @staticmethod
    def sign(body: bytes) -> str:
        return hmac.new(get_config().gateway_webhook_secret.encode(), body, hashlib.sha256).hexdigest()

    def event(self, session: dict, outcome: str) -> tuple[bytes, str]:
        """What the sandbox 'gateway' posts to our webhook after the test card is used."""
        body = json.dumps({"type": "payment.succeeded" if outcome == "success" else "payment.failed",
                           "session": session}, separators=(",", ":")).encode()
        return body, self.sign(body)

    def verify_webhook(self, body: bytes, signature: str) -> dict | None:
        if not signature or not hmac.compare_digest(self.sign(body), signature):
            return None
        return json.loads(body)


# ---------------------------------------------------------------- Billplz (sandbox for the FYP demo)
# Flow: create a bill (POST /v3/bills) → customer pays on Billplz's page (card, FPX, Touch 'n Go …)
#   → Billplz POSTs the callback (form-encoded, with x_signature) to our webhook URL
#   → Billplz redirects the customer's browser to redirect_url with billplz[...] query params (also signed).
# Both are verified with the X Signature key. Card / e-wallet details never reach our server (NFR-11).
#
# Checked against the Billplz API docs (support.billplz.com/api) on 2026-11-29: create-bill fields and
# response (id, url), callback and redirect fields, the X Signature rule (tests use the docs' worked
# examples) and the transaction index (payment_channel).

def x_signature_source(data: dict, prefix: str = "") -> str:
    """Billplz X Signature source string: drop x_signature, sort keys case-insensitively (a key that is
    a prefix of another comes AFTER it, e.g. paid_amount, paid_at, paid), join key+value with no separator,
    join the pieces with '|'. Nested dicts (redirect: billplz[id] …) are flattened with their parent key as
    prefix: billplzid…, billplzpaid…"""
    import functools

    def cmp(a: str, b: str) -> int:
        n = min(len(a), len(b))
        x, y = a[:n].lower(), b[:n].lower()
        if x != y:
            return -1 if x < y else 1
        return len(b) - len(a)          # longer key first when one is a prefix of the other

    parts = []
    for k in sorted((k for k in data if k != "x_signature"), key=functools.cmp_to_key(cmp)):
        v = data[k]
        if isinstance(v, dict):
            parts.append(x_signature_source(v, prefix + k))
        else:
            parts.append(f"{prefix}{k}{'' if v is None else v}")
    return "|".join(p for p in parts if p != "")


def x_signature(data: dict, key: str) -> str:
    return hmac.new(key.encode(), x_signature_source(data).encode(), hashlib.sha256).hexdigest()


def nest_brackets(pairs: list[tuple[str, str]]) -> dict:
    """billplz[id]=…&billplz[paid]=… → {"billplz": {"id": …, "paid": …}} (redirect query string)."""
    out: dict = {}
    for k, v in pairs:
        if "[" in k and k.endswith("]"):
            outer, inner = k[:-1].split("[", 1)
            out.setdefault(outer, {})[inner] = v
        else:
            out[k] = v
    return out


class BillplzGateway(PaymentGateway):
    name = "billplz"

    def __init__(self, base_url: str, api_key: str, x_signature_key: str, collection_id: str,
                 payer_email: str, callback_url: str, redirect_url: str, client: httpx.Client | None = None):
        if not (api_key and x_signature_key and collection_id):
            raise RuntimeError("Billplz is selected but BILLPLZ_API_KEY, BILLPLZ_X_SIGNATURE_KEY or "
                               "BILLPLZ_COLLECTION_ID is not set.")
        self.base_url, self.api_key, self.key = base_url.rstrip("/"), api_key, x_signature_key
        self.collection_id, self.payer_email = collection_id, payer_email
        self.callback_url, self.redirect_url = callback_url, redirect_url
        self.http = client or httpx.Client(timeout=15)

    @staticmethod
    def cents(amount) -> int:
        return int((Decimal(str(amount)) * 100).to_integral_value())

    def create_checkout(self, payload: dict) -> Checkout:
        orders = ", ".join(f"#{o}" for o in payload.get("orders", []))
        form = {
            "collection_id": self.collection_id,
            "email": self.payer_email,                       # Billplz needs email or mobile; we don't ask for an email
            "name": f"Table {payload['label']}",
            "amount": str(self.cents(payload["amount"])),    # in cents
            "description": f"QuickServe {payload['label']} · orders {orders}"[:200],
            "callback_url": self.callback_url,
            "redirect_url": self.redirect_url,
            "deliver": "false",                              # no Billplz email/SMS to the payer
            "reference_1_label": "Table", "reference_1": str(payload["label"])[:120],
        }
        mobile = billplz_mobile(payload.get("phone"))
        if mobile:
            form["mobile"] = mobile
        r = self.http.post(f"{self.base_url}/v3/bills", data=form, auth=(self.api_key, ""))
        if r.status_code >= 400:
            raise RuntimeError(f"Billplz create bill failed ({r.status_code}): {r.text[:200]}")
        bill = r.json()
        return Checkout(url=bill["url"], ref=bill["id"])

    def paid_channel(self, ref: str) -> str | None:
        """GET /v3/bills/{id}/transactions?status=completed → {"transactions": [{"status", "payment_channel"}…]};
        the completed transaction's payment_channel (raw)."""
        try:
            r = self.http.get(f"{self.base_url}/v3/bills/{ref}/transactions", params={"status": "completed"},
                              auth=(self.api_key, ""))
            if r.status_code >= 400:
                return None
            tx = r.json().get("transactions") or []
        except (httpx.HTTPError, ValueError, AttributeError):
            return None                                   # never let this block recording the payment
        # Only a completed attempt says how the customer paid; a failed earlier try (e.g. FPX, then card) must not.
        done = [t for t in tx if str(t.get("status", "")).lower() in ("completed", "paid", "success")]
        ch = done[-1].get("payment_channel") if done else None
        return str(ch)[:60] if ch else None

    def get_bill(self, ref: str) -> dict:
        r = self.http.get(f"{self.base_url}/v3/bills/{ref}", auth=(self.api_key, ""))
        r.raise_for_status()
        return r.json()

    def expire(self, ref: str) -> bool:
        """DELETE /v3/bills/{id}: only a due (unpaid) bill can be deleted; Billplz refuses a paid one."""
        try:
            return self.http.delete(f"{self.base_url}/v3/bills/{ref}", auth=(self.api_key, "")).status_code < 400
        except httpx.HTTPError:
            return False

    def lookup(self, ref: str) -> dict | None:
        bill = self.get_bill(ref)
        if str(bill.get("paid", "")).lower() != "true":
            return None
        return self._event({k: bill.get(k) for k in ("id", "paid", "paid_amount", "amount")})

    def _event(self, d: dict) -> dict:
        paid = str(d.get("paid", "")).lower() == "true"
        # paid_amount can be 0 on a paid bill (Billplz's own example shows it), so fall back to amount.
        amount = next((v for v in (d.get("paid_amount"), d.get("amount")) if str(v or "").strip() not in ("", "0")), None)
        return {"type": "payment.succeeded" if paid else "payment.failed", "ref": d.get("id"),
                "amount_cents": int(amount) if amount is not None else None}

    def verify_webhook(self, body: bytes, signature: str) -> dict | None:
        """Callback: form-encoded POST; the signature is the x_signature field, not a header."""
        d = dict(parse_qsl(body.decode(), keep_blank_values=True))
        sig = d.get("x_signature", "")
        if not sig or not hmac.compare_digest(x_signature(d, self.key), sig):
            return None
        return self._event(d)

    def verify_redirect(self, query_pairs: list[tuple[str, str]]) -> dict | None:
        """Redirect: GET ?billplz[id]=…&billplz[paid]=…&billplz[paid_at]=…&billplz[x_signature]=…"""
        d = nest_brackets(query_pairs).get("billplz") or {}
        sig = d.get("x_signature", "")
        if not sig or not hmac.compare_digest(x_signature({"billplz": d}, self.key), sig):
            return None
        return self._event(d)


# ---------------------------------------------------------------- Stripe Checkout (test mode for the FYP demo)
# Flow (docs.stripe.com, checked 2026-11-29): create a Checkout Session (POST /v1/checkout/sessions, one MYR
# line item; FPX, GrabPay and cards are offered by Stripe when enabled in the Dashboard) → the customer pays on
# Stripe's page → Stripe POSTs the event (JSON, signed in the Stripe-Signature header) to our webhook and sends
# the browser to success_url / cancel_url with the session id. The return carries no signature, so the
# backend retrieves the session from Stripe with the secret key. Card / e-wallet details never reach us.
STRIPE_TOLERANCE_SECONDS = 300          # the Stripe libraries' default for the signed timestamp


def stripe_signature_ok(body: bytes, header: str, secret: str, now: float) -> bool:
    """Stripe-Signature: t=…,v1=…[,v1=…][,v0=…,…]. HMAC-SHA256(secret, f"{t}.{body}") must equal one v1 entry,
    and t must be within the tolerance. Other entries (v0, debug metadata) are ignored."""
    t, sigs = None, []
    for part in (header or "").split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            t = v
        elif k == "v1":
            sigs.append(v)
    if not (t and t.isdigit() and sigs and secret):
        return False
    expected = hmac.new(secret.encode(), t.encode() + b"." + body, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs) and abs(now - int(t)) <= STRIPE_TOLERANCE_SECONDS


class StripeGateway(PaymentGateway):
    name = "stripe"
    PAID_EVENTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded")
    FAILED_EVENTS = ("checkout.session.async_payment_failed", "checkout.session.expired")

    def __init__(self, base_url: str, secret_key: str, webhook_secret: str, return_url: str,
                 client: httpx.Client | None = None):
        if not (secret_key and webhook_secret):
            raise RuntimeError("Stripe is selected but STRIPE_SECRET_KEY or STRIPE_WEBHOOK_SECRET is not set.")
        self.base_url, self.key, self.webhook_secret = base_url.rstrip("/"), secret_key, webhook_secret
        self.return_url = return_url
        self.http = client or httpx.Client(timeout=15)

    def _get_session(self, ref: str, expand: bool = False) -> dict:
        params = [("expand[]", "payment_intent.payment_method")] if expand else []
        r = self.http.get(f"{self.base_url}/v1/checkout/sessions/{ref}", params=params, auth=(self.key, ""))
        r.raise_for_status()
        return r.json()

    def create_checkout(self, payload: dict) -> Checkout:
        orders = ", ".join(f"#{o}" for o in payload.get("orders", []))
        back = f"{self.return_url}?session_id={{CHECKOUT_SESSION_ID}}"     # Stripe fills in the session id
        form = {
            "mode": "payment",
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": "myr",
            "line_items[0][price_data][unit_amount]": str(BillplzGateway.cents(payload["amount"])),
            "line_items[0][price_data][product_data][name]": f"QuickServe table {payload['label']}",
            "line_items[0][price_data][product_data][description]": f"Orders {orders}"[:200] if orders else "Bill",
            "success_url": back,
            "cancel_url": back + "&cancelled=1",
            "client_reference_id": str(payload["label"])[:200],
            "metadata[table]": str(payload["label"]),
        }
        r = self.http.post(f"{self.base_url}/v1/checkout/sessions", data=form, auth=(self.key, ""))
        if r.status_code >= 400:
            raise RuntimeError(f"Stripe create session failed ({r.status_code}): {r.text[:200]}")
        s = r.json()
        return Checkout(url=s["url"], ref=s["id"])

    @staticmethod
    def _session_event(s: dict) -> dict:
        """A Checkout Session → our event. paid → succeeded; expired → failed; complete but unpaid → pending
        (a delayed method is still processing); open → still on Stripe's page (or left it)."""
        if s.get("payment_status") == "paid":
            kind = "payment.succeeded"
        elif s.get("status") == "expired":
            kind = "payment.failed"
        elif s.get("status") == "complete":
            kind = "payment.pending"
        else:
            kind = "payment.open"
        return {"type": kind, "ref": s.get("id"), "amount_cents": s.get("amount_total")}

    def verify_webhook(self, body: bytes, signature: str) -> dict | None:
        if not stripe_signature_ok(body, signature, self.webhook_secret, clock.now().timestamp()):
            return None
        evt = json.loads(body)
        obj = (evt.get("data") or {}).get("object") or {}
        if obj.get("object") != "checkout.session":
            return {"type": "ignored"}                    # other events: acknowledge, change nothing
        e = self._session_event(obj)
        if evt.get("type") in self.FAILED_EVENTS:
            e["type"] = "payment.failed"
        elif evt.get("type") not in self.PAID_EVENTS or e["type"] != "payment.succeeded":
            e["type"] = "ignored"                         # e.g. completed but FPX/… still processing
        return e

    def verify_redirect(self, query_pairs: list[tuple[str, str]]) -> dict | None:
        """success_url / cancel_url: ?session_id=cs_…[&cancelled=1]. Unsigned, so ask Stripe for the session."""
        q = dict(query_pairs)
        sid = q.get("session_id", "")
        if not sid.startswith("cs_"):
            return None
        try:
            e = self._session_event(self._get_session(sid))
        except (httpx.HTTPError, ValueError):
            return None
        if e["type"] == "payment.open":                   # back from Stripe's page without paying
            e["type"] = "payment.failed"
        return e

    can_refund = True

    def refund(self, ref: str, amount_cents: int, key: str, reason: str | None = None) -> dict:
        """POST /v1/refunds with the session's PaymentIntent (docs.stripe.com/api/refunds/create). The
        Idempotency-Key header makes a retried refund safe. Card, GrabPay and FPX refunds may stay pending."""
        try:
            pi = self._get_session(ref).get("payment_intent")
            pi = pi.get("id") if isinstance(pi, dict) else pi
            if not pi:
                raise GatewayRefused("Stripe has no payment for this checkout.")
            form = {"payment_intent": pi, "amount": str(amount_cents), "metadata[checkout]": ref}
            if reason in ("duplicate", "requested_by_customer"):
                form["reason"] = reason
            r = self.http.post(f"{self.base_url}/v1/refunds", data=form, auth=(self.key, ""),
                               headers={"Idempotency-Key": key})
        except httpx.HTTPError as e:
            raise GatewayRefused(f"Stripe could not be reached ({e.__class__.__name__}). Try again.") from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message")
            except ValueError:
                msg = None
            raise GatewayRefused(f"Stripe refused the refund: {msg or r.status_code}")
        out = r.json()
        if out.get("status") in ("failed", "canceled"):
            raise GatewayRefused(f"Stripe refund {out.get('status')}.")
        return {"id": out.get("id"), "status": out.get("status") or "pending"}

    def expire(self, ref: str) -> bool:
        """POST /v1/checkout/sessions/{id}/expire: only an open session can be expired; the customer then sees
        "expired" on Stripe's page. Refused (False) when the session was completed meanwhile."""
        try:
            return self.http.post(f"{self.base_url}/v1/checkout/sessions/{ref}/expire",
                                  auth=(self.key, "")).status_code < 400
        except httpx.HTTPError:
            return False

    def lookup(self, ref: str) -> dict | None:
        e = self._session_event(self._get_session(ref))
        return e if e["type"] == "payment.succeeded" else None

    def paid_channel(self, ref: str) -> str | None:
        """payment_intent.payment_method.type of the session: card, fpx, grabpay, … (mapped by channel_to_method)."""
        return self.paid_info(ref)[0]

    WALLETS = {"grabpay": "GrabPay", "alipay": "Alipay", "wechat_pay": "WeChat Pay", "touchngo": "Touch 'n Go"}

    def paid_info(self, ref: str) -> tuple[str | None, str | None]:
        """One call: the payment method type and a label the customer knows ("Visa ending 4242", "GrabPay")."""
        try:
            pi = self._get_session(ref, expand=True).get("payment_intent") or {}
            pm = pi.get("payment_method") if isinstance(pi, dict) else None
            t = pm.get("type") if isinstance(pm, dict) else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None, None
        if not t:
            return None, None
        label = None
        card = pm.get("card") if t == "card" else None
        if isinstance(card, dict) and card.get("last4"):
            brand = {"amex": "Amex", "mastercard": "Mastercard", "unionpay": "UnionPay"}.get(card.get("brand"),
                                                                                         str(card.get("brand") or "Card").title())
            label = f"{brand} ending {str(card['last4'])[:4]}"
        elif t == "fpx" and isinstance(pm.get("fpx"), dict) and pm["fpx"].get("bank"):
            label = f"FPX · {str(pm['fpx']['bank']).replace('_', ' ').title()}"
        elif t in self.WALLETS:
            label = self.WALLETS[t]
        return str(t)[:60], label and label[:60]


_gw: PaymentGateway | None = None


def get_gateway() -> PaymentGateway:
    global _gw
    if _gw is None:
        c, name = get_config(), active_gateway_name()
        if name == "billplz":
            api = c.public_api_url.rstrip("/")
            _gw = BillplzGateway(c.billplz_base_url, c.billplz_api_key, c.billplz_x_signature_key,
                                 c.billplz_collection_id, c.billplz_payer_email,
                                 callback_url=f"{api}/api/payments/gateway-webhook",
                                 redirect_url=f"{api}/api/payments/billplz/return")
        elif name == "stripe":
            _gw = StripeGateway(c.stripe_base_url, c.stripe_secret_key, c.stripe_webhook_secret,
                                return_url=f"{c.public_api_url.rstrip('/')}/api/payments/stripe/return")
        else:
            _gw = SandboxGateway()
    return _gw
