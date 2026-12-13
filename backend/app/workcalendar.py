"""What kind of day a date is for a company, and who may see whose attendance. Payroll (a later sprint) counts working days with the same rules."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import DEFAULT_TIMEZONE, DEFAULT_WEEKLY_OFF, AttendanceSettings, Holiday
from app.org import M


def get_settings(db: Session, tenant: str) -> tuple[set[int], str]:
    """(weekly off weekdays with Monday = 0, time zone name); the company's defaults until someone changes them."""
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == tenant))
    off, tz = (row.weekly_off, row.timezone) if row else (DEFAULT_WEEKLY_OFF, DEFAULT_TIMEZONE)
    return {int(x) for x in off.split(",") if x.strip() != ""}, tz


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise HTTPException(422, f"'{name}' is not a known time zone.") from None


def today_in(tz_name: str) -> date:
    return datetime.now(zone(tz_name)).date()


def holidays_between(db: Session, tenant: str, start: date, end: date) -> dict[date, str]:
    rows = db.scalars(select(Holiday).where(Holiday.tenant_id == tenant, Holiday.holiday_date >= start, Holiday.holiday_date <= end)).all()
    return {h.holiday_date: h.name for h in rows}


def day_kind(d: date, weekly_off: set[int], holidays: dict[date, str]) -> str:
    """'holiday', 'weekly_off' or 'working'. A holiday that falls on a weekly off is shown as the holiday."""
    if d in holidays:
        return "holiday"
    return "weekly_off" if d.weekday() in weekly_off else "working"


def month_bounds(month: str) -> tuple[date, date]:
    try:
        y, m = (int(x) for x in month.split("-"))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        raise HTTPException(422, "Month must look like 2026-12.") from None
    if not 2000 <= y <= 2100:
        raise HTTPException(422, "Month must look like 2026-12.")
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return first, nxt - timedelta(days=1)


def visible_ids(db: Session, user: CurrentUser, cap: str) -> set[str] | None:
    """Which member ids this person may see under a scoped capability: None = everyone; otherwise their own id, plus their reports for the team scope."""
    scope = user.access.scope(cap)
    if scope is None:
        raise HTTPException(403, "Your role does not allow this action.")
    if scope == "all":
        return None
    mine = {user.member_id}
    if scope == "team":
        mine |= set(db.scalars(select(M.Member.id).where(M.Member.tenant_id == user.tenant_id, M.Member.manager_id == user.member_id)).all())
    return mine


def employed_on(profile, d: date) -> bool:
    """Whether the person's employment dates (joining and exit, when set) include this day."""
    if profile is None:
        return True
    return (profile.joining_date is None or d >= profile.joining_date) and (profile.exit_date is None or d <= profile.exit_date)
