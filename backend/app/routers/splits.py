"""Module 5 – Live multi-device split bill (FR-PY-05). All public: links carry random tokens (NFR-10)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import split_service as sp

router = APIRouter(tags=["split"])


class CreateIn(BaseModel):
    receipt_token: str


class CompleteIn(BaseModel):
    payer_token: str


@router.post("/api/public/splits")
def create(body: CreateIn, db: Session = Depends(get_db)):
    return sp.create(db, body.receipt_token)


# polled every 5 s: portions, who claimed each, participants, all_claimed; 410 after 24 h
@router.get("/api/public/splits/{split_token}")
def view(split_token: str, me: str | None = None, db: Session = Depends(get_db)):
    return sp.view(db, split_token, me)


@router.post("/api/public/splits/{split_token}/participants", status_code=201)
def join(split_token: str, body: sp.JoinIn, db: Session = Depends(get_db)):
    return sp.join(db, split_token, body)


@router.put("/api/public/splits/{split_token}/claims")
def claims(split_token: str, body: sp.ClaimsIn, db: Session = Depends(get_db)):
    return sp.set_claims(db, split_token, body)


@router.post("/api/public/splits/{split_token}/payer/add-diner", status_code=201)
def payer_add(split_token: str, body: sp.PayerIn, db: Session = Depends(get_db)):
    return sp.payer_add(db, split_token, body)


@router.post("/api/public/splits/{split_token}/payer/remove-diner")
def payer_remove(split_token: str, body: sp.PayerIn, db: Session = Depends(get_db)):
    return sp.payer_remove(db, split_token, body)


@router.post("/api/public/splits/{split_token}/payer/assign")
def payer_assign(split_token: str, body: sp.PayerIn, db: Session = Depends(get_db)):
    return sp.payer_assign(db, split_token, body)


@router.post("/api/public/splits/{split_token}/complete")
def complete(split_token: str, body: CompleteIn, db: Session = Depends(get_db)):
    return sp.complete(db, split_token, body.payer_token)


@router.get("/api/public/split-receipts/{participant_receipt_token}")
def my_receipt(participant_receipt_token: str, db: Session = Depends(get_db)):
    return sp.my_receipt(db, participant_receipt_token)
