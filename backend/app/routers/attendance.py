"""Attendance: a check-in button for the person themselves, manual marking by HR, the company work week, and monthly views.

A day with no record is "not marked". The monthly summary counts those separately from "absent" (which someone recorded), so payroll can decide
how to treat them. Half a day is recorded as such, either automatically when someone checks out after fewer than HALF_DAY_HOURS, or by HR."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import db as database
from app.auth import CurrentUser, current_user, require_cap
from app.models import ATTENDANCE_STATUSES, AttendanceRecord, AttendanceSettings, EmployeeProfile
from app.leaveutil import approved_leave_by_day
from app.org import CATALOG, M
from app.workcalendar import day_kind, get_settings, holidays_between, month_bounds, today_in, visible_ids, zone

router = APIRouter(tags=["attendance"])

HALF_DAY_HOURS = 4
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class SettingsIn(BaseModel):
    weekly_off: list[int]
    timezone: str


class MarkIn(BaseModel):
    status: str
    check_in: str | None = None   # HH:MM in the company's time zone
    check_out: str | None = None
    note: str = ""


def _hhmm(dt: datetime | None, tz) -> str | None:
    return dt.astimezone(tz).strftime("%H:%M") if dt else None


def _record_out(r: AttendanceRecord | None, tz) -> dict | None:
    if r is None:
        return None
    return {"status": r.status, "check_in": _hhmm(r.check_in_at, tz), "check_out": _hhmm(r.check_out_at, tz), "source": r.source, "note": r.note, "marked_by": r.marked_by}


def _parse_time(value: str | None, work_date: date, tz) -> datetime | None:
    if not value:
        return None
    try:
        h, m = (int(x) for x in value.split(":"))
        return datetime.combine(work_date, time(h, m), tzinfo=tz).astimezone(timezone.utc)
    except (ValueError, TypeError):
        raise HTTPException(422, "Times must look like 09:30.") from None


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def _member_or_404(db: Session, tenant: str, member_id: str):
    m = db.scalar(select(M.Member).where(M.Member.tenant_id == tenant, M.Member.id == member_id))
    if m is None:
        raise HTTPException(404, "Employee not found.")
    return m


def _profile(db: Session, tenant: str, member_id: str) -> EmployeeProfile | None:
    return db.scalar(select(EmployeeProfile).where(EmployeeProfile.tenant_id == tenant, EmployeeProfile.member_id == member_id))


def _employed_on(profile: EmployeeProfile | None, d: date) -> bool:
    if profile is None:
        return True
    return (profile.joining_date is None or d >= profile.joining_date) and (profile.exit_date is None or d <= profile.exit_date)


def _record(db: Session, tenant: str, member_id: str, d: date) -> AttendanceRecord | None:
    return db.scalar(select(AttendanceRecord).where(AttendanceRecord.tenant_id == tenant, AttendanceRecord.member_id == member_id, AttendanceRecord.work_date == d))


# ---- the company work week -------------------------------------------------------------------------------------------

@router.get("/attendance/settings")
def get_work_week(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    off, tz = get_settings(db, user.tenant_id)
    return {"weekly_off": sorted(off), "weekly_off_names": [WEEKDAYS[i] for i in sorted(off)], "timezone": tz}


@router.put("/attendance/settings")
def set_work_week(b: SettingsIn, user: CurrentUser = Depends(require_cap("attendance.manage")), db: Session = Depends(database.get_db)):
    off = sorted(set(b.weekly_off))
    if any(not 0 <= d <= 6 for d in off):
        raise HTTPException(422, "Weekdays are numbered 0 (Monday) to 6 (Sunday).")
    if len(off) >= 7:
        raise HTTPException(422, "At least one day of the week must be a working day.")
    zone(b.timezone)
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == user.tenant_id))
    if row is None:
        row = AttendanceSettings(tenant_id=user.tenant_id)
        db.add(row)
    row.weekly_off, row.timezone = ",".join(str(d) for d in off), b.timezone
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "attendance.settings_changed", "attendance_settings", row.id, weekly_off=off, timezone=b.timezone)
    db.commit()
    return {"weekly_off": off, "weekly_off_names": [WEEKDAYS[i] for i in off], "timezone": b.timezone}


# ---- the check-in button ---------------------------------------------------------------------------------------------

@router.get("/attendance/today")
def today(user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    off, tzname = get_settings(db, user.tenant_id)
    tz, d = zone(tzname), today_in(tzname)
    hol = holidays_between(db, user.tenant_id, d, d)
    return {"date": d.isoformat(), "kind": day_kind(d, off, hol), "holiday_name": hol.get(d), "record": _record_out(_record(db, user.tenant_id, user.member_id, d), tz)}


@router.post("/attendance/check-in", status_code=201)
def check_in(user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    _, tzname = get_settings(db, user.tenant_id)
    tz, d = zone(tzname), today_in(tzname)
    if not _employed_on(_profile(db, user.tenant_id, user.member_id), d):
        raise HTTPException(409, "Your employment dates do not include today.")
    existing = _record(db, user.tenant_id, user.member_id, d)
    if existing is not None:
        if existing.check_in_at is not None:
            raise HTTPException(409, f"You already checked in today at {_hhmm(existing.check_in_at, tz)}.")
        raise HTTPException(409, "Your attendance for today was already marked by HR.")
    r = AttendanceRecord(tenant_id=user.tenant_id, member_id=user.member_id, work_date=d, status="present", check_in_at=datetime.now(timezone.utc),
                         source="check_in", marked_by=user.email or user.user_id)
    db.add(r)
    db.commit()
    return _record_out(r, tz)


@router.post("/attendance/check-out")
def check_out(user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    _, tzname = get_settings(db, user.tenant_id)
    tz, d = zone(tzname), today_in(tzname)
    r = _record(db, user.tenant_id, user.member_id, d)
    if r is None or r.check_in_at is None:
        raise HTTPException(409, "You have not checked in today.")
    if r.check_out_at is not None:
        raise HTTPException(409, f"You already checked out today at {_hhmm(r.check_out_at, tz)}.")
    r.check_out_at = datetime.now(timezone.utc)
    if r.check_out_at - r.check_in_at < timedelta(hours=HALF_DAY_HOURS):
        r.status = "half_day"
    db.commit()
    return _record_out(r, tz)


# ---- viewing -------------------------------------------------------------------------------------------------------------

@router.get("/attendance")
def month_for_person(month: str = "", member_id: str = "", user: CurrentUser = Depends(require_cap("attendance.view")), db: Session = Depends(database.get_db)):
    """One person's month, day by day. Defaults to the signed-in person and the current month."""
    off, tzname = get_settings(db, user.tenant_id)
    tz, current = zone(tzname), today_in(tzname)
    first, last = month_bounds(month or current.strftime("%Y-%m"))
    member_id = member_id or user.member_id
    visible = visible_ids(db, user, "attendance.view")
    if visible is not None and member_id not in visible:
        raise HTTPException(403, "Your role does not allow you to see this person's attendance.")
    member = _member_or_404(db, user.tenant_id, member_id)
    hol = holidays_between(db, user.tenant_id, first, last)
    recs = {r.work_date: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.tenant_id == user.tenant_id, AttendanceRecord.member_id == member_id,
                                                                            AttendanceRecord.work_date >= first, AttendanceRecord.work_date <= last)).all()}
    profile = _profile(db, user.tenant_id, member_id)
    leave = approved_leave_by_day(db, user.tenant_id, first, last, off, hol, {member_id}).get(member_id, {})
    days = []
    d = first
    while d <= last:
        days.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "kind": day_kind(d, off, hol), "holiday_name": hol.get(d),
                     "employed": _employed_on(profile, d), "record": _record_out(recs.get(d), tz),
                     "leave": {"fraction": leave[d][0], "paid": leave[d][1], "type": leave[d][2]} if d in leave else None})
        d += timedelta(days=1)
    return {"month": first.strftime("%Y-%m"), "today": current.isoformat(), "member": {"id": member.id, "name": member.name or member.email, "email": member.email}, "days": days}


@router.get("/attendance/summary")
def month_summary(month: str = "", user: CurrentUser = Depends(require_cap("attendance.view")), db: Session = Depends(database.get_db)):
    """Everyone this person may see, one row each: counts for the month. payable_days is present days, plus half a day for each half day, plus approved paid
    leave. A day with an attendance record is counted from the record, not as leave. Approved unpaid leave is not payable and not "not marked"."""
    off, tzname = get_settings(db, user.tenant_id)
    current = today_in(tzname)
    first, last = month_bounds(month or current.strftime("%Y-%m"))
    visible = visible_ids(db, user, "attendance.view")
    stmt = select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.status != "suspended")
    if visible is not None:
        stmt = stmt.where(M.Member.id.in_(visible))
    members = db.scalars(stmt.order_by(M.Member.name, M.Member.email)).all()
    hol = holidays_between(db, user.tenant_id, first, last)
    profiles = {p.member_id: p for p in db.scalars(select(EmployeeProfile).where(EmployeeProfile.tenant_id == user.tenant_id)).all()}
    leave_all = approved_leave_by_day(db, user.tenant_id, first, last, off, hol, {m.id for m in members})
    by_member: dict[str, dict[date, AttendanceRecord]] = {}
    for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.tenant_id == user.tenant_id, AttendanceRecord.work_date >= first, AttendanceRecord.work_date <= last)).all():
        by_member.setdefault(r.member_id, {})[r.work_date] = r
    rows = []
    for m in members:
        prof, recs = profiles.get(m.id), by_member.get(m.id, {})
        leave = leave_all.get(m.id, {})
        working = unmarked = leave_paid = leave_unpaid = 0.0
        d = first
        while d <= last:
            if day_kind(d, off, hol) == "working" and _employed_on(prof, d):
                working += 1
                if d not in recs and d in leave:  # an attendance record on a leave day wins: the day is counted once
                    leave_paid += leave[d][0] if leave[d][1] else 0
                    leave_unpaid += 0 if leave[d][1] else leave[d][0]
                if d <= current and d not in recs:
                    unmarked += 1 - (leave[d][0] if d in leave else 0)
            d += timedelta(days=1)
        count = lambda s: sum(1 for r in recs.values() if r.status == s)  # noqa: E731
        present, half, absent = count("present"), count("half_day"), count("absent")
        rows.append({"member_id": m.id, "name": m.name or m.email, "email": m.email, "employee_code": prof.employee_code if prof else "", "working_days": int(working),
                     "present": present, "half_day": half, "absent": absent, "leave_paid": leave_paid, "leave_unpaid": leave_unpaid, "unmarked": unmarked,
                     "payable_days": present + half * 0.5 + leave_paid})
    holidays_in_month = sum(1 for d in hol if d.weekday() not in off)
    return {"month": first.strftime("%Y-%m"), "holidays_on_working_days": holidays_in_month, "rows": rows}


# ---- manual marking by HR ------------------------------------------------------------------------------------------------

def _day_or_422(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "The date must look like 2026-12-31.") from None


@router.put("/attendance/{member_id}/{work_date}")
def mark(member_id: str, work_date: str, b: MarkIn, user: CurrentUser = Depends(require_cap("attendance.manage")), db: Session = Depends(database.get_db)):
    d = _day_or_422(work_date)
    _, tzname = get_settings(db, user.tenant_id)
    tz = zone(tzname)
    if d > today_in(tzname):
        raise HTTPException(422, "Attendance cannot be marked for a future date.")
    if b.status not in ATTENDANCE_STATUSES:
        raise HTTPException(422, "Status must be one of: " + ", ".join(ATTENDANCE_STATUSES) + ".")
    _member_or_404(db, user.tenant_id, member_id)
    if not _employed_on(_profile(db, user.tenant_id, member_id), d):
        raise HTTPException(409, "This date is outside the person's employment dates.")
    cin, cout = _parse_time(b.check_in, d, tz), _parse_time(b.check_out, d, tz)
    if cin and cout and cout <= cin:
        raise HTTPException(422, "Check-out must be after check-in.")
    r = _record(db, user.tenant_id, member_id, d)
    if r is None:
        r = AttendanceRecord(tenant_id=user.tenant_id, member_id=member_id, work_date=d, status=b.status)
        db.add(r)
    r.status, r.check_in_at, r.check_out_at, r.source = b.status, cin, cout, "manual"
    r.note, r.marked_by = b.note.strip()[:300], user.email or user.user_id
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "attendance.marked", "attendance", r.id, member_id=member_id, date=d.isoformat(), status=b.status)
    db.commit()
    return _record_out(r, tz)


@router.delete("/attendance/{member_id}/{work_date}", status_code=204)
def clear(member_id: str, work_date: str, user: CurrentUser = Depends(require_cap("attendance.manage")), db: Session = Depends(database.get_db)):
    d = _day_or_422(work_date)
    r = _record(db, user.tenant_id, member_id, d)
    if r is None:
        raise HTTPException(404, "There is no attendance record for this day.")
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "attendance.cleared", "attendance", r.id, member_id=member_id, date=d.isoformat(), was=r.status)
    db.delete(r)
    db.commit()
    return Response(status_code=204)
