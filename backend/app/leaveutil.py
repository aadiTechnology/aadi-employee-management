"""Approved leave as it affects attendance counts and payroll: which working days a person is on leave, and for how much of the day."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LeaveRequest, LeaveType
from app.workcalendar import day_kind


def approved_leave_by_day(db: Session, tenant: str, first: date, last: date, weekly_off: set[int], holidays: dict[date, str],
                          member_ids: set[str] | None = None) -> dict[str, dict[date, tuple[float, bool, str]]]:
    """{member_id: {date: (fraction of the day, paid?, leave type name)}} for approved leave, on working days only, within first..last."""
    stmt = (select(LeaveRequest, LeaveType).join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
            .where(LeaveRequest.tenant_id == tenant, LeaveRequest.status == "approved", LeaveRequest.start_date <= last, LeaveRequest.end_date >= first))
    if member_ids is not None:
        stmt = stmt.where(LeaveRequest.member_id.in_(member_ids))
    out: dict[str, dict[date, tuple[float, bool, str]]] = {}
    for req, lt in db.execute(stmt).all():
        d = max(req.start_date, first)
        while d <= min(req.end_date, last):
            if day_kind(d, weekly_off, holidays) == "working":
                out.setdefault(req.member_id, {})[d] = (0.5 if req.half_day else 1.0, lt.paid, lt.name)
            d += timedelta(days=1)
    return out
