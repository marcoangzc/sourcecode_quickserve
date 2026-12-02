"""Module 4 – Walk-in queue (FR-TB-06)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_role
from app.services import queue_service as q

router = APIRouter(tags=["queue"])
staff = require_role("Owner", "Cashier")


@router.get("/api/public/queue/info")
def info(db: Session = Depends(get_db)):
    return q.info(db)


@router.post("/api/public/queue", status_code=201)
def join(body: q.JoinIn, db: Session = Depends(get_db)):
    return q.join(db, body)


# polled every 5 s – also the heartbeat; never returns a wait estimate
@router.get("/api/public/queue/{token}")
def poll(token: str, db: Session = Depends(get_db)):
    return q.poll(db, token)


@router.patch("/api/public/queue/{token}")
def pax(token: str, body: q.PaxIn, db: Session = Depends(get_db)):
    return q.set_pax(db, token, body)


@router.post("/api/public/queue/{token}/here")
def here(token: str, db: Session = Depends(get_db)):
    return q.here(db, token)


@router.post("/api/public/queue/{token}/leave")
def leave(token: str, db: Session = Depends(get_db)):
    return q.leave(db, token)


@router.get("/api/queue", dependencies=[Depends(staff)])
def staff_list(db: Session = Depends(get_db)):
    return q.staff_list(db)


@router.post("/api/queue/{ticket_id}/call", dependencies=[Depends(staff)])
def call(ticket_id: int, db: Session = Depends(get_db)):
    return q.call(db, ticket_id)


@router.post("/api/queue/{ticket_id}/seat", dependencies=[Depends(staff)])
def seat(ticket_id: int, body: q.SeatIn | None = None, db: Session = Depends(get_db)):
    return q.seat(db, ticket_id, body or q.SeatIn())


@router.post("/api/queue/{ticket_id}/no-show", dependencies=[Depends(staff)])
def no_show(ticket_id: int, db: Session = Depends(get_db)):
    return q.no_show(db, ticket_id)


@router.post("/api/queue/{ticket_id}/remove", dependencies=[Depends(staff)])
def remove(ticket_id: int, body: q.RemoveIn, db: Session = Depends(get_db)):
    return q.remove(db, ticket_id, body)


@router.post("/api/queue/{ticket_id}/restore", dependencies=[Depends(staff)])
def restore(ticket_id: int, db: Session = Depends(get_db)):
    return q.restore(db, ticket_id)
