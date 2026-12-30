"""Upload employees from an Excel file (admin / HR).

GET  /employees/import/template      the Excel template: mandatory columns marked, drop-downs for role, department, designation and type
POST /employees/import               the filled file; ?dry_run=true only checks it
All-or-nothing: if any row has a problem, nobody is added and every problem is listed with its row number. People who are already in the company are never
changed by an upload (it only adds). Departments that do not exist yet are created; roles, designations and types must already exist."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aadi_org.service import OrgError, OrgService
from app import db as database
from app.auth import CurrentUser, require_cap
from app.models import EMPLOYMENT_TYPES, Designation, EmployeeProfile
from app.org import CATALOG, M
from app.routers.employees import _next_code

router = APIRouter(tags=["employees"])

MAX_ROWS = 200
MAX_BYTES = 2 * 1024 * 1024
LAST_ROW = MAX_ROWS + 1
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TYPE_LABELS = {value: label for value, label in [("full_time", "Full time"), ("part_time", "Part time"), ("contract", "Contract"), ("intern", "Intern")]}
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y")

# (key, heading, mandatory, width, help)
COLUMNS = [
    ("email", "Email", True, 30, "The person's work email. Must be new: people already in the company are not changed by an upload."),
    ("name", "Name", True, 24, "Full name."),
    ("role", "Role", True, 22, "Pick from the list. Only the roles on the Lists sheet are allowed."),
    ("joining_date", "Joining date", True, 16, "A date, for example 2026-04-01 or 01/04/2026 (day first)."),
    ("department", "Department", False, 22, "Pick an existing department, or type a new one and it is created."),
    ("designation", "Designation", False, 22, "Pick from the list. Designations are not created by an upload."),
    ("manager_email", "Manager email", False, 30, "The manager's email: someone already in the company, or another row in this file."),
    ("employee_code", "Employee ID", False, 14, "Leave blank for an automatic ID (EMP-0001...). If you enter one it must be unused."),
    ("employment_type", "Employment type", False, 18, "Pick from the list. Blank means Full time."),
    ("work_location", "Work location", False, 22, "Office or city."),
]
MANDATORY_FILL = PatternFill("solid", fgColor="B3261E")
OPTIONAL_FILL = PatternFill("solid", fgColor="5F6B7A")
MANDATORY_TINT = PatternFill("solid", fgColor="FFF3CD")


def _svc(db: Session) -> OrgService:
    return OrgService(db, M, CATALOG)


def _roles(svc: OrgService, tenant: str) -> list[dict]:
    """Roles an upload may give: every role except the administrator role (add administrators on the Employees screen)."""
    return [r for r in svc.list_roles(tenant) if r["key"] != CATALOG.admin_role]


def _lists(db: Session, user: CurrentUser):
    svc = _svc(db)
    roles = sorted(r["name"] for r in _roles(svc, user.tenant_id))
    departments = sorted(d["name"] for d in svc.list_departments(user.tenant_id))
    designations = sorted(d.name for d in db.scalars(select(Designation).where(Designation.tenant_id == user.tenant_id, Designation.active.is_(True))).all())
    return roles, departments, designations


def build_template(roles: list[str], departments: list[str], designations: list[str], company: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    for i, (_, heading, mandatory, width, help_text) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=i, value=heading + (" *" if mandatory else ""))
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = MANDATORY_FILL if mandatory else OPTIONAL_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.comment = Comment(("Mandatory. " if mandatory else "Optional. ") + help_text, "Aadi Employee Management", width=260, height=90)
        ws.column_dimensions[get_column_letter(i)].width = width
        for r in range(2, LAST_ROW + 1):
            cell = ws.cell(row=r, column=i)
            if mandatory:
                cell.fill = MANDATORY_TINT
            if heading in ("Employee ID", "Email", "Manager email", "Name", "Work location"):
                cell.number_format = "@"
            if heading == "Joining date":
                cell.number_format = "yyyy-mm-dd"
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"

    ref = wb.create_sheet("Lists")
    ref["A1"], ref["B1"], ref["C1"], ref["D1"] = "Roles", "Departments (existing)", "Designations", "Employment type"
    for col, values in enumerate((roles, departments, designations, list(TYPE_LABELS.values())), start=1):
        ref.cell(row=1, column=col).font = Font(bold=True)
        ref.column_dimensions[get_column_letter(col)].width = 28
        for r, v in enumerate(values, start=2):
            ref.cell(row=r, column=col, value=v)

    def dv_list(col_letter: str, list_col: str, count: int, strict: bool, title: str, message: str):
        if count == 0:
            return
        dv = DataValidation(type="list", formula1=f"=Lists!${list_col}$2:${list_col}${count + 1}", allow_blank=True, showErrorMessage=True,
                            errorStyle="stop" if strict else "information", errorTitle=title, error=message)
        dv.add(f"{col_letter}2:{col_letter}{LAST_ROW}")
        ws.add_data_validation(dv)

    dv_list("C", "A", len(roles), True, "Role not allowed", "Choose a role from the list.")
    dv_list("E", "B", len(departments), False, "New department", "This department does not exist yet. It will be created when you upload. Continue?")
    dv_list("F", "C", len(designations), True, "Designation not found", "Choose a designation from the list. Add new ones on the Designations screen first.")
    dv_list("I", "D", len(TYPE_LABELS), True, "Employment type", "Choose from the list.")
    dd = DataValidation(type="date", operator="greaterThan", formula1="29221", allow_blank=True, showErrorMessage=True, errorTitle="Joining date",
                        error="Enter a date such as 2026-04-01 or 01/04/2026.")
    dd.add(f"D2:D{LAST_ROW}")
    ws.add_data_validation(dd)

    info = wb.create_sheet("Instructions", 1)
    info.column_dimensions["A"].width = 34
    info.column_dimensions["B"].width = 100
    lines = [
        ("Employee upload" + (f" - {company}" if company else ""), ""),
        ("", ""),
        ("Red headings (with *)", "Mandatory. Yellow cells below them must be filled in on every row."),
        ("Grey headings", "Optional. Leave blank if you do not have the information."),
        ("Rows", f"Fill from row 2 downwards. Up to {MAX_ROWS} people in one file. Do not rename, move or delete the headings. Blank rows are ignored."),
        ("Role", "Choose from the drop-down. Only the roles on the Lists sheet are accepted. The Administrator role cannot be given by upload."),
        ("Department", "Choose an existing one or type a new name. A new department is created once, however many rows use it. Spelling must match to use an existing one (capital letters do not matter)."),
        ("Designation / Employment type", "Choose from the drop-down. A designation that is not on the list is refused."),
        ("Joining date", "A real date. Year-month-day (2026-04-01) is safest. A date written as 01/04/2026 is read as 1 April 2026 (day first)."),
        ("Manager email", "Someone already in the company, or a person in another row of this file. Nobody can report to themselves or to their own report."),
        ("Employee ID", "Leave blank for an automatic ID. An ID you type must not belong to anyone else."),
        ("Email", "Each email can appear once in the file and must not already be in the company. Upload adds people; it never changes existing records."),
        ("Checking", "Use 'Check file' on the upload screen first. If any row has a problem, nobody is added and every problem is listed with its row number."),
        ("After upload", "Each new person gets an invitation from Aadi Identity so they can sign in. Their salary, leave and attendance are set up separately."),
        ("Lists sheet", "Roles, departments, designations and types as they were when you downloaded this file. Download a fresh template if they have changed."),
    ]
    for r, (a, b) in enumerate(lines, start=1):
        info.cell(row=r, column=1, value=a).font = Font(bold=True, size=14 if r == 1 else 11)
        info.cell(row=r, column=2, value=b).alignment = Alignment(wrap_text=True, vertical="top")
    info["A3"].fill, info["A3"].font = MANDATORY_FILL, Font(bold=True, color="FFFFFF")
    info["A4"].fill, info["A4"].font = OPTIONAL_FILL, Font(bold=True, color="FFFFFF")
    wb.active = 0
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---- reading the file ----------------------------------------------------------------------------------------------------------------------------------

def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return re.sub(r"\s+", " ", str(v)).strip()


def _date(v) -> tuple[date | None, str]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, ""
    if isinstance(v, datetime):
        return v.date(), ""
    if isinstance(v, date):
        return v, ""
    if isinstance(v, (int, float)) and 1 < v < 80000:
        return from_excel(v).date(), ""
    s = str(v).strip()
    for f in DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date(), ""
        except ValueError:
            pass
    return None, "Joining date is not a date I can read. Use 2026-04-01 or 01/04/2026."


def read_rows(raw: bytes) -> list[dict]:
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "The file is too large (2 MB at most).")
    if not raw.startswith(b"PK"):
        raise HTTPException(422, "This is not an Excel (.xlsx) file. Download the template, fill it in and upload it again.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 30 * 1024 * 1024:
                raise HTTPException(413, "The file is too large once opened.")
        wb = load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "This file could not be opened as an Excel (.xlsx) workbook.") from None
    ws = wb["Employees"] if "Employees" in wb.sheetnames else wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = next(it, None)
    if head is None:
        raise HTTPException(422, "The file is empty.")
    index: dict[str, int] = {}
    for i, h in enumerate(head):
        key = _text(h).replace("*", "").strip().lower()
        for k, heading, *_ in COLUMNS:
            if key == heading.lower():
                index[k] = i
    missing = [heading for k, heading, mandatory, *_ in COLUMNS if mandatory and k not in index]
    if missing:
        raise HTTPException(422, "The headings are missing or renamed: " + ", ".join(missing) + ". Use the downloaded template without changing its first row.")
    rows: list[dict] = []
    for n, cells in enumerate(it, start=2):
        if n > LAST_ROW + 50:  # blank formatted rows below the data are common; stop looking far past the allowed range
            break
        vals = {k: (cells[i] if i < len(cells) else None) for k, i in index.items()}
        if all(_text(v) == "" for v in vals.values()):
            continue
        vals["_row"] = n
        rows.append(vals)
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, f"The file has {len(rows)} people. Upload at most {MAX_ROWS} at a time.")
    if not rows:
        raise HTTPException(422, "No people found. Fill the rows under the headings, starting on row 2.")
    return rows


# ---- checking ------------------------------------------------------------------------------------------------------------------------------------------

def _unsafe(s: str) -> bool:
    return s[:1] in ("=", "+", "-", "@")


def check_rows(db: Session, user: CurrentUser, rows: list[dict]) -> dict:
    """No database writes. Returns {rows: [parsed + errors], new_departments: [...]}."""
    svc = _svc(db)
    tenant = user.tenant_id
    roles = {r["name"].lower(): r for r in _roles(svc, tenant)}
    admin_names = {r["name"].lower() for r in svc.list_roles(tenant) if r["key"] == CATALOG.admin_role}
    depts = {d["name"].lower(): d["name"] for d in svc.list_departments(tenant)}
    desigs = {d.name.lower(): d for d in db.scalars(select(Designation).where(Designation.tenant_id == tenant, Designation.active.is_(True))).all()}
    types = {label.lower(): value for value, label in TYPE_LABELS.items()} | {value: value for value in TYPE_LABELS}
    members = {m.email: m for m in db.scalars(select(M.Member).where(M.Member.tenant_id == tenant)).all()}
    codes = {c.lower() for c in db.scalars(select(EmployeeProfile.employee_code).where(EmployeeProfile.tenant_id == tenant)).all()}
    id_email = {m.id: m.email for m in members.values()}
    can_create_dept = user.can("org.departments.manage")

    seen_email: dict[str, int] = {}
    seen_code: dict[str, int] = {}
    new_depts: dict[str, str] = {}
    out: list[dict] = []
    for r in rows:
        errs: list[str] = []
        row = r["_row"]
        email = _text(r.get("email")).lower()
        name = _text(r.get("name"))
        role_t = _text(r.get("role"))
        joining, derr = _date(r.get("joining_date"))
        dept_t = _text(r.get("department"))
        desig_t = _text(r.get("designation"))
        mgr = _text(r.get("manager_email")).lower()
        code = _text(r.get("employee_code"))
        type_t = _text(r.get("employment_type"))
        loc = _text(r.get("work_location"))
        if not email:
            errs.append("Email is required.")
        elif not EMAIL.match(email) or len(email) > 200:
            errs.append("Email is not a valid address.")
        elif email in members:
            errs.append("This email is already in the company. An upload only adds new people.")
        elif email in seen_email:
            errs.append(f"This email is repeated (also on row {seen_email[email]}).")
        if email and email not in seen_email:
            seen_email[email] = row
        if not name:
            errs.append("Name is required.")
        elif len(name) > 160:
            errs.append("Name is too long (160 characters at most).")
        role = None
        if not role_t:
            errs.append("Role is required.")
        elif role_t.lower() in admin_names:
            errs.append("The Administrator role cannot be given by upload. Add administrators on the Employees screen.")
        elif role_t.lower() not in roles:
            errs.append(f"Role '{role_t}' is not an allowed role. Pick one from the list.")
        else:
            role = roles[role_t.lower()]
        if r.get("joining_date") is None or _text(r.get("joining_date")) == "":
            errs.append("Joining date is required.")
        elif derr:
            errs.append(derr)
        elif joining and joining.year < 1980:
            errs.append("Joining date is before 1980. Check the year.")
        dept_name = None
        if dept_t:
            if len(dept_t) > 80:
                errs.append("Department name is too long (80 characters at most).")
            elif dept_t.lower() in depts:
                dept_name = depts[dept_t.lower()]
            else:
                dept_name = new_depts.setdefault(dept_t.lower(), dept_t)
                if not can_create_dept:
                    errs.append(f"Department '{dept_t}' does not exist, and your role cannot create departments.")
        desig = None
        if desig_t:
            desig = desigs.get(desig_t.lower())
            if desig is None:
                errs.append(f"Designation '{desig_t}' does not exist. Add it on the Designations screen first.")
        emp_type = "full_time"
        if type_t:
            if type_t.lower() not in types:
                errs.append(f"Employment type '{type_t}' is not valid. Use: " + ", ".join(TYPE_LABELS.values()) + ".")
            else:
                emp_type = types[type_t.lower()]
        if code:
            if len(code) > 30:
                errs.append("Employee ID is too long (30 characters at most).")
            elif code.lower() in codes:
                errs.append(f"Employee ID '{code}' is already used by someone in the company.")
            elif code.lower() in seen_code:
                errs.append(f"Employee ID '{code}' is repeated (also on row {seen_code[code.lower()]}).")
            else:
                seen_code[code.lower()] = row
        if len(loc) > 120:
            errs.append("Work location is too long (120 characters at most).")
        for label, v in (("Name", name), ("Department", dept_t), ("Employee ID", code), ("Work location", loc)):
            if v and _unsafe(v) and label != "Employee ID":
                errs.append(f"{label} must not start with = + - or @ (spreadsheets can treat it as a formula).")
        if mgr and not EMAIL.match(mgr):
            errs.append("Manager email is not a valid address.")
        out.append({"row": row, "email": email, "name": name, "role": role, "joining_date": joining, "department": dept_name, "designation": desig,
                    "manager": mgr, "employee_code": code, "employment_type": emp_type, "work_location": loc, "errors": errs})

    # managers: must exist (in the company or in this file), not themselves, no loops
    file_mgr = {x["email"]: x["manager"] for x in out if x["email"]}
    for x in out:
        mgr = x["manager"]
        if not mgr or any("Manager email" in e for e in x["errors"]):
            continue
        if mgr == x["email"]:
            x["errors"].append("A person cannot be their own manager.")
        elif mgr not in members and mgr not in file_mgr:
            x["errors"].append(f"Manager '{mgr}' is not in the company and is not in this file.")
        else:
            cur, seen = mgr, {x["email"]}
            while cur and cur not in seen:
                seen.add(cur)
                nxt = file_mgr.get(cur) if cur in file_mgr else (id_email.get(members[cur].manager_id) if cur in members and members[cur].manager_id else "")
                cur = nxt
            if cur == x["email"]:
                x["errors"].append("The managers in this file form a loop (someone would report to their own report).")
    return {"rows": out, "new_departments": sorted(new_depts.values())}


def _report(checked: dict, imported: bool, dry_run: bool, extra: dict | None = None) -> dict:
    rows = checked["rows"]
    bad = [x for x in rows if x["errors"]]
    body = {
        "ok": not bad, "dry_run": dry_run, "imported": imported, "total": len(rows), "valid": len(rows) - len(bad), "with_errors": len(bad),
        "new_departments": checked["new_departments"],
        "errors": [{"row": x["row"], "email": x["email"], "problems": x["errors"]} for x in bad],
        "preview": [{"row": x["row"], "email": x["email"], "name": x["name"], "role": x["role"]["name"] if x["role"] else "", "department": x["department"] or "",
                     "joining_date": x["joining_date"].isoformat() if x["joining_date"] else ""} for x in rows[:20]],
    }
    body.update(extra or {})
    return body


# ---- routes --------------------------------------------------------------------------------------------------------------------------------------------

@router.get("/employees/import/template")
def download_template(user: CurrentUser = Depends(require_cap("employees.manage")), db: Session = Depends(database.get_db)):
    roles, departments, designations = _lists(db, user)
    from app.models import AttendanceSettings

    company = db.scalar(select(AttendanceSettings.company_name).where(AttendanceSettings.tenant_id == user.tenant_id)) or ""
    data = build_template(roles, departments, designations, company)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="employee-upload-template.xlsx"', "Cache-Control": "no-store"})


@router.post("/employees/import")
async def import_employees(file: UploadFile, request: Request, dry_run: bool = False, user: CurrentUser = Depends(require_cap("employees.manage")),
                           db: Session = Depends(database.get_db)):
    raw = await file.read(MAX_BYTES + 1)
    rows = read_rows(raw)
    checked = check_rows(db, user, rows)
    if dry_run or any(x["errors"] for x in checked["rows"]):
        return _report(checked, imported=False, dry_run=dry_run)

    svc = _svc(db)
    actor = user.email or user.user_id
    tenant = user.tenant_id
    created: list[dict] = []
    try:
        dept_ids = {d["name"].lower(): d["id"] for d in svc.list_departments(tenant)}
        for name in checked["new_departments"]:
            dept_ids[name.lower()] = svc.create_department(tenant, actor, name)["id"]
        email_id = {m.email: m.id for m in db.scalars(select(M.Member).where(M.Member.tenant_id == tenant)).all()}
        explicit = [x for x in checked["rows"] if x["employee_code"]]
        automatic = [x for x in checked["rows"] if not x["employee_code"]]
        for x in explicit + automatic:  # typed IDs first, so an automatic ID can never take one that a later row typed
            d = x["designation"]
            out = svc.create_member(tenant, actor, x["email"], x["name"], x["role"]["id"], d.name if d else "", dept_ids[x["department"].lower()] if x["department"] else None, None)
            email_id[x["email"]] = out["id"]
            profile = EmployeeProfile(tenant_id=tenant, member_id=out["id"], employee_code=x["employee_code"] or _next_code(db, tenant), joining_date=x["joining_date"],
                                      employment_type=x["employment_type"], designation_id=d.id if d else None, work_location=x["work_location"])
            db.add(profile)
            db.flush()
            created.append({"row": x["row"], "out": out, "code": profile.employee_code})
        for x in checked["rows"]:
            if x["manager"]:
                svc.update_member(tenant, actor, email_id[x["email"]], {"manager_id": email_id[x["manager"]]})
        svc.audit(tenant, actor, "employee.bulk_imported", "employee", "", count=len(created), new_departments=len(checked["new_departments"]), file=(file.filename or "")[:100])
        db.commit()
    except OrgError as e:
        db.rollback()
        raise HTTPException(e.status, f"Nobody was added. {e.message}") from None
    except Exception:
        db.rollback()
        raise

    from aadi_org.router import Principal

    hooks = request.app.state.org_hooks
    issues, invited = [], 0
    for c in sorted(created, key=lambda c: c["row"]):
        try:  # Identity is told after the save; a failure there never undoes anyone
            note = hooks.member_created(c["out"], Principal(user_id=user.user_id, tenant_id=tenant, email=user.email, name=user.name))
        except Exception:  # noqa: BLE001
            note = {"ok": False, "message": "Aadi Identity could not be told about this person."}
        if note and note.get("ok"):
            invited += 1
        elif note:
            issues.append({"row": c["row"], "email": c["out"]["email"], "message": note.get("message", "Aadi Identity did not accept this person.")})
    return _report(checked, imported=True, dry_run=False, extra={"created": len(created), "identity_notified": invited, "identity_issues": issues})
