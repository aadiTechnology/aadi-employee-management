"""Attendance: a check-in button for the person themselves, manual marking by HR, the company work week, and monthly views.

A day with no record is "not marked". The monthly summary counts those separately from "absent" (which someone recorded), so payroll can decide
how to treat them. A half day is recorded only by HR (checking out early does not make one: it needs a note, see app/hours.py for the hours rules)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import db as database
from app.auth import CurrentUser, current_user, require_cap
from app.hours import get_hours, validate_hours, worked_minutes
from app import corrections as cx
from app.models import ATTENDANCE_STATUSES, AttendanceBreak, AttendanceCorrection, AttendanceRecord, AttendanceSettings, EmployeeProfile
from app.leaveutil import approved_leave_by_day
from app.org import CATALOG, M
from app.workcalendar import day_kind, employed_on, get_settings, holidays_between, month_bounds, today_in, visible_ids, zone

router = APIRouter(tags=["attendance"])

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class SettingsIn(BaseModel):
    weekly_off: list[int]
    timezone: str
    work_start: str | None = None   # HH:MM; left as it is when not sent
    work_end: str | None = None
    lunch_minutes: int | None = None


class CheckOutIn(BaseModel):
    note: str = Field("", max_length=300)


class BreakIn(BaseModel):
    start: str          # HH:MM today, company time zone
    end: str
    note: str = Field("", max_length=200)


class BreakStartIn(BaseModel):
    note: str = Field("", max_length=200)


class MarkIn(BaseModel):
    status: str
    check_in: str | None = None   # HH:MM in the company's time zone
    check_out: str | None = None
    note: str = Field("", max_length=300)


def _hhmm(dt: datetime | None, tz) -> str | None:
    return dt.astimezone(tz).strftime("%H:%M") if dt else None


def _record_out(r: AttendanceRecord | None, tz) -> dict | None:
    if r is None:
        return None
    return {"status": r.status, "check_in": _hhmm(r.check_in_at, tz), "check_out": _hhmm(r.check_out_at, tz), "source": r.source, "note": r.note, "marked_by": r.marked_by,
            "checkout_note": r.checkout_note}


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


_employed_on = employed_on


def _record(db: Session, tenant: str, member_id: str, d: date) -> AttendanceRecord | None:
    return db.scalar(select(AttendanceRecord).where(AttendanceRecord.tenant_id == tenant, AttendanceRecord.member_id == member_id, AttendanceRecord.work_date == d))


# ---- the company work week -------------------------------------------------------------------------------------------

def _settings_out(db: Session, user: CurrentUser) -> dict:
    off, tz = get_settings(db, user.tenant_id)
    h = get_hours(db, user.tenant_id)
    return {"weekly_off": sorted(off), "weekly_off_names": [WEEKDAYS[i] for i in sorted(off)], "timezone": tz, "work_start": h.start, "work_end": h.end,
            "lunch_minutes": h.lunch_minutes, "required_minutes": h.required_minutes, "target_minutes": h.target_minutes, "can_edit": user.can("settings.manage")}


@router.get("/attendance/settings")
def get_work_week(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    return _settings_out(db, user)


@router.put("/attendance/settings")
def set_work_week(b: SettingsIn, user: CurrentUser = Depends(require_cap("settings.manage")), db: Session = Depends(database.get_db)):
    """Only the company's administrator changes the work week and the working hours."""
    off = sorted(set(b.weekly_off))
    if any(not 0 <= d <= 6 for d in off):
        raise HTTPException(422, "Weekdays are numbered 0 (Monday) to 6 (Sunday).")
    if len(off) >= 7:
        raise HTTPException(422, "At least one day of the week must be a working day.")
    zone(b.timezone)
    current = get_hours(db, user.tenant_id)
    hours = validate_hours(b.work_start or current.start, b.work_end or current.end, current.lunch_minutes if b.lunch_minutes is None else b.lunch_minutes)
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == user.tenant_id))
    if row is None:
        row = AttendanceSettings(tenant_id=user.tenant_id)
        db.add(row)
    row.weekly_off, row.timezone = ",".join(str(d) for d in off), b.timezone
    row.work_start, row.work_end, row.lunch_minutes = hours.start, hours.end, hours.lunch_minutes
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "attendance.settings_changed", "attendance_settings", row.id, weekly_off=off, timezone=b.timezone,
                   work_start=hours.start, work_end=hours.end, lunch_minutes=hours.lunch_minutes)
    db.commit()
    return _settings_out(db, user)


# ---- the check-in button ---------------------------------------------------------------------------------------------

def _breaks(db: Session, tenant: str, member_id: str, first: date, last: date) -> dict[date, list[AttendanceBreak]]:
    out: dict[date, list[AttendanceBreak]] = {}
    for b in db.scalars(select(AttendanceBreak).where(AttendanceBreak.tenant_id == tenant, AttendanceBreak.member_id == member_id, AttendanceBreak.work_date >= first,
                                                      AttendanceBreak.work_date <= last).order_by(AttendanceBreak.start_at)).all():
        out.setdefault(b.work_date, []).append(b)
    return out


def _break_out(b: AttendanceBreak, tz) -> dict:
    return {"id": b.id, "start": _hhmm(b.start_at, tz), "end": _hhmm(b.end_at, tz), "note": b.note, "open": b.end_at is None}


def _today_view(db: Session, user: CurrentUser) -> dict:
    off, tzname = get_settings(db, user.tenant_id)
    tz, d = zone(tzname), today_in(tzname)
    hol = holidays_between(db, user.tenant_id, d, d)
    r = _record(db, user.tenant_id, user.member_id, d)
    brks = _breaks(db, user.tenant_id, user.member_id, d, d).get(d, [])
    now = datetime.now(timezone.utc)
    hours = get_hours(db, user.tenant_id)
    return {"date": d.isoformat(), "kind": day_kind(d, off, hol), "holiday_name": hol.get(d), "record": _record_out(r, tz),
            "check_in_at": r.check_in_at.isoformat() if r and r.check_in_at else None, "check_out_at": r.check_out_at.isoformat() if r and r.check_out_at else None,
            "now": now.isoformat(), "breaks": [_break_out(b, tz) for b in brks], "open_break": any(b.end_at is None for b in brks),
            "required_minutes": hours.required_minutes, "target_minutes": hours.target_minutes, "work_start": hours.start, "work_end": hours.end,
            "worked_minutes": worked_minutes(r.check_in_at, r.check_out_at, brks, now) if r else None}


@router.get("/attendance/today")
def today(user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    return _today_view(db, user)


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


def _checked_in_today(db: Session, user: CurrentUser, tzname: str) -> tuple[AttendanceRecord, date]:
    d = today_in(tzname)
    r = _record(db, user.tenant_id, user.member_id, d)
    if r is None or r.check_in_at is None:
        raise HTTPException(409, "You have not checked in today.")
    if r.check_out_at is not None:
        raise HTTPException(409, f"You already checked out today at {_hhmm(r.check_out_at, zone(tzname))}.")
    return r, d


@router.post("/attendance/check-out")
def check_out(b: CheckOutIn | None = None, user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    """Checking out before the full working hours needs a note. It records a normal day: only HR records a half day."""
    _, tzname = get_settings(db, user.tenant_id)
    tz = zone(tzname)
    r, d = _checked_in_today(db, user, tzname)
    brks = _breaks(db, user.tenant_id, user.member_id, d, d).get(d, [])
    if any(x.end_at is None for x in brks):
        raise HTTPException(409, "End your break before you check out.")
    now = datetime.now(timezone.utc)
    hours = get_hours(db, user.tenant_id)
    worked = worked_minutes(r.check_in_at, None, brks, now) or 0
    note = (b.note if b else "").strip()
    if worked < hours.required_minutes:
        if not note:
            raise HTTPException(422, f"You are leaving before the full working hours ({hours.required_minutes // 60} h {hours.required_minutes % 60:02d} min, "
                                     f"you have worked {worked // 60} h {worked % 60:02d} min). Enter a note to check out early.")
        r.checkout_note = note[:300]
    r.check_out_at = now
    db.commit()
    return _record_out(r, tz)


# ---- short breaks ------------------------------------------------------------------------------------------------------------

@router.post("/attendance/breaks/start", status_code=201)
def start_break(b: BreakStartIn | None = None, user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    _, tzname = get_settings(db, user.tenant_id)
    r, d = _checked_in_today(db, user, tzname)
    if any(x.end_at is None for x in _breaks(db, user.tenant_id, user.member_id, d, d).get(d, [])):
        raise HTTPException(409, "You are already on a break. End it first.")
    row = AttendanceBreak(tenant_id=user.tenant_id, member_id=user.member_id, work_date=d, start_at=datetime.now(timezone.utc), note=(b.note if b else "").strip()[:200])
    db.add(row)
    db.commit()
    return _break_out(row, zone(tzname))


@router.post("/attendance/breaks/end")
def end_break(user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    _, tzname = get_settings(db, user.tenant_id)
    _, d = _checked_in_today(db, user, tzname)
    open_ = [x for x in _breaks(db, user.tenant_id, user.member_id, d, d).get(d, []) if x.end_at is None]
    if not open_:
        raise HTTPException(409, "You are not on a break.")
    open_[0].end_at = datetime.now(timezone.utc)
    db.commit()
    return _break_out(open_[0], zone(tzname))


@router.post("/attendance/breaks", status_code=201)
def add_break(b: BreakIn, user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    """A break the person forgot to start: both times, today, between check-in and now (or check-out), not overlapping another break."""
    _, tzname = get_settings(db, user.tenant_id)
    tz, d = zone(tzname), today_in(tzname)
    r = _record(db, user.tenant_id, user.member_id, d)
    if r is None or r.check_in_at is None:
        raise HTTPException(409, "You have not checked in today.")
    start, end = _parse_time(b.start, d, tz), _parse_time(b.end, d, tz)
    if start is None or end is None or end <= start:
        raise HTTPException(422, "A break needs a start and an end time, and the end must be after the start.")
    limit = r.check_out_at or datetime.now(timezone.utc)
    if start < r.check_in_at or end > limit:
        raise HTTPException(422, "A break must be between your check-in and now (or your check-out).")
    for x in _breaks(db, user.tenant_id, user.member_id, d, d).get(d, []):
        if start < (x.end_at or limit) and end > x.start_at:
            raise HTTPException(409, "This break overlaps another break.")
    row = AttendanceBreak(tenant_id=user.tenant_id, member_id=user.member_id, work_date=d, start_at=start, end_at=end, note=b.note.strip()[:200])
    db.add(row)
    db.commit()
    return _break_out(row, tz)


@router.delete("/attendance/breaks/{break_id}", status_code=204)
def delete_break(break_id: str, user: CurrentUser = Depends(require_cap("attendance.checkin")), db: Session = Depends(database.get_db)):
    """A person removes a break they recorded by mistake, on the same day."""
    _, tzname = get_settings(db, user.tenant_id)
    row = db.scalar(select(AttendanceBreak).where(AttendanceBreak.tenant_id == user.tenant_id, AttendanceBreak.id == break_id, AttendanceBreak.member_id == user.member_id))
    if row is None:
        raise HTTPException(404, "Break not found.")
    if row.work_date != today_in(tzname):
        raise HTTPException(409, "Only today's breaks can be removed.")
    db.delete(row)
    db.commit()
    return Response(status_code=204)


# ---- viewing -------------------------------------------------------------------------------------------------------------

def _person_days(db: Session, user: CurrentUser, member_id: str, first: date, last: date) -> dict:
    """One person's days from first to last, for the month and week views. Hours are known for a finished day (checked in and out) and for today."""
    off, tzname = get_settings(db, user.tenant_id)
    tz, current = zone(tzname), today_in(tzname)
    visible = visible_ids(db, user, "attendance.view")
    if visible is not None and member_id not in visible:
        raise HTTPException(403, "Your role does not allow you to see this person's attendance.")
    member = _member_or_404(db, user.tenant_id, member_id)
    hol = holidays_between(db, user.tenant_id, first, last)
    recs = {r.work_date: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.tenant_id == user.tenant_id, AttendanceRecord.member_id == member_id,
                                                                            AttendanceRecord.work_date >= first, AttendanceRecord.work_date <= last)).all()}
    brks = _breaks(db, user.tenant_id, member_id, first, last)
    profile = _profile(db, user.tenant_id, member_id)
    leave = approved_leave_by_day(db, user.tenant_id, first, last, off, hol, {member_id}).get(member_id, {})
    now = datetime.now(timezone.utc)
    own = member_id == user.member_id and user.can("attendance.checkin")  # a person may ask to correct their own days; nobody else sees these fields
    latest: dict[date, AttendanceCorrection] = {}
    if own:
        for c in db.scalars(select(AttendanceCorrection).where(AttendanceCorrection.tenant_id == user.tenant_id, AttendanceCorrection.member_id == member_id,
                                                               AttendanceCorrection.work_date >= first, AttendanceCorrection.work_date <= last).order_by(AttendanceCorrection.created_at)).all():
            latest[c.work_date] = c
    days = []
    d = first
    while d <= last:
        r = recs.get(d)
        day_breaks = brks.get(d, [])
        corr = latest.get(d)
        known = r is not None and r.check_in_at is not None and (r.check_out_at is not None or d == current)
        days.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "kind": day_kind(d, off, hol), "holiday_name": hol.get(d),
                     "employed": _employed_on(profile, d), "record": _record_out(r, tz),
                     "worked_minutes": worked_minutes(r.check_in_at, r.check_out_at, day_breaks, now) if known else None,
                     "break_minutes": int(sum(((b.end_at or now) - b.start_at).total_seconds() for b in day_breaks) // 60),
                     "breaks": [_break_out(b, tz) for b in day_breaks],
                     "leave": {"fraction": leave[d][0], "paid": leave[d][1], "type": leave[d][2]} if d in leave else None,
                     "can_correct": own and not (corr and corr.status == "pending") and not cx.can_request(
                         {"exists": r is not None, "status": r.status if r else "", "check_out": r.check_out_at if r else None}, d, current, _employed_on(profile, d)),
                     "correction": {"id": corr.id, "status": corr.status, "decision_note": corr.decision_note} if corr else None})
        d += timedelta(days=1)
    return {"today": current.isoformat(), "member": {"id": member.id, "name": member.name or member.email, "email": member.email}, "days": days}


@router.get("/attendance")
def month_for_person(month: str = "", member_id: str = "", user: CurrentUser = Depends(require_cap("attendance.view")), db: Session = Depends(database.get_db)):
    """One person's month, day by day. Defaults to the signed-in person and the current month."""
    _, tzname = get_settings(db, user.tenant_id)
    first, last = month_bounds(month or today_in(tzname).strftime("%Y-%m"))
    return {"month": first.strftime("%Y-%m"), **_person_days(db, user, member_id or user.member_id, first, last)}


@router.get("/attendance/week")
def week_for_person(date_: str = Query("", alias="date"), member_id: str = "", user: CurrentUser = Depends(require_cap("attendance.view")), db: Session = Depends(database.get_db)):
    """The Monday-to-Sunday week that contains `date` (default today). A date in the future is refused; the days after today in the current week are listed empty."""
    _, tzname = get_settings(db, user.tenant_id)
    current = today_in(tzname)
    day = _day_or_422(date_) if date_ else current
    if day > current:
        raise HTTPException(422, "Future dates cannot be selected.")
    first = day - timedelta(days=day.weekday())
    last = first + timedelta(days=6)
    return {"week_start": first.isoformat(), "week_end": last.isoformat(), "can_go_next": last < current, **_person_days(db, user, member_id or user.member_id, first, last)}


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
