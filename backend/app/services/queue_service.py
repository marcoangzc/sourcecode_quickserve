"""Module 4 – Walk-in queue (Clement Ho Jun Hao). FR-TB-06 – the unique feature.

Waiting ──call──▶ Called ──seat──▶ Seated
   │                 └──no-show──▶ NoShow
   ├──remove(reason)──▶ Removed ──restore (≤15 min, old place)──▶ Waiting
   └──customer leaves──▶ Left
The customer page shows groups ahead only (never a wait estimate), polls every 5 s
(heartbeat), turns teal when called. Pages closed for `closed_flag_minutes` are flagged.
"""
from datetime import datetime, time, timedelta

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.security import new_token
from app.models.tables import QueueTicket
from app.repositories import staff_repo
from app.services import settings_service, table_service

RESTORE_MINUTES = 15
OPEN = ("Waiting", "Called")
REASONS = ("Left without telling us", "Took two numbers", "Asked to cancel", "Other")


class JoinIn(BaseModel):
    name: str
    party_size: int = Field(ge=1, le=20)

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        v = (v or "").strip()
        if not v:
            raise ValueError("Enter your name so we can call you.")
        if len(v) > 40:
            raise ValueError("Use 40 characters or fewer.")
        return v


class PaxIn(BaseModel):
    party_size: int = Field(ge=1, le=20)


class RemoveIn(BaseModel):
    reason: str

    @field_validator("reason")
    @classmethod
    def _r(cls, v):
        if v not in REASONS:
            raise ValueError("Choose a reason.")
        return v


class SeatIn(BaseModel):
    table_id: int | None = None


def _min(a, b=None) -> int:
    return max(0, int(((b or clock.now()) - a).total_seconds() // 60))


def party_limit(db: Session) -> int:
    s = staff_repo.get_settings(db)
    return s.party_limit or settings_service.largest_table(db) or 20


def _day_start() -> datetime:
    return datetime.combine(clock.today(), time.min, tzinfo=clock.MY_TZ)


def _open_tickets(db: Session) -> list[QueueTicket]:
    return list(db.scalars(select(QueueTicket).where(QueueTicket.status.in_(OPEN)).order_by(QueueTicket.created_at, QueueTicket.ticket_id)))


def _by_token(db: Session, token: str, lock: bool = False) -> QueueTicket:
    q = select(QueueTicket).where(QueueTicket.token == (token or "").strip().lower())
    t = db.scalar(q.with_for_update() if lock else q)
    if t is None:
        raise NotFound("This ticket was not found.")
    return t


def _get(db: Session, ticket_id: int, lock: bool = False) -> QueueTicket:
    q = select(QueueTicket).where(QueueTicket.ticket_id == ticket_id)
    t = db.scalar(q.with_for_update() if lock else q)
    if t is None:
        raise NotFound("Ticket not found.")
    return t


# FR-TB-06 – party-size limit and groups waiting (join page)
def info(db: Session) -> dict:
    limit = party_limit(db)
    return {"party_limit": limit, "largest_table": settings_service.largest_table(db),
            "own_limit": staff_repo.get_settings(db).party_limit is not None, "groups_waiting": len(_open_tickets(db))}


# FR-TB-06 – join: ticket numbers restart each day (A001, A002 …)
def join(db: Session, data: JoinIn) -> dict:
    limit = party_limit(db)
    if data.party_size > limit:
        raise ValidationFailed({"party_size": f"More than {limit} people? Please ask staff at the counter."})
    db.execute(select(func.pg_advisory_xact_lock(6060)))      # two phones joining at once get different numbers
    n = db.scalar(select(func.count()).select_from(QueueTicket).where(QueueTicket.created_at >= _day_start())) + 1
    now = clock.now()
    t = QueueTicket(ticket_no=f"A{n:03d}", name=data.name, party_size=data.party_size, status="Waiting",
                    last_seen_at=now, created_at=now, token=new_token())
    db.add(t)
    db.commit()
    return {"ticket_no": t.ticket_no, "token": t.token}


def _ahead(db: Session, t: QueueTicket) -> int:
    return sum(1 for o in _open_tickets(db) if (o.created_at, o.ticket_id) < (t.created_at, t.ticket_id))


def ticket_out(db: Session, t: QueueTicket) -> dict:
    s = staff_repo.get_settings(db)
    ahead = _ahead(db, t) if t.status in OPEN else 0
    held = t.called_at + timedelta(minutes=s.hold_minutes) if t.called_at else None
    restore_by = t.closed_at + timedelta(minutes=RESTORE_MINUTES) if t.status == "Removed" and t.closed_at else None
    iso = lambda d: d and d.astimezone(clock.MY_TZ).isoformat(timespec="seconds")
    return {"ticket_id": t.ticket_id, "ticket_no": t.ticket_no, "name": t.name, "party_size": t.party_size, "status": t.status,
            "groups_ahead": ahead, "created_at": iso(t.created_at), "called_at": iso(t.called_at), "held_until": iso(held),
            "closed_at": iso(t.closed_at), "restore_by": iso(restore_by), "removal_reason": t.removal_reason,
            "ask_still_here": bool(s.ask_still_here and t.status == "Waiting" and ahead == 2 and t.here_at is None),
            "party_limit": party_limit(db)}


# FR-TB-06 – customer ticket page (polled): status and groups ahead; also the heartbeat
def poll(db: Session, token: str) -> dict:
    t = _by_token(db, token, lock=True)
    if t.status in OPEN:
        t.last_seen_at = clock.now()
        db.commit()
    return ticket_out(db, t)


# FR-TB-06 – change party size, place kept
def set_pax(db: Session, token: str, data: PaxIn) -> dict:
    t = _by_token(db, token, lock=True)
    if t.status != "Waiting":
        raise Conflict("You can only change the party size while waiting.")
    limit = party_limit(db)
    if data.party_size > limit:
        raise ValidationFailed({"party_size": f"More than {limit} people? Please ask staff at the counter."})
    t.party_size = data.party_size
    db.commit()
    return ticket_out(db, t)


def here(db: Session, token: str) -> dict:
    t = _by_token(db, token, lock=True)
    if t.status in OPEN:
        t.here_at = t.last_seen_at = clock.now()
        db.commit()
    return ticket_out(db, t)


def leave(db: Session, token: str) -> dict:
    t = _by_token(db, token, lock=True)
    if t.status in OPEN:
        t.status, t.closed_at = "Left", clock.now()
        db.commit()
    return ticket_out(db, t)


# FR-TB-06 – staff list: waiting and called; closed pages flagged; recently removed (15 min)
def staff_list(db: Session) -> dict:
    s = staff_repo.get_settings(db)
    now = clock.now()
    rows = []
    for t in _open_tickets(db):
        o = ticket_out(db, t)
        o["waiting_min"] = _min(t.created_at, now)
        o["called_min"] = _min(t.called_at, now) if t.called_at else None
        o["page_closed"] = _min(t.last_seen_at, now) >= s.closed_flag_minutes
        o["page_closed_min"] = _min(t.last_seen_at, now)
        o["here_min"] = _min(t.here_at, now) if t.here_at else None
        rows.append(o)
    removed = db.scalars(select(QueueTicket).where(QueueTicket.status == "Removed",
                                                   QueueTicket.closed_at >= now - timedelta(minutes=RESTORE_MINUTES))
                         .order_by(QueueTicket.closed_at.desc()))
    return {"tickets": rows, "removed": [ticket_out(db, t) for t in removed],
            "longest_wait_min": max((r["waiting_min"] for r in rows), default=0), "closed_flag_minutes": s.closed_flag_minutes}


def _open(t: QueueTicket, states=OPEN):
    if t.status not in states:
        raise Conflict(f"{t.ticket_no} is {t.status.lower()}.")


# FR-TB-06 – call: the customer page turns teal and vibrates on its next poll
def call(db: Session, ticket_id: int) -> dict:
    t = _get(db, ticket_id, lock=True)
    _open(t, ("Waiting",))
    t.status, t.called_at = "Called", clock.now()
    db.commit()
    return {"message": f"{t.ticket_no} called"}


def seat(db: Session, ticket_id: int, data: SeatIn) -> dict:
    t = _get(db, ticket_id, lock=True)
    _open(t)
    if data.table_id is not None:
        table_service.get(db, data.table_id)
    t.status, t.table_id, t.closed_at = "Seated", data.table_id, clock.now()
    db.commit()
    return {"message": f"{t.ticket_no} seated"}


# No-show may be marked right after calling; the hold time only keeps the table
def no_show(db: Session, ticket_id: int) -> dict:
    t = _get(db, ticket_id, lock=True)
    _open(t, ("Called",))
    t.status, t.closed_at = "NoShow", clock.now()
    db.commit()
    return {"message": f"{t.ticket_no} marked no-show"}


def remove(db: Session, ticket_id: int, data: RemoveIn) -> dict:
    t = _get(db, ticket_id, lock=True)
    _open(t)
    t.status, t.removal_reason, t.closed_at = "Removed", data.reason, clock.now()
    db.commit()
    return {"message": f"{t.ticket_no} removed"}


# Back to its old place (order by created_at) within 15 min of removal
def restore(db: Session, ticket_id: int) -> dict:
    t = _get(db, ticket_id, lock=True)
    _open(t, ("Removed",))
    if clock.now() - t.closed_at > timedelta(minutes=RESTORE_MINUTES):
        raise Conflict("A ticket can only be restored within 15 minutes of removal.")
    t.status, t.removal_reason, t.closed_at, t.called_at = "Waiting", None, None, None
    t.last_seen_at = clock.now()
    db.commit()
    return {"message": f"{t.ticket_no} restored"}
