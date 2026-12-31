"""Attendance corrections: an employee asks to correct a finished day; HR or the person's manager approves or rejects, seeing the system-captured
times next to the employee's edited times. See app/corrections.py for the rules."""

from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import corrections as cx
from app import db as database
from app.auth import CurrentUser, current_user
from app.models import AttendanceBreak, AttendanceCorrection, AttendanceRecord, EmployeeProfile
from app.notify import approvers_for, notify
from app.org import CATALOG, M
from app.workcalendar import employed_on, get_settings, today_in, zone

router = APIRouter(tags=["attendance corrections"])


class BreakIn(BaseModel):
    start: str
    end: str
    note: str = Field("", max_length=200)


class CorrectionIn(BaseModel):
    date: str
    check_in: str
    check_out: str
    breaks: list[BreakIn] = []
    reason: str = Field(..., max_length=300)


class DecisionIn(BaseModel):
    note: str = Field("", max_length=500)


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _member(db: Session, tenant: str, member_id: str):
    m = db.scalar(select(M.Member).where(M.Member.tenant_id == tenant, M.Member.id == member_id))
    if m is None:
        raise HTTPException(404, "Employee not found.")
    return m


def _can_decide(user: CurrentUser, requester) -> bool:
    if requester.id == user.member_id:
        return False  # nobody decides their own correction
    scope = user.access.scope("attendance.approve")
    return scope == "all" or (scope == "team" and requester.manager_id == user.member_id)


def _out(c: AttendanceCorrection, members: dict, user: CurrentUser, tz, now: datetime) -> dict:
    m = members.get(c.member_id)
    d = c.work_date
    system = cx.block(c.orig_check_in, c.orig_check_out, c.orig_breaks or [], d, tz, now, exists=c.orig_exists)
    edited = cx.block(c.new_check_in, c.new_check_out, c.new_breaks or [], d, tz, now)
    diff = (edited["worked_minutes"] or 0) - (system["worked_minutes"] or 0) if system["worked_minutes"] is not None else None
    mine = c.member_id == user.member_id
    return {"id": c.id, "date": d.isoformat(), "member": {"id": c.member_id, "name": (m.name or m.email) if m else "", "email": m.email if m else ""},
            "status": c.status, "reason": c.reason, "system": system, "edited": edited, "system_status": c.orig_status, "difference_minutes": diff,
            "decided_by": c.decided_by, "decided_at": c.decided_at.isoformat() if c.decided_at else None, "decision_note": c.decision_note,
            "created_at": c.created_at.isoformat(), "can_approve": c.status == "pending" and m is not None and _can_decide(user, m),
            "can_withdraw": c.status == "pending" and mine}


def _load(db: Session, user: CurrentUser, rows: list[AttendanceCorrection]) -> list[dict]:
    _, tzname = get_settings(db, user.tenant_id)
    tz, now = zone(tzname), _utcnow()
    ids = {c.member_id for c in rows}
    members = {m.id: m for m in db.scalars(select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.id.in_(ids))).all()} if ids else {}
    return [_out(c, members, user, tz, now) for c in rows]


def _get(db: Session, tenant: str, cid: str, lock: bool = False) -> AttendanceCorrection:
    q = select(AttendanceCorrection).where(AttendanceCorrection.tenant_id == tenant, AttendanceCorrection.id == cid)
    c = db.scalar(q.with_for_update() if lock else q)
    if c is None:
        raise HTTPException(404, "Correction request not found.")
    return c


@router.post("/attendance/corrections", status_code=201)
def ask(b: CorrectionIn, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    if not user.can("attendance.checkin"):
        raise HTTPException(403, "Your role does not allow this action.")
    _, tzname = get_settings(db, user.tenant_id)
    tz, today = zone(tzname), today_in(tzname)
    try:
        d = date.fromisoformat(b.date)
    except ValueError:
        raise HTTPException(422, "The date must look like 2026-12-31.") from None
    reason = b.reason.strip()
    if len(reason) < 3:
        raise HTTPException(422, "Say why the time needs to change.")
    profile = db.scalar(select(EmployeeProfile).where(EmployeeProfile.tenant_id == user.tenant_id, EmployeeProfile.member_id == user.member_id))
    snap = cx.snapshot(db, user.tenant_id, user.member_id, d, tz)
    why_not = cx.can_request(snap, d, today, employed_on(profile, d))
    if why_not:
        raise HTTPException(409, why_not)
    if db.scalar(select(AttendanceCorrection.id).where(AttendanceCorrection.tenant_id == user.tenant_id, AttendanceCorrection.member_id == user.member_id,
                                                      AttendanceCorrection.work_date == d, AttendanceCorrection.status == "pending")):
        raise HTTPException(409, "You already have a correction waiting for approval for this day. Withdraw it first to send a new one.")
    cin, cout = cx.at(d, b.check_in, tz), cx.at(d, b.check_out, tz)
    if cout <= cin:
        raise HTTPException(422, "Check-out must be after check-in.")
    breaks = cx.clean_breaks(b.breaks, d, tz, cin, cout)
    if snap["exists"] and snap["check_in"] == cin and snap["check_out"] == cout and snap["breaks"] == breaks:
        raise HTTPException(422, "Nothing is different from what the system recorded.")
    c = AttendanceCorrection(tenant_id=user.tenant_id, member_id=user.member_id, work_date=d, status="pending", orig_exists=snap["exists"], orig_status=snap["status"],
                             orig_check_in=snap["check_in"], orig_check_out=snap["check_out"], orig_breaks=snap["breaks"], new_check_in=cin, new_check_out=cout,
                             new_breaks=breaks, reason=reason)
    db.add(c)
    db.flush()
    me = _member(db, user.tenant_id, user.member_id)
    who = me.name or me.email
    for approver in approvers_for(db, user.tenant_id, me, "attendance.approve"):
        notify(db, user.tenant_id, approver, "attendance.correction.requested", f"{who} asked to correct their attendance for {d}.", c.id)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "attendance.correction.requested", "attendance_correction", c.id, member_id=user.member_id, date=d.isoformat())
    db.commit()
    return _load(db, user, [c])[0]


@router.get("/attendance/corrections")
def list_corrections(status: str = "", to_approve: bool = False, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    """The person's own requests, plus (for an approver) those of the people they may decide for. to_approve=true: only the pending ones they may decide."""
    if not (user.can("attendance.checkin") or user.can("attendance.approve")):
        raise HTTPException(403, "Your role does not allow this action.")
    q = select(AttendanceCorrection).where(AttendanceCorrection.tenant_id == user.tenant_id)
    scope = user.access.scope("attendance.approve") if user.can("attendance.approve") else None
    if scope == "team":
        reports = set(db.scalars(select(M.Member.id).where(M.Member.tenant_id == user.tenant_id, M.Member.manager_id == user.member_id)).all())
        q = q.where(AttendanceCorrection.member_id.in_(reports | {user.member_id}))
    elif scope != "all":
        q = q.where(AttendanceCorrection.member_id == user.member_id)
    if status:
        q = q.where(AttendanceCorrection.status == status)
    rows = db.scalars(q.order_by(AttendanceCorrection.created_at.desc()).limit(200)).all()
    out = _load(db, user, list(rows))
    if to_approve:
        out = [o for o in out if o["can_approve"]]
    return {"corrections": out}


def _decide(rid: str, b: DecisionIn, user: CurrentUser, db: Session, approve: bool) -> dict:
    c = _get(db, user.tenant_id, rid, lock=True)
    requester = _member(db, user.tenant_id, c.member_id)
    if not user.can("attendance.approve") or not _can_decide(user, requester):
        raise HTTPException(403, "You cannot decide your own correction." if requester.id == user.member_id else "You cannot decide this request.")
    if c.status != "pending":
        raise HTTPException(409, f"This request was already {c.status}.")
    note = b.note.strip()[:500]
    _, tzname = get_settings(db, user.tenant_id)
    tz = zone(tzname)
    who = user.email or user.user_id
    if approve:
        snap = cx.snapshot(db, user.tenant_id, c.member_id, c.work_date, tz)
        if not cx.same_day_state(snap, c, tz):
            raise HTTPException(409, "This day was changed after the request was made. Reject it and ask for a new request.")
        r = db.scalar(select(AttendanceRecord).where(AttendanceRecord.tenant_id == user.tenant_id, AttendanceRecord.member_id == c.member_id,
                                                     AttendanceRecord.work_date == c.work_date))
        if r is None:
            r = AttendanceRecord(tenant_id=user.tenant_id, member_id=c.member_id, work_date=c.work_date, status="present")
            db.add(r)
        r.check_in_at, r.check_out_at, r.source, r.marked_by = c.new_check_in, c.new_check_out, "corrected", who
        r.note = ("Corrected at the employee's request: " + c.reason)[:300]
        for old in db.scalars(select(AttendanceBreak).where(AttendanceBreak.tenant_id == user.tenant_id, AttendanceBreak.member_id == c.member_id,
                                                            AttendanceBreak.work_date == c.work_date)).all():
            db.delete(old)
        for x in c.new_breaks or []:
            db.add(AttendanceBreak(tenant_id=user.tenant_id, member_id=c.member_id, work_date=c.work_date, start_at=cx.at(c.work_date, x["start"], tz),
                                   end_at=cx.at(c.work_date, x["end"], tz), note=x.get("note", "")))
    c.status, c.decided_by, c.decided_at, c.decision_note = ("approved" if approve else "rejected"), who, _utcnow(), note
    msg = (f"Your attendance correction for {c.work_date} was approved." if approve else
           f"Your attendance correction for {c.work_date} was not approved" + (f": {note}" if note else "."))
    notify(db, user.tenant_id, c.member_id, "attendance.correction.approved" if approve else "attendance.correction.rejected", msg, c.id)
    _svc(db).audit(user.tenant_id, who, f"attendance.correction.{c.status}", "attendance_correction", c.id, member_id=c.member_id, date=c.work_date.isoformat())
    db.commit()
    return _load(db, user, [c])[0]


@router.post("/attendance/corrections/{rid}/approve")
def approve(rid: str, b: DecisionIn | None = None, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    return _decide(rid, b or DecisionIn(), user, db, True)


@router.post("/attendance/corrections/{rid}/reject")
def reject(rid: str, b: DecisionIn, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    if not b.note.strip():
        raise HTTPException(422, "Say why it is not approved.")
    return _decide(rid, b, user, db, False)


@router.post("/attendance/corrections/{rid}/withdraw")
def withdraw(rid: str, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    c = _get(db, user.tenant_id, rid, lock=True)
    if c.member_id != user.member_id:
        raise HTTPException(403, "Only the person who asked can withdraw this request.")
    if c.status != "pending":
        raise HTTPException(409, f"This request was already {c.status}.")
    c.status, c.decided_by, c.decided_at = "withdrawn", user.email or user.user_id, _utcnow()
    db.commit()
    return _load(db, user, [c])[0]
