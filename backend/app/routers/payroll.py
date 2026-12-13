"""Salary, the monthly payroll run and payslips. How the pay is worked out is explained in app/payrollcalc.py.

Who may do what: payroll.manage sets salaries, calculates and finalises runs; payroll.view:all sees every salary and payslip; payroll.view:own sees only the
person's own salary history and their own payslips, and only once a run is final."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import db as database
from app.auth import CurrentUser, current_user, require_cap
from app.models import AttendanceSettings, PayrollLine, PayrollRun, SalaryStructure, utcnow
from app.notify import notify
from app.org import CATALOG, M
from app.payrollcalc import compute_month, money
from app import sharedsvc
from app.payslip import build_payslip, month_title
from app.workcalendar import get_settings, month_bounds, today_in

router = APIRouter(tags=["payroll"])

MAX_MONTHLY_BASE = Decimal("10000000")


class SalaryIn(BaseModel):
    effective_from: dt.date
    monthly_base: Decimal
    note: str = Field("", max_length=300)


class SettingsIn(BaseModel):
    company_name: str = Field(max_length=120)


class RunIn(BaseModel):
    month: str


class FinalizeIn(BaseModel):
    confirm_unmarked: bool = False


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def _num(x) -> float:
    return float(x)


def _salary_out(s: SalaryStructure) -> dict:
    return {"effective_from": s.effective_from.isoformat(), "monthly_base": _num(s.monthly_base), "note": s.note, "set_by": s.set_by}


def _line_out(l: PayrollLine) -> dict:
    return {"member_id": l.member_id, "name": l.name, "employee_code": l.employee_code, "designation": l.designation, "monthly_base": _num(l.monthly_base),
            "employed_working_days": l.employed_working_days, "present": l.present, "half_day": l.half_day, "absent": l.absent, "unmarked": l.unmarked,
            "leave_paid": l.leave_paid, "leave_unpaid": l.leave_unpaid, "unpaid_days": l.unpaid_days, "payable_days": l.employed_working_days - l.unpaid_days,
            "earned": _num(l.earned), "loss_of_pay": _num(l.loss_of_pay), "net_pay": _num(l.net_pay)}


def _run_head(r: PayrollRun) -> dict:
    return {"month": r.month, "status": r.status, "month_working_days": r.month_working_days, "company_name": r.company_name,
            "calculated_at": r.calculated_at.isoformat() if r.calculated_at else None, "finalised_at": r.finalised_at.isoformat() if r.finalised_at else None,
            "finalised_by": r.finalised_by}


def _company_name(db: Session, tenant: str) -> str:
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == tenant))
    return row.company_name if row else ""


def _get_run(db: Session, tenant: str, month: str, lock: bool = False) -> PayrollRun | None:
    month_bounds(month)  # 422 on a bad month
    stmt = select(PayrollRun).where(PayrollRun.tenant_id == tenant, PayrollRun.month == month)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def _calculate(db: Session, user: CurrentUser, run: PayrollRun) -> dict:
    """Recalculate a draft run from attendance and leave as they are now, replacing its lines."""
    result = compute_month(db, user.tenant_id, run.month)
    db.execute(delete(PayrollLine).where(PayrollLine.run_id == run.id))
    for l in result["lines"]:
        db.add(PayrollLine(tenant_id=user.tenant_id, run_id=run.id, **l))
    run.month_working_days, run.company_name, run.calculated_at = result["month_working_days"], _company_name(db, user.tenant_id), utcnow()
    db.flush()
    return result


def _detail(db: Session, user: CurrentUser, run: PayrollRun, missing: list[str] | None = None) -> dict:
    lines = db.scalars(select(PayrollLine).where(PayrollLine.run_id == run.id).order_by(PayrollLine.name)).all()
    full = user.access.scope("payroll.view") == "all"
    if not full:
        lines = [l for l in lines if l.member_id == user.member_id]
    out = {**_run_head(run), "lines": [_line_out(l) for l in lines]}
    if full:
        out["total_net_pay"] = _num(sum((l.net_pay for l in lines), Decimal("0")))
        out["people_with_unmarked_days"] = sum(1 for l in lines if l.unmarked > 0)
        if run.status == "draft":
            out["missing_salary"] = missing if missing is not None else compute_month(db, user.tenant_id, run.month)["missing_salary"]
    return out


def _member(db: Session, tenant: str, member_id: str):
    m = db.scalar(select(M.Member).where(M.Member.tenant_id == tenant, M.Member.id == member_id))
    if m is None:
        raise HTTPException(404, "Employee not found.")
    return m


def _can_see_person(user: CurrentUser, member_id: str) -> bool:
    scope = user.access.scope("payroll.view")
    return scope == "all" or (scope == "own" and member_id == user.member_id)


# ---- company name and salaries -------------------------------------------------------------------------------------------------

@router.get("/payroll/settings")
def get_payroll_settings(user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    return {"company_name": _company_name(db, user.tenant_id)}


@router.put("/payroll/settings")
def set_payroll_settings(b: SettingsIn, user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    name = b.company_name.strip()[:120]
    row = db.scalar(select(AttendanceSettings).where(AttendanceSettings.tenant_id == user.tenant_id))
    if row is None:
        off, tz = get_settings(db, user.tenant_id)
        row = AttendanceSettings(tenant_id=user.tenant_id, weekly_off=",".join(str(d) for d in sorted(off)), timezone=tz)
        db.add(row)
    row.company_name = name
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "payroll.company_name_set", "attendance_settings", row.id, company_name=name)
    db.commit()
    return {"company_name": name}


@router.get("/payroll/salaries")
def list_salaries(user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    """Everyone with the salary in force today (payroll.view:all), or just the person themselves."""
    if user.access.scope("payroll.view") != "all":
        raise HTTPException(403, "Your role does not allow this action.")
    today = today_in(get_settings(db, user.tenant_id)[1])
    members = db.scalars(select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.status != "suspended").order_by(M.Member.name, M.Member.email)).all()
    rows = db.scalars(select(SalaryStructure).where(SalaryStructure.tenant_id == user.tenant_id).order_by(SalaryStructure.effective_from)).all()
    latest: dict[str, SalaryStructure] = {}
    for s in rows:
        if s.effective_from <= today:
            latest[s.member_id] = s
    return {"people": [{"member_id": m.id, "name": m.name or m.email, "email": m.email, "current": _salary_out(latest[m.id]) if m.id in latest else None} for m in members]}


@router.get("/payroll/salary/{member_id}")
def salary_history(member_id: str, user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    if not _can_see_person(user, member_id):
        raise HTTPException(403, "Your role does not allow you to see this person's salary.")
    _member(db, user.tenant_id, member_id)
    rows = db.scalars(select(SalaryStructure).where(SalaryStructure.tenant_id == user.tenant_id, SalaryStructure.member_id == member_id)
                      .order_by(SalaryStructure.effective_from.desc())).all()
    return {"history": [_salary_out(s) for s in rows]}


@router.put("/payroll/salary/{member_id}")
def set_salary(member_id: str, b: SalaryIn, user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    _member(db, user.tenant_id, member_id)
    if not Decimal("0") < b.monthly_base <= MAX_MONTHLY_BASE:
        raise HTTPException(422, "The monthly base salary must be above zero and at most 10,000,000.")
    if b.monthly_base.as_tuple().exponent < -2:
        raise HTTPException(422, "Use at most two decimal places.")
    today = today_in(get_settings(db, user.tenant_id)[1])
    if b.effective_from > today + dt.timedelta(days=366):
        raise HTTPException(422, "The date is more than a year ahead.")
    locked = db.scalar(select(func.count()).select_from(PayrollRun).where(PayrollRun.tenant_id == user.tenant_id, PayrollRun.status == "final",
                                                                         PayrollRun.month >= b.effective_from.strftime("%Y-%m")))
    if locked:
        raise HTTPException(409, "A payroll run from that month on is already final. Reopen it first, or choose a later date.")
    row = db.scalar(select(SalaryStructure).where(SalaryStructure.tenant_id == user.tenant_id, SalaryStructure.member_id == member_id,
                                                  SalaryStructure.effective_from == b.effective_from))
    if row is None:
        row = SalaryStructure(tenant_id=user.tenant_id, member_id=member_id, effective_from=b.effective_from, monthly_base=money(b.monthly_base))
        db.add(row)
    row.monthly_base, row.note, row.set_by = money(b.monthly_base), b.note.strip()[:300], user.email or user.user_id
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "salary.set", "salary", row.id, member_id=member_id, effective_from=b.effective_from.isoformat())
    db.commit()
    return _salary_out(row)


# ---- runs ----------------------------------------------------------------------------------------------------------------------

@router.get("/payroll/runs")
def list_runs(user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    full = user.access.scope("payroll.view") == "all"
    stmt = select(PayrollRun).where(PayrollRun.tenant_id == user.tenant_id)
    if not full:
        stmt = stmt.where(PayrollRun.status == "final")
    runs = db.scalars(stmt.order_by(PayrollRun.month.desc())).all()
    return {"runs": [_run_head(r) for r in runs]}


@router.post("/payroll/runs", status_code=201)
def calculate_run(b: RunIn, user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    """Create the month's draft, or recalculate it from attendance and leave as they are now."""
    month_bounds(b.month)
    run = _get_run(db, user.tenant_id, b.month, lock=True)
    if run is not None and run.status == "final":
        raise HTTPException(409, "This month is final. Reopen it to recalculate.")
    if run is None:
        run = PayrollRun(tenant_id=user.tenant_id, month=b.month)
        db.add(run)
        db.flush()
    result = _calculate(db, user, run)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "payroll.calculated", "payroll_run", run.id, month=b.month, people=len(result["lines"]))
    db.commit()
    _store_payslips(db, run)
    return _detail(db, user, run, result["missing_salary"])


@router.get("/payroll/runs/{month}")
def get_run(month: str, user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    run = _get_run(db, user.tenant_id, month)
    full = user.access.scope("payroll.view") == "all"
    if run is None or (not full and run.status != "final"):
        raise HTTPException(404, "There is no payroll for this month.")
    return _detail(db, user, run)


@router.post("/payroll/runs/{month}/finalize")
def finalize(month: str, b: FinalizeIn, user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    run = _get_run(db, user.tenant_id, month, lock=True)
    if run is None:
        raise HTTPException(404, "Calculate this month first.")
    if run.status == "final":
        raise HTTPException(409, "This month is already final.")
    _, last = month_bounds(month)
    if last >= today_in(get_settings(db, user.tenant_id)[1]):
        raise HTTPException(409, "This month has not ended yet. Finalise it after its last day.")
    result = _calculate(db, user, run)  # work it out again now, so the frozen figures are current
    if not result["lines"]:
        raise HTTPException(422, "There is nobody to pay: set salaries first.")
    unmarked = [l["name"] for l in result["lines"] if l["unmarked"] > 0]
    if unmarked and not b.confirm_unmarked:
        db.rollback()
        raise HTTPException(409, f"{len(unmarked)} person(s) have days with no attendance or leave ({', '.join(unmarked[:5])}{'...' if len(unmarked) > 5 else ''}). "
                                 "Those days are counted as unpaid. Mark them first, or finalise with confirmation.")
    run.status, run.finalised_at, run.finalised_by = "final", utcnow(), user.email or user.user_id
    for l in result["lines"]:
        notify(db, user.tenant_id, l["member_id"], "payslip.ready", f"Your payslip for {month_title(month)} is ready.", month)
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "payroll.finalised", "payroll_run", run.id, month=month, people=len(result["lines"]))
    db.commit()
    return _detail(db, user, run, result["missing_salary"])


@router.post("/payroll/runs/{month}/reopen")
def reopen(month: str, user: CurrentUser = Depends(require_cap("payroll.manage")), db: Session = Depends(database.get_db)):
    run = _get_run(db, user.tenant_id, month, lock=True)
    if run is None or run.status != "final":
        raise HTTPException(409, "Only a final month can be reopened.")
    run.status, run.finalised_at, run.finalised_by = "draft", None, ""
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "payroll.reopened", "payroll_run", run.id, month=month)
    db.commit()
    _drop_stored_payslips(db, run)
    return _detail(db, user, run)


def _slip_ref(run: PayrollRun, member_id: str) -> str:
    return f"payslip:{run.month}:{member_id}"


def _store_payslips(db: Session, run: PayrollRun) -> None:
    """Keeps each payslip PDF in the shared Document service (best effort: if it is off or down, payslips are still generated on demand)."""
    svc = sharedsvc.current
    if svc is None or not svc.document_enabled:
        return
    for line in db.scalars(select(PayrollLine).where(PayrollLine.run_id == run.id)).all():
        pdf = build_payslip(run.company_name, run.month, line, run.month_working_days)
        svc.store_document(run.tenant_id, f"payslip-{run.month}-{line.employee_code or 'employee'}.pdf", pdf, "application/pdf", _slip_ref(run, line.member_id))


def _drop_stored_payslips(db: Session, run: PayrollRun) -> None:
    """A reopened month will be recalculated, so its stored payslips would be wrong: remove them."""
    svc = sharedsvc.current
    if svc is None or not svc.document_enabled:
        return
    for line in db.scalars(select(PayrollLine).where(PayrollLine.run_id == run.id)).all():
        svc.delete_documents(run.tenant_id, _slip_ref(run, line.member_id))


# ---- payslips -------------------------------------------------------------------------------------------------------------------

def _final_line(db: Session, user: CurrentUser, month: str, member_id: str) -> tuple[PayrollRun, PayrollLine]:
    if not _can_see_person(user, member_id):
        raise HTTPException(403, "Your role does not allow you to see this payslip.")
    run = _get_run(db, user.tenant_id, month)
    line = db.scalar(select(PayrollLine).where(PayrollLine.run_id == run.id, PayrollLine.member_id == member_id)) if run else None
    own_view = user.access.scope("payroll.view") != "all"
    if run is None or line is None or (run.status != "final" and own_view):
        raise HTTPException(404, "There is no payslip for this person and month.")
    return run, line


@router.get("/payroll/my-payslips")
def my_payslips(user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    rows = db.execute(select(PayrollRun, PayrollLine).join(PayrollLine, PayrollLine.run_id == PayrollRun.id)
                      .where(PayrollRun.tenant_id == user.tenant_id, PayrollRun.status == "final", PayrollLine.member_id == user.member_id)
                      .order_by(PayrollRun.month.desc())).all()
    return {"payslips": [{"month": r.month, "net_pay": _num(l.net_pay), "payable_days": l.employed_working_days - l.unpaid_days} for r, l in rows]}


@router.get("/payroll/runs/{month}/payslips/{member_id}.pdf")
def payslip_pdf(month: str, member_id: str, user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    run, line = _final_line(db, user, month, member_id)
    pdf = None
    svc = sharedsvc.current
    if svc is not None and svc.document_enabled and run.status == "final":  # a final month's payslip may come from the Document service
        found = svc.find_document(run.tenant_id, _slip_ref(run, member_id))
        pdf = svc.get_document(run.tenant_id, found) if found else None
    pdf = pdf or build_payslip(run.company_name, run.month, line, run.month_working_days)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="payslip-{run.month}-{line.employee_code or "employee"}.pdf"',
                                                                "Cache-Control": "no-store"})


@router.get("/payroll/runs/{month}/payslips/{member_id}")
def payslip_json(month: str, member_id: str, user: CurrentUser = Depends(require_cap("payroll.view")), db: Session = Depends(database.get_db)):
    run, line = _final_line(db, user, month, member_id)
    return {**_run_head(run), "line": _line_out(line)}
