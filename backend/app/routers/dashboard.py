"""Dashboard: hours worked against the target hours, for a week and for a month.

Per day (see app/hours.py for the hours themselves):
- Target = the company's target hours (day length minus the standard lunch and tea time) on a working day the person was employed, minus the part of the day
  taken as approved leave. Weekly offs, holidays, days before joining or after leaving, and full leave days have no target.
- Actual = hours worked (check-out - check-in - recorded breaks) minus the standard lunch and tea time, never below zero. Today counts up to now.
- A day HR marked without times counts as the target for "present", half of it for "half day", nothing for "absent".
- A day with a check-in and no check-out that has passed counts nothing and is reported (missing_checkout_days) so the person can ask HR to correct it.
- Hours worked on a weekly off or a holiday count as actual (extra) and add nothing to the target.
- A day that has an attendance record is counted from the record, not as leave (the same rule as the attendance summary and payroll)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db as database
from app.auth import CurrentUser, require_cap
from app.hours import WorkHours, get_hours, worked_minutes
from app.leaveutil import approved_leave_by_day
from app.models import AttendanceRecord
from app.routers.attendance import _breaks, _employed_on, _member_or_404, _profile
from app.workcalendar import day_kind, get_settings, holidays_between, month_bounds, today_in, visible_ids

router = APIRouter(tags=["dashboard"])


def _period(db: Session, tenant: str, member_id: str, first: date, last: date, today: date, hours: WorkHours, off: set[int]) -> dict:
    hol = holidays_between(db, tenant, first, last)
    profile = _profile(db, tenant, member_id)
    leave = approved_leave_by_day(db, tenant, first, last, off, hol, {member_id}).get(member_id, {})
    recs = {r.work_date: r for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.tenant_id == tenant, AttendanceRecord.member_id == member_id,
                                                                            AttendanceRecord.work_date >= first, AttendanceRecord.work_date <= last)).all()}
    brks = _breaks(db, tenant, member_id, first, last)
    now = datetime.now(timezone.utc)
    target_full = target_to_date = actual = 0.0
    working = leave_days = 0.0
    holiday_days = off_days = missing = 0
    d = first
    while d <= last:
        kind = day_kind(d, off, hol)
        employed = _employed_on(profile, d)
        r = recs.get(d)
        f = leave[d][0] if (d in leave and r is None) else 0.0
        target = hours.target_minutes * (1 - f) if (kind == "working" and employed) else 0.0
        if employed:
            if kind == "working":
                working += 1 - f
                leave_days += f
            elif kind == "holiday":
                holiday_days += 1
            else:
                off_days += 1
        if r is not None and employed:
            if r.check_in_at is not None:
                if r.check_out_at is not None or d == today:
                    w = worked_minutes(r.check_in_at, r.check_out_at, brks.get(d, []), now) or 0
                    actual += max(w - hours.lunch_minutes, 0)
                else:
                    missing += 1
            elif r.status == "present":
                actual += target
            elif r.status == "half_day":
                actual += target / 2
        target_full += target
        if d <= today:
            target_to_date += target
        d += timedelta(days=1)
    return {"start": first.isoformat(), "end": last.isoformat(), "target_minutes": round(target_full), "target_to_date_minutes": round(target_to_date),
            "actual_minutes": round(actual), "balance_minutes": round(actual - target_to_date), "working_days": working, "holiday_days": holiday_days,
            "leave_days": leave_days, "weekly_off_days": off_days, "missing_checkout_days": missing}


@router.get("/dashboard/hours")
def hours_dashboard(date_: str = Query("", alias="date"), member_id: str = "", user: CurrentUser = Depends(require_cap("attendance.view")), db: Session = Depends(database.get_db)):
    """The week (Monday to Sunday) and the month that contain `date` (default today; the future is refused), for the signed-in person or, within the
    role's attendance visibility, someone else."""
    off, tzname = get_settings(db, user.tenant_id)
    today = today_in(tzname)
    try:
        day = date.fromisoformat(date_) if date_ else today
    except ValueError:
        raise HTTPException(422, "The date must look like 2026-12-31.") from None
    if day > today:
        raise HTTPException(422, "Future dates cannot be selected.")
    member_id = member_id or user.member_id
    visible = visible_ids(db, user, "attendance.view")
    if visible is not None and member_id not in visible:
        raise HTTPException(403, "Your role does not allow you to see this person's attendance.")
    member = _member_or_404(db, user.tenant_id, member_id)
    hours = get_hours(db, user.tenant_id)
    w_first = day - timedelta(days=day.weekday())
    m_first, m_last = month_bounds(day.strftime("%Y-%m"))
    return {"as_of": day.isoformat(), "today": today.isoformat(), "member": {"id": member.id, "name": member.name or member.email},
            "hours": {"required_minutes": hours.required_minutes, "target_minutes": hours.target_minutes, "lunch_minutes": hours.lunch_minutes, "work_start": hours.start, "work_end": hours.end},
            "week": _period(db, user.tenant_id, member_id, w_first, w_first + timedelta(days=6), today, hours, off),
            "month": _period(db, user.tenant_id, member_id, m_first, m_last, today, hours, off)}
