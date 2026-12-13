"""Working out one month's pay from attendance and approved leave. No other inputs: base salary, attendance and leave only (no PF, ESI, PT or TDS).

For each person with a salary in force on the last day of the month:
    employed working days = the company's working days (not weekly offs, not holidays) that fall inside their employment dates
    unpaid days, counted over those days:
        a day with an attendance record: present 0, half day 0.5, absent 1       (the record wins over leave)
        a day with no record:            approved paid leave covers its fraction of the day, approved unpaid leave covers none of it,
                                         and whatever is left is "not marked" and counts as unpaid
    payable days  = employed working days - unpaid days
    earned        = monthly base x payable days / the company's working days in the whole month   (so a person who joined mid-month is paid for the days
                    since joining, and a person employed all month with no unpaid days gets the full base)
    loss of pay   = monthly base x unpaid days / working days of the month (what unpaid days cost; shown on the payslip for information)
Amounts are rounded to 2 decimals, half up. Figures are kept on the line so a payslip can always be explained.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.leaveutil import approved_leave_by_day
from app.models import AttendanceRecord, Designation, EmployeeProfile, SalaryStructure
from app.org import M
from app.workcalendar import day_kind, employed_on, get_settings, holidays_between, month_bounds

CENT = Decimal("0.01")


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def salary_on(db: Session, tenant: str, member_id: str, day: date) -> SalaryStructure | None:
    return db.scalar(select(SalaryStructure).where(SalaryStructure.tenant_id == tenant, SalaryStructure.member_id == member_id, SalaryStructure.effective_from <= day)
                     .order_by(SalaryStructure.effective_from.desc()).limit(1))


def compute_month(db: Session, tenant: str, month: str) -> dict:
    """{'month_working_days', 'lines': [...], 'missing_salary': [names]} for every person employed at any time in the month."""
    first, last = month_bounds(month)
    off, _ = get_settings(db, tenant)
    hol = holidays_between(db, tenant, first, last)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    working = [d for d in days if day_kind(d, off, hol) == "working"]
    members = db.scalars(select(M.Member).where(M.Member.tenant_id == tenant).order_by(M.Member.name, M.Member.email)).all()
    profiles = {p.member_id: p for p in db.scalars(select(EmployeeProfile).where(EmployeeProfile.tenant_id == tenant)).all()}
    designations = {d.id: d.name for d in db.scalars(select(Designation).where(Designation.tenant_id == tenant)).all()}
    recs: dict[str, dict[date, AttendanceRecord]] = {}
    for r in db.scalars(select(AttendanceRecord).where(AttendanceRecord.tenant_id == tenant, AttendanceRecord.work_date >= first, AttendanceRecord.work_date <= last)).all():
        recs.setdefault(r.member_id, {})[r.work_date] = r
    leave_all = approved_leave_by_day(db, tenant, first, last, off, hol)
    lines, missing = [], []
    for m in members:
        prof = profiles.get(m.id)
        if prof is not None and ((prof.joining_date and prof.joining_date > last) or (prof.exit_date and prof.exit_date < first)):
            continue  # not employed at any time in this month
        if m.status == "suspended" and not (prof and prof.exit_date):
            continue
        sal = salary_on(db, tenant, m.id, last)
        if sal is None:
            missing.append(m.name or m.email)
            continue
        mine, leave = recs.get(m.id, {}), leave_all.get(m.id, {})
        employed = [d for d in working if employed_on(prof, d)]
        unpaid = unmarked = 0.0
        for d in employed:
            r = mine.get(d)
            if r is not None:
                unpaid += {"present": 0.0, "half_day": 0.5, "absent": 1.0}.get(r.status, 0.0)
                continue
            frac, paid = (leave[d][0], leave[d][1]) if d in leave else (0.0, True)
            unpaid += 1 - (frac if paid else 0.0)
            unmarked += 1 - frac
        counts = lambda s: float(sum(1 for r in mine.values() if r.status == s))  # noqa: E731
        employed_set = set(employed)
        paid_leave = sum(v[0] for d, v in leave.items() if v[1] and d in employed_set and d not in mine)
        unpaid_leave = sum(v[0] for d, v in leave.items() if not v[1] and d in employed_set and d not in mine)
        base = sal.monthly_base
        denominator = Decimal(len(working))
        earned = money(base * Decimal(str(len(employed) - unpaid)) / denominator) if denominator else Decimal("0.00")
        earned = min(max(earned, Decimal("0.00")), base)
        lines.append({"member_id": m.id, "name": m.name or m.email, "employee_code": prof.employee_code if prof else "", "designation": designations.get(prof.designation_id, "") if prof and prof.designation_id else "",
                      "monthly_base": base, "employed_working_days": float(len(employed)), "present": counts("present"), "half_day": counts("half_day"), "absent": counts("absent"),
                      "unmarked": unmarked, "leave_paid": paid_leave, "leave_unpaid": unpaid_leave, "unpaid_days": unpaid, "earned": earned,
                      "loss_of_pay": money(base * Decimal(str(unpaid)) / denominator) if denominator else Decimal("0.00"), "net_pay": earned})
    return {"month_working_days": len(working), "lines": lines, "missing_salary": missing}
