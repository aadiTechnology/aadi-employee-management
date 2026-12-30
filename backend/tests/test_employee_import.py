"""Employee upload from Excel: the template, checking, and the all-or-nothing import."""
import io
from datetime import date

from openpyxl import Workbook, load_workbook

from app.models import EmployeeProfile
from app.routers.employee_import import COLUMNS
from tests.conftest import company_db


def H(user="admin1", role="admin", tenant="t1"):
    return {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user, "X-Dev-Role": role}


HEADINGS = [h + (" *" if m else "") for _, h, m, *_ in COLUMNS]


def sheet(*rows, headings=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    ws.append(headings or HEADINGS)
    for r in rows:
        ws.append(list(r))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def row(email="a@example.test", name="Asha", role="Employee", joined=date(2026, 4, 1), dept="", desig="", mgr="", code="", typ="", loc=""):
    return [email, name, role, joined, dept, desig, mgr, code, typ, loc]


def up(client, data, who=None, dry=False):
    return client.post(f"/api/employees/import{'?dry_run=true' if dry else ''}", headers=who or H(), files={"file": ("e.xlsx", data, "application/octet-stream")})


def prime(client):
    client.get("/api/me", headers=H())  # first sign-in creates the company's roles


def test_template_marks_mandatory_and_lists_allowed_values(client):
    prime(client)
    client.post("/api/org/departments", headers=H(), json={"name": "Finance"})
    client.post("/api/designations", headers=H(), json={"name": "Accountant"})
    r = client.get("/api/employees/import/template", headers=H())
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Employees"]
    heads = [c.value for c in ws[1]]
    assert heads[:4] == ["Email *", "Name *", "Role *", "Joining date *"] and "Department" in heads and "Department *" not in heads
    assert ws["A1"].fill.fgColor.rgb.endswith("B3261E") and ws["E1"].fill.fgColor.rgb.endswith("5F6B7A")  # mandatory red, optional grey
    assert ws["A2"].fill.fgColor.rgb.endswith("FFF3CD") and ws["E2"].fill.fill_type is None  # mandatory cells tinted
    lists = wb["Lists"]
    roles = [c.value for c in lists["A"][1:] if c.value]
    assert "Employee" in roles and "HR administrator" in roles and "Administrator" not in roles
    assert "Finance" in [c.value for c in lists["B"][1:]] and "Accountant" in [c.value for c in lists["C"][1:]]
    by_col = {}
    for dv in ws.data_validations.dataValidation:
        by_col[str(dv.sqref)[0]] = dv
    assert by_col["C"].type == "list" and by_col["C"].errorStyle == "stop"       # role: only allowed roles
    assert by_col["E"].type == "list" and by_col["E"].errorStyle == "information"  # department: new names allowed
    assert by_col["F"].errorStyle == "stop" and by_col["I"].type == "list" and by_col["D"].type == "date"


def test_only_people_managers_get_the_template(client):
    prime(client)
    assert client.get("/api/employees/import/template", headers=H("e1", "employee")).status_code == 403
    assert up(client, sheet(row()), H("e1", "employee")).status_code == 403
    assert client.get("/api/employees/import/template", headers=H("hr1", "hr_admin")).status_code == 200


def test_import_adds_people_and_only_new_departments(client):
    prime(client)
    client.post("/api/org/departments", headers=H(), json={"name": "Finance"})
    data = sheet(
        row("a@example.test", "Asha", "Employee", date(2026, 4, 1), "finance", "", "", "", "Full time", "Pune"),
        row("b@example.test", "Bela", "Manager", "02/04/2026", "Sales", "", "", "", "", ""),
        row("c@example.test", "Chet", "Employee", "2026-04-03", " Sales ", "", "b@example.test", "", "Intern", ""),
    )
    r = up(client, data)
    assert r.status_code == 200 and r.json()["ok"] and r.json()["imported"] and r.json()["created"] == 3, r.text
    assert r.json()["new_departments"] == ["Sales"]  # Finance matched by name, whatever the capitals
    depts = [d["name"] for d in client.get("/api/org/departments", headers=H()).json()]
    emps = {e["email"]: e for e in client.get("/api/employees", headers=H()).json()["employees"]}
    assert emps["a@example.test"]["department"] == "Finance" and emps["b@example.test"]["department"] == "Sales" and emps["c@example.test"]["department"] == "Sales"
    assert emps["b@example.test"]["joining_date"] == "2026-04-02" and emps["c@example.test"]["employment_type"] == "intern"
    assert emps["c@example.test"]["manager"] == "Bela" and emps["a@example.test"]["status"] == "invited"
    assert len({e["department_id"] for e in emps.values() if e["department"] == "Sales"}) == 1
    assert sorted(depts).count("Sales") == 1 and sorted(depts).count("Finance") == 1


def test_any_problem_adds_nobody(client):
    prime(client)
    before = len(client.get("/api/employees", headers=H()).json()["employees"])
    data = sheet(
        row("good@example.test"),
        row("bad", "", "Superhero", None, "", "Ghost", "nobody@example.test", "", "Weekly", ""),
        row("good@example.test", "Dup"),
        row("admin1@example.test", "Existing"),
        row("x@example.test", "X", "Administrator"),
    )
    r = up(client, data)
    j = r.json()
    assert r.status_code == 200 and not j["ok"] and not j["imported"] and j["with_errors"] == 4
    by_row = {e["row"]: " ".join(e["problems"]) for e in j["errors"]}
    assert "valid address" in by_row[3] and "Name is required" in by_row[3] and "Superhero" in by_row[3] and "Joining date is required" in by_row[3]
    assert "Ghost" in by_row[3] and "Weekly" in by_row[3] and "nobody@example.test" in by_row[3]
    assert "repeated" in by_row[4] and "already in the company" in by_row[5] and "Administrator role" in by_row[6]
    assert len(client.get("/api/employees", headers=H()).json()["employees"]) == before  # nothing was saved, not even the good row


def test_dry_run_saves_nothing_and_reports_new_departments(client):
    prime(client)
    before = len(client.get("/api/employees", headers=H()).json()["employees"])
    r = up(client, sheet(row("a@example.test", dept="Brand new")), dry=True)
    assert r.json()["ok"] and r.json()["dry_run"] and not r.json()["imported"] and r.json()["new_departments"] == ["Brand new"]
    assert len(client.get("/api/employees", headers=H()).json()["employees"]) == before


def test_employee_ids_typed_and_automatic_never_clash(client):
    prime(client)
    data = sheet(row("a@example.test", code=""), row("b@example.test", code="EMP-0002"), row("c@example.test", code="EMP-0003"))
    assert up(client, data).json()["imported"]
    with company_db("t1") as db:
        codes = sorted(p.employee_code for p in db.query(EmployeeProfile).all())
    assert len(codes) == len(set(codes)) and "EMP-0002" in codes and "EMP-0003" in codes
    again = up(client, sheet(row("z@example.test", code="emp-0002"))).json()  # an ID already used, whatever the capitals
    assert not again["ok"] and "already used" in again["errors"][0]["problems"][0]


def test_manager_rules(client):
    prime(client)
    loop = sheet(row("a@example.test", mgr="b@example.test"), row("b@example.test", mgr="a@example.test"), row("c@example.test", mgr="c@example.test"))
    j = up(client, loop).json()
    msgs = {e["row"]: " ".join(e["problems"]) for e in j["errors"]}
    assert "loop" in msgs[2] and "loop" in msgs[3] and "own manager" in msgs[4]
    existing = up(client, sheet(row("n@example.test", mgr="admin1@example.test"))).json()
    assert existing["imported"] is True


def test_bad_files_are_refused_politely(client):
    prime(client)
    assert up(client, b"not excel").status_code == 422
    assert up(client, sheet(row(), headings=["Email", "Who"])).status_code == 422
    assert up(client, sheet()).status_code == 422  # no rows
    big = sheet(*[row(f"p{i}@example.test") for i in range(201)])
    assert up(client, big).status_code == 422


def test_text_that_looks_like_a_formula_is_refused(client):
    prime(client)
    j = up(client, sheet(row("a@example.test", name="@SUM(A1)"))).json()
    assert not j["ok"] and "formula" in j["errors"][0]["problems"][0]


def test_departments_need_the_department_capability(client):
    prime(client)
    # the payroll role may view people but not manage employees at all
    assert up(client, sheet(row(dept="Ops")), H("p1", "payroll")).status_code == 403


def test_other_companies_are_not_touched(client):
    prime(client)
    client.get("/api/me", headers=H("admin2", "admin", "t2"))
    assert up(client, sheet(row("same@example.test"))).json()["imported"]
    assert up(client, sheet(row("same@example.test")), H("admin2", "admin", "t2")).json()["imported"]  # the same email in another company is fine
