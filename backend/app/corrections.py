"""Attendance corrections: the rules and the helpers (the API is in app/routers/attendance_corrections.py).

An employee may ask to correct their own day, once it is finished (after check-out for today), for the last WINDOW_DAYS days. The request keeps what the
system captured (orig_*) next to what the employee wants (new_*); an approver (HR, or the person's manager) decides. Only an approved correction changes the
day, so hours, the dashboard and payroll keep using the system times until then."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.hours import worked_minutes
from app.models import AttendanceBreak, AttendanceCorrection, AttendanceRecord

WINDOW_DAYS = 7
MAX_BREAKS = 20


def hhmm(dt: datetime | None, tz) -> str | None:
    return dt.astimezone(tz).strftime("%H:%M") if dt else None


def at(d: date, value: str, tz) -> datetime:
    try:
        h, m = (int(x) for x in value.split(":"))
        return datetime.combine(d, time(h, m), tzinfo=tz).astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "Times must look like 09:30.") from None


def day_breaks(db: Session, tenant: str, member_id: str, d: date, tz) -> list[dict]:
    rows = db.scalars(select(AttendanceBreak).where(AttendanceBreak.tenant_id == tenant, AttendanceBreak.member_id == member_id,
                                                    AttendanceBreak.work_date == d).order_by(AttendanceBreak.start_at)).all()
    return [{"start": hhmm(b.start_at, tz), "end": hhmm(b.end_at, tz), "note": b.note} for b in rows]


def snapshot(db: Session, tenant: str, member_id: str, d: date, tz) -> dict:
    """What the system holds for the day now: the record (if any) and its breaks."""
    r = db.scalar(select(AttendanceRecord).where(AttendanceRecord.tenant_id == tenant, AttendanceRecord.member_id == member_id, AttendanceRecord.work_date == d))
    return {"exists": r is not None, "status": r.status if r else "", "check_in": r.check_in_at if r else None, "check_out": r.check_out_at if r else None,
            "breaks": day_breaks(db, tenant, member_id, d, tz)}


def can_request(snap: dict, d: date, today: date, employed: bool) -> str:
    """"" when the day may be corrected by its owner, otherwise the reason it may not."""
    if d > today or d < today - timedelta(days=WINDOW_DAYS):
        return f"You can ask to correct the last {WINDOW_DAYS} days only."
    if not employed:
        return "This date is outside your employment dates."
    if snap["exists"] and snap["status"] != "present":
        return "HR marked this day as " + snap["status"].replace("_", " ") + ". Ask HR to change it."
    if d == today and not (snap["exists"] and snap["check_out"] is not None):
        return "You can correct today after you check out."
    return ""


def clean_breaks(items, d: date, tz, cin: datetime, cout: datetime) -> list[dict]:
    """Checks the proposed breaks (inside the working time, in order, not overlapping) and returns them as plain HH:MM dicts."""
    if len(items) > MAX_BREAKS:
        raise HTTPException(422, f"At most {MAX_BREAKS} breaks.")
    out, last_end = [], None
    for b in sorted(items, key=lambda x: x.start):
        s, e = at(d, b.start, tz), at(d, b.end, tz)
        if e <= s:
            raise HTTPException(422, "A break must end after it starts.")
        if s < cin or e > cout:
            raise HTTPException(422, "Breaks must be inside the time between check-in and check-out.")
        if last_end is not None and s < last_end:
            raise HTTPException(422, "Breaks cannot overlap.")
        last_end = e
        out.append({"start": b.start, "end": b.end, "note": (b.note or "").strip()[:200]})
    return out


def _break_objects(items: list[dict], d: date, tz, now: datetime):
    return [SimpleNamespace(start_at=at(d, b["start"], tz), end_at=at(d, b["end"], tz) if b.get("end") else None) for b in items]


def block(check_in: datetime | None, check_out: datetime | None, breaks: list[dict], d: date, tz, now: datetime, exists: bool = True) -> dict:
    objs = _break_objects(breaks, d, tz, now)
    brk = int(sum((((x.end_at or now) - x.start_at).total_seconds()) for x in objs) // 60)
    return {"exists": exists, "check_in": hhmm(check_in, tz), "check_out": hhmm(check_out, tz), "breaks": breaks, "break_minutes": brk,
            "worked_minutes": worked_minutes(check_in, check_out, objs, now) if check_in and check_out else None}


def same_day_state(snap: dict, c: AttendanceCorrection, tz) -> bool:
    """Whether the day still holds what the request was made against (nobody, such as HR, changed it since)."""
    return (snap["exists"] == c.orig_exists and snap["status"] == c.orig_status and snap["check_in"] == c.orig_check_in and snap["check_out"] == c.orig_check_out
            and snap["breaks"] == (c.orig_breaks or []))
