"""Working hours: the company's day (start, end, the standard lunch and tea time) and the hours a person has worked.

Required time on the site = end - start (09:00 to 19:00 is 10 hours). The target is that minus the standard lunch and tea time (1 hour: 9 hours), which is not
recorded. Hours worked = check-out - check-in - the breaks the person recorded. A person has done the full day when hours worked reach the required time,
because the standard lunch and tea time is inside both numbers. Pay does not use hours (see payrollcalc.py); the dashboard and the check-out rule do."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DEFAULT_LUNCH_MINUTES, DEFAULT_WORK_END, DEFAULT_WORK_START, AttendanceBreak, AttendanceSettings


def to_minutes(value: str) -> int:
    """'09:30' -> 570. Raises ValueError for anything else."""
    h, m = value.split(":")
    if len(h) != 2 or len(m) != 2:
        raise ValueError(value)
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(value)
    return h * 60 + m


@dataclass(frozen=True)
class WorkHours:
    start: str = DEFAULT_WORK_START
    end: str = DEFAULT_WORK_END
    lunch_minutes: int = DEFAULT_LUNCH_MINUTES

    @property
    def required_minutes(self) -> int:
        return to_minutes(self.end) - to_minutes(self.start)

    @property
    def target_minutes(self) -> int:
        return max(self.required_minutes - self.lunch_minutes, 0)


def get_hours(db: Session, tenant: str) -> WorkHours:
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == tenant))
    return WorkHours(row.work_start, row.work_end, row.lunch_minutes) if row else WorkHours()


def validate_hours(start: str, end: str, lunch_minutes: int) -> WorkHours:
    try:
        s, e = to_minutes(start), to_minutes(end)
    except (ValueError, AttributeError):
        raise HTTPException(422, "Start and end times must look like 09:00.") from None
    if e <= s:
        raise HTTPException(422, "The end time must be after the start time.")
    if not 0 <= lunch_minutes <= 240:
        raise HTTPException(422, "Lunch and tea time must be between 0 and 240 minutes.")
    if lunch_minutes >= e - s:
        raise HTTPException(422, "Lunch and tea time must be shorter than the working day.")
    return WorkHours(start, end, lunch_minutes)


def break_seconds(breaks: list[AttendanceBreak], start: datetime, end: datetime) -> float:
    """Seconds of break inside [start, end]; an open break counts until `end`."""
    total = 0.0
    for b in breaks:
        b_end = b.end_at or end
        lo, hi = max(b.start_at, start), min(b_end, end)
        if hi > lo:
            total += (hi - lo).total_seconds()
    return total


def worked_minutes(check_in: datetime | None, check_out: datetime | None, breaks: list[AttendanceBreak], now: datetime) -> int | None:
    """Minutes worked, or None when it is not known: no check-in, or a check-in with no check-out on a day that has passed (caller decides; see worked_for_day)."""
    if check_in is None:
        return None
    end = check_out or now
    return max(int(((end - check_in).total_seconds() - break_seconds(breaks, check_in, end)) // 60), 0)
