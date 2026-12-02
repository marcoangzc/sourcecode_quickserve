"""Module 6 – Membership and vouchers (FR-MB-01..04)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.models.shared import Staff
from app.schemas.membership import AdjustIn, MemberIn, RedeemIn, VoucherIn
from app.services import member_service, voucher_service

router = APIRouter(tags=["membership"])
owner = require_role("Owner")
staff = require_role("Owner", "Cashier")


# FR-MB-02 – name or any part of the phone
@router.get("/api/members", dependencies=[Depends(staff)])
def search(q: str | None = None, db: Session = Depends(get_db)):
    return member_service.search(db, q)


# FR-MB-01
@router.post("/api/members", status_code=201, dependencies=[Depends(staff)])
def register(body: MemberIn, db: Session = Depends(get_db)):
    return member_service.register(db, body)


# FR-MB-02 – details + points history
@router.get("/api/members/{member_id}", dependencies=[Depends(staff)])
def detail(member_id: int, db: Session = Depends(get_db)):
    return member_service.detail(db, member_id)


# FR-MB-03
@router.patch("/api/members/{member_id}", dependencies=[Depends(owner)])
def update(member_id: int, body: MemberIn, db: Session = Depends(get_db)):
    return member_service.update(db, member_id, body)


# FR-MB-03 – owner adjustment with a reason; never below 0
@router.post("/api/members/{member_id}/adjust-points")
def adjust(member_id: int, body: AdjustIn, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return member_service.adjust(db, member_id, body, me)


# FR-MB-04
@router.post("/api/members/{member_id}/deactivate")
def deactivate(member_id: int, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return member_service.set_status(db, member_id, False, me)


@router.post("/api/members/{member_id}/reactivate")
def reactivate(member_id: int, db: Session = Depends(get_db), me: Staff = Depends(owner)):
    return member_service.set_status(db, member_id, True, me)


# FR-MB-03 – reward dishes, with affordable / points_missing for a member
@router.get("/api/rewards", dependencies=[Depends(staff)])
def rewards(member_id: int | None = None, db: Session = Depends(get_db)):
    return member_service.rewards(db, member_id)


# FR-MB-03 → "Reward added to T3"; 409 "Not enough points"
@router.post("/api/members/{member_id}/redeem")
def redeem(member_id: int, body: RedeemIn, db: Session = Depends(get_db), me: Staff = Depends(staff)):
    return member_service.redeem(db, member_id, body, me)


# FR-MB-01..04 – vouchers
@router.get("/api/vouchers/search", dependencies=[Depends(staff)])
def voucher_search(code: str = "", db: Session = Depends(get_db)):
    return voucher_service.search(db, code)


@router.get("/api/vouchers", dependencies=[Depends(owner)])
def vouchers(db: Session = Depends(get_db)):
    return voucher_service.list_vouchers(db)


@router.post("/api/vouchers", status_code=201, dependencies=[Depends(owner)])
def create_voucher(body: VoucherIn, db: Session = Depends(get_db)):
    return voucher_service.create(db, body)


@router.patch("/api/vouchers/{voucher_id}", dependencies=[Depends(owner)])
def update_voucher(voucher_id: int, body: VoucherIn, db: Session = Depends(get_db)):
    return voucher_service.update(db, voucher_id, body)


@router.post("/api/vouchers/{voucher_id}/deactivate", dependencies=[Depends(owner)])
def deactivate_voucher(voucher_id: int, db: Session = Depends(get_db)):
    return voucher_service.set_status(db, voucher_id, False)


@router.post("/api/vouchers/{voucher_id}/reactivate", dependencies=[Depends(owner)])
def reactivate_voucher(voucher_id: int, db: Session = Depends(get_db)):
    return voucher_service.set_status(db, voucher_id, True)
