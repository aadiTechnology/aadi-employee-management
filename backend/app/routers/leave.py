"""Leave: types, yearly balances, requests and approval.

Rules (all enforced here, not only in the screens):
- Days are working days only (not weekly offs, not holidays), counted when the request is made. A half day is one day with half_day set.
- A paid type has a yearly allowance; pending and approved days both use it. An unpaid type is not limited.
- A person's manager (or anyone who may approve for the whole company) decides. Nobody decides their own request.
- A request cannot overlap another pending or approved request of the same person.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import db as database
from app import leaverules
from app.auth import CurrentUser, current_user, require_cap
from app.models import DEFAULT_PAID_LEAVE_DAYS, EmployeeProfile, LeaveRequest, LeaveType, new_id, utcnow
from app.notify import approvers_for, notify
from app.org import CATALOG, M
from app.workcalendar import day_kind, get_settings, holidays_between, today_in, visible_ids

router = APIRouter(tags=["leave"])

BACKDATE_DAYS = 31
AHEAD_DAYS = 366


class TypeIn(BaseModel):
    name: str = Field(max_length=80)
    paid: bool = True
    yearly_days: float = 0
    accrual: Literal["yearly", "monthly", "event"] = "yearly"
    calendar_days: bool = False
    max_events: int = Field(0, ge=0, le=20)
    event_months: int = Field(0, ge=0, le=24)


class TypePatch(BaseModel):
    model_config = {"extra": "forbid"}
    name: str | None = Field(None, max_length=80)
    yearly_days: float | None = None
    active: bool | None = None


class RequestIn(BaseModel):
    leave_type_id: str
    start_date: dt.date
    end_date: dt.date
    half_day: bool = False
    reason: str = Field("", max_length=500)
    event_date: dt.date | None = None


class DecisionIn(BaseModel):
    note: str = Field("", max_length=500)


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def ensure_types(db: Session, tenant: str) -> list[LeaveType]:
    """Every company starts with Paid leave and Unpaid leave; HR can change the yearly days and add more.
    Several requests can arrive together the first time a company opens Leave, so the insert ignores a type another request has just made."""
    stmt = select(LeaveType).where(LeaveType.tenant_id == tenant).order_by(LeaveType.paid.desc(), LeaveType.name)
    rows = db.scalars(stmt).all()
    if not rows:
        defaults = [("Paid leave", True, DEFAULT_PAID_LEAVE_DAYS), ("Unpaid leave", False, 0)]
        db.execute(pg_insert(LeaveType).values([{"id": new_id(), "tenant_id": tenant, "created_at": utcnow(), "name": n, "paid": p, "yearly_days": d, "active": True}
                                                for n, p, d in defaults]).on_conflict_do_nothing(index_elements=["tenant_id", "name"]))
        rows = db.scalars(stmt).all()
    return rows


def _type_out(t: LeaveType) -> dict:
    limited = t.paid or t.accrual == "event"
    return {"id": t.id, "name": t.name, "paid": t.paid, "yearly_days": t.yearly_days if limited else None, "active": t.active,
            "accrual": t.accrual, "calendar_days": t.calendar_days, "max_events": t.max_events, "event_months": t.event_months}


def _days(db: Session, tenant: str, start: dt.date, end: dt.date, half: bool, every_day: bool = False) -> tuple[float, dict[str, float]]:
    off, _ = get_settings(db, tenant)
    hol = holidays_between(db, tenant, start, end)
    split: dict[str, float] = {}
    d = start
    while d <= end:
        if every_day or day_kind(d, off, hol) == "working":
            split[str(d.year)] = split.get(str(d.year), 0) + (0.5 if half else 1)
        d += timedelta(days=1)
    return sum(split.values()), split


def _used(db: Session, tenant: str, member_id: str, type_id: str, year: int, statuses: tuple[str, ...], exclude: str = "") -> float:
    rows = db.scalars(select(LeaveRequest).where(LeaveRequest.tenant_id == tenant, LeaveRequest.member_id == member_id, LeaveRequest.leave_type_id == type_id,
                                                 LeaveRequest.status.in_(statuses))).all()
    return sum((r.year_split or {}).get(str(year), 0) for r in rows if r.id != exclude)


def _requests(db: Session, tenant: str, member_id: str, type_id: str, statuses: tuple[str, ...], exclude: str) -> list[LeaveRequest]:
    rows = db.scalars(select(LeaveRequest).where(LeaveRequest.tenant_id == tenant, LeaveRequest.member_id == member_id, LeaveRequest.leave_type_id == type_id,
                                                 LeaveRequest.status.in_(statuses))).all()
    return [r for r in rows if r.id != exclude]


def _joining(db: Session, tenant: str, member_id: str) -> dt.date | None:
    return db.scalar(select(EmployeeProfile.joining_date).where(EmployeeProfile.tenant_id == tenant, EmployeeProfile.member_id == member_id))


def _end_month(end: dt.date, year: int) -> int:
    return end.month if end.year == year else 12


def _check_balance(db: Session, tenant: str, member_id: str, lt: LeaveType, split: dict[str, float], statuses: tuple[str, ...], end: dt.date,
                   exclude: str = "") -> None:
    status = 422 if not exclude else 409
    if lt.accrual == "event":
        days = sum(split.values())
        if days > lt.yearly_days:
            raise HTTPException(status, f"{lt.name} is at most {lt.yearly_days:g} day(s) each time; {days:g} asked for.")
        if lt.max_events and len(_requests(db, tenant, member_id, lt.id, statuses, exclude)) >= lt.max_events:
            times = "once" if lt.max_events == 1 else f"{lt.max_events} times"
            raise HTTPException(status, f"{lt.name} can be taken {times} during employment, and that has been used.")
        return
    if not lt.paid:
        return
    for year, days in split.items():
        y = int(year)
        if lt.accrual == "monthly":
            taken = [(_end_month(r.end_date, y), (r.year_split or {}).get(year, 0)) for r in _requests(db, tenant, member_id, lt.id, statuses, exclude)
                     if (r.year_split or {}).get(year)]
            short = leaverules.month_short_of(lt.yearly_days, y, _joining(db, tenant, member_id), taken, _end_month(end, y), days)
            if short:
                raise HTTPException(status, f"Not enough {lt.name.lower()}: {short[1]:g} day(s) free by {dt.date(y, short[0], 1):%B %Y}, {days:g} asked for.")
            continue
        used = _used(db, tenant, member_id, lt.id, y, statuses, exclude)
        if used + days > lt.yearly_days:
            raise HTTPException(status, f"Not enough {lt.name.lower()} for {year}: {max(lt.yearly_days - used, 0):g} day(s) left, {days:g} asked for.")


def _member(db: Session, tenant: str, member_id: str):
    m = db.scalar(select(M.Member).where(M.Member.tenant_id == tenant, M.Member.id == member_id))
    if m is None:
        raise HTTPException(404, "Employee not found.")
    return m


def _can_decide(user: CurrentUser, requester) -> bool:
    if requester.id == user.member_id:
        return False
    scope = user.access.scope("leave.approve")
    return scope == "all" or (scope == "team" and requester.manager_id == user.member_id)


def _out(r: LeaveRequest, members: dict, types: dict, user: CurrentUser, today: dt.date) -> dict:
    m, t = members.get(r.member_id), types.get(r.leave_type_id)
    can_cancel = r.member_id == user.member_id and r.status == "pending" or (r.status in ("pending", "approved") and (
        user.can("leave.manage") or (r.member_id == user.member_id and r.status == "approved" and r.start_date >= today)))
    return {"id": r.id, "member": {"id": r.member_id, "name": (m.name or m.email) if m else "", "email": m.email if m else ""},
            "leave_type": {"id": r.leave_type_id, "name": t.name if t else "", "paid": t.paid if t else True},
            "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(), "half_day": r.half_day, "days": r.days, "reason": r.reason, "status": r.status,
            "decided_by": r.decided_by, "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note,
            "event_date": r.event_date.isoformat() if r.event_date else None,
            "created_at": r.created_at.isoformat(), "can_approve": r.status == "pending" and m is not None and _can_decide(user, m), "can_cancel": bool(can_cancel)}


def _load_one(db: Session, user: CurrentUser, r: LeaveRequest) -> dict:
    return _out(r, {m.id: m for m in db.scalars(select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.id == r.member_id))},
                {t.id: t for t in ensure_types(db, user.tenant_id)}, user, today_in(get_settings(db, user.tenant_id)[1]))


def _get(db: Session, tenant: str, rid: str, lock: bool = False) -> LeaveRequest:
    stmt = select(LeaveRequest).where(LeaveRequest.tenant_id == tenant, LeaveRequest.id == rid)
    r = db.scalar(stmt.with_for_update() if lock else stmt)
    if r is None:
        raise HTTPException(404, "Leave request not found.")
    return r


# ---- leave types ---------------------------------------------------------------------------------------------------------

@router.get("/leave/types")
def list_types(all: bool = False, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    if not (user.can("leave.view") or user.can("leave.request")):
        raise HTTPException(403, "Your role does not allow this action.")
    types = ensure_types(db, user.tenant_id)
    db.commit()
    show_all = all and user.can("leave.manage")
    return {"types": [_type_out(t) for t in types if t.active or show_all]}


@router.post("/leave/types", status_code=201)
def add_type(b: TypeIn, user: CurrentUser = Depends(require_cap("leave.manage")), db: Session = Depends(database.get_db)):
    ensure_types(db, user.tenant_id)
    name = b.name.strip()
    if not name:
        raise HTTPException(422, "Enter a name.")
    if b.accrual == "monthly" and not b.paid:
        raise HTTPException(422, "Only paid leave can be earned each month.")
    if b.accrual == "event" and b.yearly_days <= 0:
        raise HTTPException(422, "Enter the most days for one occasion.")
    if b.paid and b.yearly_days <= 0:
        raise HTTPException(422, "A paid leave type needs a yearly number of days above zero.")
    if b.yearly_days > 366:
        raise HTTPException(422, "Yearly days cannot be more than 366.")
    if any(t.name.lower() == name.lower() for t in db.scalars(select(LeaveType).where(LeaveType.tenant_id == user.tenant_id)).all()):
        raise HTTPException(409, "A leave type with this name already exists.")
    event = b.accrual == "event"
    t = LeaveType(tenant_id=user.tenant_id, name=name, paid=b.paid, yearly_days=b.yearly_days if b.paid or event else 0, accrual=b.accrual,
                  calendar_days=b.calendar_days, max_events=b.max_events if event else 0, event_months=b.event_months if event else 0)
    db.add(t)
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave_type.created", "leave_type", t.id, name=name, paid=b.paid)
    db.commit()
    return _type_out(t)


@router.patch("/leave/types/{tid}")
def update_type(tid: str, b: TypePatch, user: CurrentUser = Depends(require_cap("leave.manage")), db: Session = Depends(database.get_db)):
    t = db.scalar(select(LeaveType).where(LeaveType.tenant_id == user.tenant_id, LeaveType.id == tid))
    if t is None:
        raise HTTPException(404, "Leave type not found.")
    if b.name is not None:
        name = b.name.strip()
        if not name:
            raise HTTPException(422, "Enter a name.")
        if any(o.id != t.id and o.name.lower() == name.lower() for o in db.scalars(select(LeaveType).where(LeaveType.tenant_id == user.tenant_id)).all()):
            raise HTTPException(409, "A leave type with this name already exists.")
        t.name = name
    if b.yearly_days is not None:
        if not t.paid and t.accrual != "event":
            raise HTTPException(422, "Unpaid leave has no yearly days.")
        if not 0 < b.yearly_days <= 366:
            raise HTTPException(422, "Yearly days must be above zero and at most 366.")
        t.yearly_days = b.yearly_days
    if b.active is not None:
        t.active = b.active
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave_type.updated", "leave_type", t.id, name=t.name, yearly_days=t.yearly_days, active=t.active)
    db.commit()
    return _type_out(t)


# ---- balances ------------------------------------------------------------------------------------------------------------

@router.get("/leave/balance")
def balance(year: int = 0, member_id: str = "", user: CurrentUser = Depends(require_cap("leave.view")), db: Session = Depends(database.get_db)):
    year = year or today_in(get_settings(db, user.tenant_id)[1]).year
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "Year must be between 2000 and 2100.")
    member_id = member_id or user.member_id
    visible = visible_ids(db, user, "leave.view")
    if visible is not None and member_id not in visible:
        raise HTTPException(403, "Your role does not allow you to see this person's leave.")
    _member(db, user.tenant_id, member_id)
    out = []
    today = today_in(get_settings(db, user.tenant_id)[1])
    joining = _joining(db, user.tenant_id, member_id)
    for t in ensure_types(db, user.tenant_id):
        if not t.active:
            continue
        used = _used(db, user.tenant_id, member_id, t.id, year, ("approved",))
        pending = _used(db, user.tenant_id, member_id, t.id, year, ("pending",))
        row = {"leave_type_id": t.id, "name": t.name, "paid": t.paid, "accrual": t.accrual, "used": used, "pending": pending,
               "yearly_days": t.yearly_days if t.paid or t.accrual == "event" else None, "available": None, "earned": None, "events_left": None}
        if t.accrual == "event":
            events = len(_requests(db, user.tenant_id, member_id, t.id, ("pending", "approved"), ""))
            row["events_left"] = max(t.max_events - events, 0) if t.max_events else None
            row["available"] = 0 if row["events_left"] == 0 else t.yearly_days
        elif t.paid:
            total = t.yearly_days
            if t.accrual == "monthly":
                month = 12 if year < today.year else today.month if year == today.year else 0
                total = row["earned"] = leaverules.earned(t.yearly_days, year, month, joining)
            row["available"] = max(round(total - used - pending, 2), 0)
        out.append(row)
    db.commit()
    return {"year": year, "member_id": member_id, "balances": out}


# ---- requests ------------------------------------------------------------------------------------------------------------

@router.post("/leave/requests", status_code=201)
def create_request(b: RequestIn, user: CurrentUser = Depends(require_cap("leave.request")), db: Session = Depends(database.get_db)):
    types = {t.id: t for t in ensure_types(db, user.tenant_id)}
    lt = types.get(b.leave_type_id)
    if lt is None or not lt.active:
        raise HTTPException(422, "Choose a leave type.")
    if b.end_date < b.start_date:
        raise HTTPException(422, "The last day cannot be before the first day.")
    if b.half_day and b.start_date != b.end_date:
        raise HTTPException(422, "A half day is a single day.")
    today = today_in(get_settings(db, user.tenant_id)[1])
    if b.start_date < today - timedelta(days=BACKDATE_DAYS):
        raise HTTPException(422, f"Leave can be asked for at most {BACKDATE_DAYS} days back.")
    if b.end_date > today + timedelta(days=AHEAD_DAYS):
        raise HTTPException(422, "Leave can be asked for at most a year ahead.")
    prof = db.scalar(select(EmployeeProfile).where(EmployeeProfile.tenant_id == user.tenant_id, EmployeeProfile.member_id == user.member_id))
    if prof and ((prof.joining_date and b.start_date < prof.joining_date) or (prof.exit_date and b.end_date > prof.exit_date)):
        raise HTTPException(422, "These dates are outside your employment dates.")
    if lt.calendar_days and b.half_day:
        raise HTTPException(422, f"{lt.name} is taken in whole days.")
    if lt.accrual == "event" and lt.event_months:
        if b.event_date is None:
            raise HTTPException(422, f"Enter the date of the event (for example the birth) for {lt.name.lower()}.")
        last = leaverules.months_after(b.event_date, lt.event_months)
        if b.start_date < b.event_date or b.end_date > last:
            raise HTTPException(422, f"{lt.name} must be taken between {b.event_date} and {last}.")
    days, split = _days(db, user.tenant_id, b.start_date, b.end_date, b.half_day, lt.calendar_days)
    if days == 0:
        raise HTTPException(422, "There are no working days in this range (weekly offs and holidays are not counted).")
    clash = db.scalar(select(LeaveRequest.id).where(LeaveRequest.tenant_id == user.tenant_id, LeaveRequest.member_id == user.member_id,
                                                    LeaveRequest.status.in_(("pending", "approved")), LeaveRequest.start_date <= b.end_date,
                                                    LeaveRequest.end_date >= b.start_date))
    if clash:
        raise HTTPException(409, "You already have leave asked for or approved on some of these dates.")
    _check_balance(db, user.tenant_id, user.member_id, lt, split, ("pending", "approved"), b.end_date)
    r = LeaveRequest(tenant_id=user.tenant_id, member_id=user.member_id, leave_type_id=lt.id, start_date=b.start_date, end_date=b.end_date, half_day=b.half_day,
                     days=days, year_split=split, event_date=b.event_date if lt.event_months else None, reason=b.reason.strip()[:500], status="pending")
    db.add(r)
    db.flush()
    me = _member(db, user.tenant_id, user.member_id)
    who = me.name or me.email
    for approver in approvers_for(db, user.tenant_id, me):
        notify(db, user.tenant_id, approver, "leave.requested", f"{who} asked for {days:g} day(s) of {lt.name.lower()} from {b.start_date} to {b.end_date}.", r.id)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave.requested", "leave_request", r.id, days=days, leave_type=lt.name)
    db.commit()
    return _load_one(db, user, r)


@router.get("/leave/requests")
def list_requests(status: str = "", member_id: str = "", year: int = 0, to_approve: bool = False, user: CurrentUser = Depends(require_cap("leave.view")),
                  db: Session = Depends(database.get_db)):
    """Leave requests this person may see (everyone's, their team's, or their own). to_approve=true: only the pending ones they may decide."""
    visible = visible_ids(db, user, "leave.view")
    stmt = select(LeaveRequest).where(LeaveRequest.tenant_id == user.tenant_id)
    if visible is not None:
        stmt = stmt.where(LeaveRequest.member_id.in_(visible))
    if member_id:
        stmt = stmt.where(LeaveRequest.member_id == member_id)
    if status:
        stmt = stmt.where(LeaveRequest.status == status)
    if year:
        stmt = stmt.where(LeaveRequest.start_date <= dt.date(year, 12, 31), LeaveRequest.end_date >= dt.date(year, 1, 1))
    rows = db.scalars(stmt.order_by(LeaveRequest.start_date.desc(), LeaveRequest.created_at.desc()).limit(500)).all()
    members = {m.id: m for m in db.scalars(select(M.Member).where(M.Member.tenant_id == user.tenant_id)).all()}
    types = {t.id: t for t in ensure_types(db, user.tenant_id)}
    today = today_in(get_settings(db, user.tenant_id)[1])
    out = [_out(r, members, types, user, today) for r in rows]
    if to_approve:
        out = [o for o in out if o["can_approve"]]
    db.commit()
    return {"requests": out}


@router.post("/leave/requests/{rid}/approve")
def approve(rid: str, b: DecisionIn, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    r = _get(db, user.tenant_id, rid, lock=True)
    requester = _member(db, user.tenant_id, r.member_id)
    if not user.can("leave.approve") or not _can_decide(user, requester):
        raise HTTPException(403, "You cannot decide this request." if requester.id != user.member_id else "You cannot approve your own leave.")
    if r.status != "pending":
        raise HTTPException(409, f"This request is already {r.status}.")
    lt = db.get(LeaveType, r.leave_type_id)
    _check_balance(db, user.tenant_id, r.member_id, lt, r.year_split or {}, ("approved",), r.end_date, exclude=r.id)
    r.status, r.decided_by, r.decided_at, r.decision_note = "approved", user.email or user.user_id, utcnow(), b.note.strip()[:500]
    notify(db, user.tenant_id, r.member_id, "leave.approved", f"Your {lt.name.lower()} from {r.start_date} to {r.end_date} was approved.", r.id)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave.approved", "leave_request", r.id, member_id=r.member_id, days=r.days)
    db.commit()
    return _load_one(db, user, r)


@router.post("/leave/requests/{rid}/reject")
def reject(rid: str, b: DecisionIn, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    r = _get(db, user.tenant_id, rid, lock=True)
    requester = _member(db, user.tenant_id, r.member_id)
    if not user.can("leave.approve") or not _can_decide(user, requester):
        raise HTTPException(403, "You cannot decide this request." if requester.id != user.member_id else "You cannot decide your own leave.")
    if r.status != "pending":
        raise HTTPException(409, f"This request is already {r.status}.")
    if not b.note.strip():
        raise HTTPException(422, "Give a reason for rejecting the request.")
    lt = db.get(LeaveType, r.leave_type_id)
    r.status, r.decided_by, r.decided_at, r.decision_note = "rejected", user.email or user.user_id, utcnow(), b.note.strip()[:500]
    notify(db, user.tenant_id, r.member_id, "leave.rejected", f"Your {lt.name.lower()} from {r.start_date} to {r.end_date} was not approved: {r.decision_note}", r.id)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave.rejected", "leave_request", r.id, member_id=r.member_id)
    db.commit()
    return _load_one(db, user, r)


@router.post("/leave/requests/{rid}/cancel")
def cancel(rid: str, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    r = _get(db, user.tenant_id, rid, lock=True)
    today = today_in(get_settings(db, user.tenant_id)[1])
    mine = r.member_id == user.member_id
    if not (mine and user.can("leave.request")) and not user.can("leave.manage"):
        raise HTTPException(403, "You cannot cancel this request.")
    if r.status not in ("pending", "approved"):
        raise HTTPException(409, f"This request is already {r.status}.")
    if r.status == "approved" and not user.can("leave.manage") and r.start_date < today:
        raise HTTPException(409, "Leave that has already started cannot be cancelled here. Ask HR.")
    was = r.status
    r.status, r.decided_by, r.decided_at = "cancelled", user.email or user.user_id, utcnow()
    requester = _member(db, user.tenant_id, r.member_id)
    lt = db.get(LeaveType, r.leave_type_id)
    if mine:
        for approver in approvers_for(db, user.tenant_id, requester):
            notify(db, user.tenant_id, approver, "leave.cancelled", f"{requester.name or requester.email} cancelled {lt.name.lower()} from {r.start_date} to {r.end_date}.", r.id)
    else:
        notify(db, user.tenant_id, r.member_id, "leave.cancelled", f"Your {lt.name.lower()} from {r.start_date} to {r.end_date} was cancelled by HR.", r.id)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "leave.cancelled", "leave_request", r.id, member_id=r.member_id, was=was)
    db.commit()
    return _load_one(db, user, r)
