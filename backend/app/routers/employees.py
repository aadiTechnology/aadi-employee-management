"""Employees and designations. People, departments, roles and the audit log are the organization kit's (/api/org/*); this adds the employee master record."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aadi_org.service import OrgError, OrgService
from app import db as database
from app.auth import CurrentUser, current_user, require_cap
from app.models import EMPLOYMENT_TYPES, Designation, EmployeeProfile
from app.org import CATALOG, M

router = APIRouter(tags=["employees"])


class DesignationIn(BaseModel):
    name: str = Field(max_length=120)


class DesignationPatch(BaseModel):
    model_config = {"extra": "forbid"}
    name: str | None = Field(None, max_length=120)
    active: bool | None = None


class EmployeeIn(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field("", max_length=200)
    role_id: str | None = None
    department_id: str | None = None
    manager_id: str | None = None
    designation_id: str | None = None
    employee_code: str = Field("", max_length=30)
    joining_date: date | None = None
    employment_type: str = "full_time"
    work_location: str = Field("", max_length=120)


class EmployeePatch(BaseModel):
    model_config = {"extra": "forbid"}
    name: str | None = Field(None, max_length=200)
    department_id: str | None = None
    manager_id: str | None = None
    designation_id: str | None = None
    employee_code: str | None = Field(None, max_length=30)
    joining_date: date | None = None
    employment_type: str | None = None
    work_location: str | None = Field(None, max_length=120)
    exit_date: date | None = None


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def _designation_or_404(db: Session, tenant: str, did: str) -> Designation:
    d = db.scalar(select(Designation).where(Designation.tenant_id == tenant, Designation.id == did))
    if d is None:
        raise HTTPException(404, "Designation not found.")
    return d


def _check_type(value: str) -> None:
    if value not in EMPLOYMENT_TYPES:
        raise HTTPException(422, "Employment type must be one of: " + ", ".join(EMPLOYMENT_TYPES) + ".")


def _next_code(db: Session, tenant: str) -> str:
    n = db.scalar(select(func.count()).select_from(EmployeeProfile).where(EmployeeProfile.tenant_id == tenant)) or 0
    while True:
        n += 1
        code = f"EMP-{n:04d}"
        if db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.tenant_id == tenant, EmployeeProfile.employee_code == code)) is None:
            return code


def _ensure_profile(db: Session, tenant: str, member_id: str) -> EmployeeProfile:
    p = db.scalar(select(EmployeeProfile).where(EmployeeProfile.tenant_id == tenant, EmployeeProfile.member_id == member_id))
    if p is None:
        p = EmployeeProfile(tenant_id=tenant, member_id=member_id, employee_code=_next_code(db, tenant))
        db.add(p)
        db.flush()
    return p


def _visible_ids(db: Session, user: CurrentUser) -> set[str] | None:
    """Which member ids this person may see: None = everyone; otherwise a set (their own record, plus their reports for the team scope). 403 when none."""
    scope = user.access.scope("employees.view")
    if scope is None:
        raise HTTPException(403, "Your role does not allow this action.")
    if scope == "all":
        return None
    mine = {user.member_id}
    if scope == "team":
        mine |= set(db.scalars(select(M.Member.id).where(M.Member.tenant_id == user.tenant_id, M.Member.manager_id == user.member_id)).all())
    return mine


def _out(db: Session, svc: OrgService, member, profile: EmployeeProfile | None, designations: dict[str, str]) -> dict:
    out = svc.member_out(member)
    out.update({
        "employee_code": profile.employee_code if profile else "",
        "joining_date": profile.joining_date.isoformat() if profile and profile.joining_date else None,
        "employment_type": profile.employment_type if profile else "full_time",
        "designation_id": profile.designation_id if profile else None,
        "designation": designations.get(profile.designation_id) if profile and profile.designation_id else None,
        "work_location": profile.work_location if profile else "",
        "exit_date": profile.exit_date.isoformat() if profile and profile.exit_date else None,
    })
    return out


def _designation_names(db: Session, tenant: str) -> dict[str, str]:
    return {d.id: d.name for d in db.scalars(select(Designation).where(Designation.tenant_id == tenant)).all()}


@router.get("/employees")
def list_employees(q: str = "", department_id: str = "", status: str = "", user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    visible = _visible_ids(db, user)
    svc = _svc(db)
    stmt = select(M.Member).where(M.Member.tenant_id == user.tenant_id)
    if visible is not None:
        stmt = stmt.where(M.Member.id.in_(visible))
    if status:
        stmt = stmt.where(M.Member.status == status)
    if department_id:
        stmt = stmt.where(M.Member.department_id == department_id)
    members = db.scalars(stmt.order_by(M.Member.name, M.Member.email)).all()
    profiles = {p.member_id: p for p in db.scalars(select(EmployeeProfile).where(EmployeeProfile.tenant_id == user.tenant_id)).all()}
    for m in members:
        if m.id not in profiles:  # a person added through the people screen: give them a record the first time anyone lists them
            profiles[m.id] = _ensure_profile(db, user.tenant_id, m.id)
    db.commit()
    names = _designation_names(db, user.tenant_id)
    rows = [_out(db, svc, m, profiles[m.id], names) for m in members]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r["name"] or "").lower() or ql in r["email"].lower() or ql in r["employee_code"].lower()]
    return {"employees": rows}


@router.get("/employees/{member_id}")
def get_employee(member_id: str, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    visible = _visible_ids(db, user)
    if visible is not None and member_id not in visible:
        raise HTTPException(403, "Your role does not allow you to see this person.")
    member = db.scalar(select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.id == member_id))
    if member is None:
        raise HTTPException(404, "Employee not found.")
    profile = _ensure_profile(db, user.tenant_id, member.id)
    db.commit()
    return _out(db, _svc(db), member, profile, _designation_names(db, user.tenant_id))


@router.post("/employees", status_code=201)
def add_employee(b: EmployeeIn, request: Request, user: CurrentUser = Depends(require_cap("employees.manage")), db: Session = Depends(database.get_db)):
    _check_type(b.employment_type)
    svc = _svc(db)
    designation = _designation_or_404(db, user.tenant_id, b.designation_id) if b.designation_id else None
    code = b.employee_code.strip()
    if code and db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.tenant_id == user.tenant_id, EmployeeProfile.employee_code == code)):
        raise HTTPException(409, "This employee ID is already used.")
    try:
        out = svc.create_member(user.tenant_id, user.email or user.user_id, b.email, b.name, b.role_id, designation.name if designation else "", b.department_id, b.manager_id)
        profile = EmployeeProfile(tenant_id=user.tenant_id, member_id=out["id"], employee_code=code or _next_code(db, user.tenant_id), joining_date=b.joining_date,
                                  employment_type=b.employment_type, designation_id=designation.id if designation else None, work_location=b.work_location.strip())
        db.add(profile)
        db.flush()
        svc.audit(user.tenant_id, user.email or user.user_id, "employee.created", "employee", out["id"], employee_code=profile.employee_code)
        db.commit()
    except OrgError as e:
        db.rollback()
        raise HTTPException(e.status, e.message) from None
    member = db.get(M.Member, out["id"])
    result = _out(db, svc, member, profile, _designation_names(db, user.tenant_id))
    hooks = request.app.state.org_hooks
    note = None
    try:  # Identity is told after the change is saved; a failure there never undoes it
        from aadi_org.router import Principal
        note = hooks.member_created(out, Principal(user_id=user.user_id, tenant_id=user.tenant_id, email=user.email, name=user.name))
    except Exception:  # noqa: BLE001
        note = {"ok": False, "message": "Aadi Identity could not be told about this person. The employee was added here."}
    if note:
        result["integration"] = note
    return result


@router.patch("/employees/{member_id}")
def update_employee(member_id: str, b: EmployeePatch, user: CurrentUser = Depends(require_cap("employees.manage")), db: Session = Depends(database.get_db)):
    svc = _svc(db)
    member = db.scalar(select(M.Member).where(M.Member.tenant_id == user.tenant_id, M.Member.id == member_id))
    if member is None:
        raise HTTPException(404, "Employee not found.")
    data = b.model_dump(exclude_unset=True)
    if "employment_type" in data and data["employment_type"] is not None:
        _check_type(data["employment_type"])
    profile = _ensure_profile(db, user.tenant_id, member.id)
    try:
        org_fields = {k: data[k] for k in ("name", "department_id", "manager_id") if k in data}
        if "designation_id" in data:
            designation = _designation_or_404(db, user.tenant_id, data["designation_id"]) if data["designation_id"] else None
            profile.designation_id = designation.id if designation else None
            org_fields["title"] = designation.name if designation else ""
        if org_fields:
            svc.update_member(user.tenant_id, user.email or user.user_id, member.id, org_fields)
        if "employee_code" in data and data["employee_code"] is not None:
            code = data["employee_code"].strip()
            if not code:
                raise HTTPException(422, "The employee ID cannot be empty.")
            clash = db.scalar(select(EmployeeProfile.id).where(EmployeeProfile.tenant_id == user.tenant_id, EmployeeProfile.employee_code == code, EmployeeProfile.id != profile.id))
            if clash:
                raise HTTPException(409, "This employee ID is already used.")
            profile.employee_code = code
        for k in ("joining_date", "employment_type", "work_location", "exit_date"):
            if k in data and (data[k] is not None or k in ("joining_date", "exit_date")):
                setattr(profile, k, data[k].strip() if isinstance(data[k], str) else data[k])
        svc.audit(user.tenant_id, user.email or user.user_id, "employee.updated", "employee", member.id, fields=sorted(data))
        db.commit()
    except OrgError as e:
        db.rollback()
        raise HTTPException(e.status, e.message) from None
    except HTTPException:
        db.rollback()
        raise
    member = db.get(M.Member, member_id)
    return _out(db, svc, member, profile, _designation_names(db, user.tenant_id))


@router.get("/designations")
def list_designations(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    rows = db.scalars(select(Designation).where(Designation.tenant_id == user.tenant_id).order_by(Designation.name)).all()
    return {"designations": [{"id": d.id, "name": d.name, "active": d.active} for d in rows]}


@router.post("/designations", status_code=201)
def create_designation(b: DesignationIn, user: CurrentUser = Depends(require_cap("designations.manage")), db: Session = Depends(database.get_db)):
    name = b.name.strip()
    if not name:
        raise HTTPException(422, "Enter a name.")
    if db.scalar(select(Designation.id).where(Designation.tenant_id == user.tenant_id, func.lower(Designation.name) == name.lower())):
        raise HTTPException(409, "This designation already exists.")
    d = Designation(tenant_id=user.tenant_id, name=name)
    db.add(d)
    db.flush()
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "designation.created", "designation", d.id, name=name)
    db.commit()
    return {"id": d.id, "name": d.name, "active": d.active}


@router.patch("/designations/{did}")
def update_designation(did: str, b: DesignationPatch, user: CurrentUser = Depends(require_cap("designations.manage")), db: Session = Depends(database.get_db)):
    d = _designation_or_404(db, user.tenant_id, did)
    if b.name is not None:
        name = b.name.strip()
        if not name:
            raise HTTPException(422, "Enter a name.")
        if db.scalar(select(Designation.id).where(Designation.tenant_id == user.tenant_id, func.lower(Designation.name) == name.lower(), Designation.id != d.id)):
            raise HTTPException(409, "This designation already exists.")
        d.name = name
    if b.active is not None:
        d.active = b.active
    _svc(db).audit(user.tenant_id, user.email or user.user_id, "designation.updated", "designation", d.id, name=d.name, active=d.active)
    db.commit()
    return {"id": d.id, "name": d.name, "active": d.active}
