"""Module 5 – Payment and transaction (FR-PY-01, FR-PY-04)."""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import device_id, require_role
from app.core.money import Money
from app.models.shared import Staff
from app.services import payment_service

router = APIRouter(tags=["payments"])
staff = require_role("Owner", "Cashier")


class OnlineIn(BaseModel):
    table_token: str
    voucher_code: str | None = None
    member_phone: str | None = None
    join_name: str | None = None          # not a member yet: join now (owner's membership fee added)
    # Optional: with a real gateway the customer chooses card / FPX / e-wallet on the gateway's page and the
    # backend records what the gateway reports. Still accepted from older clients as a fallback.
    method: Literal["Card", "EWallet", "OnlineBanking"] | None = None


class CashIn(BaseModel):
    """Counter payment: Cash (with cash tendered) or Card on the shop's own card terminal."""
    table_id: int
    voucher_code: str | None = None
    member_phone: str | None = None
    join_name: str | None = None
    method: Literal["Cash", "Card"] = "Cash"
    cash_tendered: Money | None = None    # required for Cash (checked in payment_service.cash)


class TokenIn(BaseModel):
    table_token: str


class CashIntentIn(TokenIn):
    member_phone: str | None = None        # entered on the Pay page: passed to the cashier (issue #40)
    voucher_code: str | None = None
    join_name: str | None = None           # joining as a member on the Pay page (fee on the bill)


class SandboxPayIn(BaseModel):
    outcome: Literal["success", "declined"]
    channel: Literal["Card", "EWallet", "OnlineBanking"] | None = None


class VoidIn(BaseModel):
    reason: str
    owner_login_id: str = ""
    owner_password: str = ""

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter a reason for the void.")
        return v[:100]


# FR-PY-01 – customer bill quote (voucher error → field message, bill unchanged)
@router.get("/api/public/bill")
def public_bill(table_token: str = Query(""), voucher_code: str | None = None, member_phone: str | None = None,
                join_name: str | None = None, db: Session = Depends(get_db)):
    return payment_service.public_bill(db, table_token, voucher_code, member_phone, join_name)


# FR-PY-01 – start a card / e-wallet payment → the gateway's sandbox checkout page
@router.post("/api/public/payments/online")
def online(body: OnlineIn, db: Session = Depends(get_db), device=Depends(device_id)):
    return payment_service.start_online(db, body.table_token, body.voucher_code, body.member_phone, body.method,
                                        body.join_name, device)


# FR-PY-01 – the gateway calls this; a genuine success runs record_payment
@router.post("/api/payments/gateway-webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    sig = request.headers.get("Stripe-Signature") or request.headers.get("X-Signature", "")
    return payment_service.handle_webhook(db, await request.body(), sig)


# Real gateway (Billplz) sends the customer's browser back here with signed billplz[...] params;
# we verify, record the payment if the callback hasn't yet, and redirect to the receipt or the bill.
@router.get("/api/payments/billplz/return")
def billplz_return(request: Request, db: Session = Depends(get_db)):
    return RedirectResponse(payment_service.gateway_return(db, list(request.query_params.multi_items())), status_code=303)


# Stripe sends the browser back here with ?session_id=cs_… (unsigned: the backend asks Stripe for the session).
@router.get("/api/payments/stripe/return")
def stripe_return(request: Request, db: Session = Depends(get_db)):
    return RedirectResponse(payment_service.gateway_return(db, list(request.query_params.multi_items())), status_code=303)


class ResolveIn(BaseModel):
    resolution: str

    @field_validator("resolution")
    @classmethod
    def _r(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Say what you did, for example \"Refunded online\".")
        return v[:200]


# Customer page when the gateway took the money but we could not record it (issue #7)
@router.get("/api/public/payment-check/{ref}")
def payment_check(ref: str, db: Session = Depends(get_db)):
    return payment_service.payment_check(db, ref)


# Staff: online payments to check (paid at the gateway, not recorded) and marking them sorted out
@router.get("/api/payments/review", dependencies=[Depends(staff)])
def review_list(db: Session = Depends(get_db)):
    return payment_service.review_list(db)


# D61: send the whole payment back through the gateway and mark it sorted out
@router.post("/api/payments/review/{ref}/refund")
def refund_review(ref: str, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return payment_service.refund_review(db, ref, me)


@router.post("/api/payments/review/{ref}/resolve")
def resolve_review(ref: str, body: ResolveIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return payment_service.resolve_review(db, ref, body.resolution, me)


# Built-in sandbox gateway (stands in for the real gateway's test page; see payment_gateway.py)
@router.get("/api/sandbox/checkout/{session}")
def sandbox_session(session: str, db: Session = Depends(get_db)):
    s = payment_service.sandbox_session(db, session)
    return {"amount": s["amount"], "label": s["label"], "orders": s["orders"], "method": s["method"]}


@router.post("/api/sandbox/checkout/{session}/pay")
def sandbox_pay(session: str, body: SandboxPayIn, db: Session = Depends(get_db)):
    return payment_service.sandbox_pay(db, session, body.outcome, body.channel)


# FR-PY-01 – customer chose cash: their page waits until the cashier records it
@router.post("/api/public/payments/cash-intent")
def cash_intent(body: CashIntentIn, db: Session = Depends(get_db)):
    return payment_service.cash_intent(db, body.table_token, body.member_phone, body.voucher_code, body.join_name)


@router.get("/api/public/payments/wait/{intent}")
def cash_wait(intent: str, db: Session = Depends(get_db)):
    return payment_service.cash_wait(db, intent)


# FR-PY-01 – cashier: a table's bill with voucher / member
@router.get("/api/bill/{table_id}", dependencies=[Depends(staff)])
def staff_bill(table_id: int, voucher_code: str | None = None, member_phone: str | None = None,
               join_name: str | None = None, db: Session = Depends(get_db)):
    return payment_service.staff_bill(db, table_id, voucher_code, member_phone, join_name)


# FR-PY-01 → "Payment successful" + change (cash) / card on the counter terminal
@router.post("/api/payments/cash")
def cash(body: CashIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    tendered = Decimal(body.cash_tendered) if body.cash_tendered is not None else None
    return payment_service.cash(db, body.table_id, body.voucher_code, body.member_phone, tendered, me,
                                body.method, body.join_name)


# FR-PY-01 – e-receipt (works later from its link)
@router.get("/api/public/receipts/{receipt_token}")
def receipt(receipt_token: str, db: Session = Depends(get_db)):
    return payment_service.by_receipt(db, receipt_token)


# Cashier's list of today's payments (to open one and void it)
@router.get("/api/transactions/today", dependencies=[Depends(staff)])
def today(db: Session = Depends(get_db)):
    return payment_service.today_list(db)


# FR-PY-02 – one transaction
@router.get("/api/transactions/{txn_id}", dependencies=[Depends(staff)])
def get_txn(txn_id: int, db: Session = Depends(get_db)):
    return payment_service.txn_out(db, payment_service.get_txn(db, txn_id))


# FR-PY-04 – void with an active Owner's ID + password; never deleted
@router.post("/api/transactions/{txn_id}/void")
def void(txn_id: int, body: VoidIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return payment_service.void(db, txn_id, body.reason, body.owner_login_id, body.owner_password, me)
