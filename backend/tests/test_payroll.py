"""Salary and payroll: how pay is worked out, who may see it, and the payslip."""
import pytest
from datetime import date, timedelta
from decimal import Decimal

from tests.conftest import company_db
from app.models import LeaveRequest, LeaveType
from sqlalchemy import select

MONTH = "2026-03"  # 22 weekdays; 4 March (Wednesday) is made a holiday, so 21 working days. Base 21000 = 1000 a working day.


pytestmark = pytest.mark.usefixtures("five_day_week")


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


def working_days(month_start=date(2026, 3, 1)):
    days, d = [], month_start
    while d.month == month_start.month:
        if d.weekday() < 5 and d != date(2026, 3, 4):
            days.append(d)
        d += timedelta(days=1)
    return days


def setup(client):
    hr, pay = H("hr1", "hr_admin"), H("pay1", "payroll")
    client.get("/api/me", headers=pay)
    client.post("/api/holidays", json={"date": "2026-03-04", "name": "Holi"}, headers=hr)
    return hr, pay


def person(client, hr, email, **body):
    r = client.post("/api/employees", json={"email": email, "name": email.split("@")[0], **body}, headers=hr)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def salary(client, pay, member_id, amount, frm="2026-01-01"):
    r = client.put(f"/api/payroll/salary/{member_id}", json={"effective_from": frm, "monthly_base": str(amount)}, headers=pay)
    assert r.status_code == 200, r.text


def mark(client, hr, member_id, day, status):
    assert client.put(f"/api/attendance/{member_id}/{day}", json={"status": status}, headers=hr).status_code == 200


def run(client, pay, month=MONTH):
    r = client.post("/api/payroll/runs", json={"month": month}, headers=pay)
    assert r.status_code == 201, r.text
    return r.json()


def line(detail, member_id):
    return next(l for l in detail["lines"] if l["member_id"] == member_id)


# ---- the calculation ------------------------------------------------------------------------------------------------------

def test_pay_follows_attendance(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    salary(client, pay, a, 21000)
    days = working_days()
    assert len(days) == 21
    for d in days[:15]:
        mark(client, hr, a, d, "present")
    mark(client, hr, a, days[15], "absent")
    mark(client, hr, a, days[16], "half_day")  # days 17 to 20 are not marked
    l = line(run(client, pay), a)
    assert (l["present"], l["half_day"], l["absent"], l["unmarked"]) == (15, 1, 1, 4)
    assert l["unpaid_days"] == 5.5 and l["payable_days"] == 15.5
    assert (l["earned"], l["loss_of_pay"], l["net_pay"]) == (15500.0, 5500.0, 15500.0)


def test_approved_leave_is_paid_or_unpaid(client):
    hr, pay = setup(client)
    b = person(client, hr, "b@example.test")
    salary(client, pay, b, 21000)
    days = working_days()
    for d in days[:18]:
        mark(client, hr, b, d, "present")
    with company_db("t1") as db:
        types = {t.paid: t for t in db.scalars(select(LeaveType).where(LeaveType.tenant_id == "t1")).all()}
    from app.routers.leave import ensure_types
    with company_db("t1") as db:
        types = {t.paid: t for t in ensure_types(db, "t1")}
        db.commit()
        for lt, rows in ((types[True], days[18:20]), (types[False], days[20:21])):
            db.add(LeaveRequest(tenant_id="t1", member_id=b, leave_type_id=lt.id, start_date=rows[0], end_date=rows[-1], days=len(rows), year_split={"2026": len(rows)},
                                status="approved"))
        db.commit()
    l = line(run(client, pay), b)
    assert (l["leave_paid"], l["leave_unpaid"], l["unmarked"], l["unpaid_days"]) == (2, 1, 0, 1)
    assert l["net_pay"] == 20000.0


def test_a_record_wins_over_leave_on_the_same_day(client):
    hr, pay = setup(client)
    c = person(client, hr, "c@example.test")
    salary(client, pay, c, 21000)
    days = working_days()
    for d in days:
        mark(client, hr, c, d, "present")
    from app.routers.leave import ensure_types
    with company_db("t1") as db:
        paid = next(t for t in ensure_types(db, "t1") if not t.paid)
        db.commit()
        db.add(LeaveRequest(tenant_id="t1", member_id=c, leave_type_id=paid.id, start_date=days[0], end_date=days[0], days=1, year_split={"2026": 1}, status="approved"))
        db.commit()
    l = line(run(client, pay), c)
    assert l["unpaid_days"] == 0 and l["net_pay"] == 21000.0 and l["leave_unpaid"] == 0  # present that day: counted once


def test_a_half_day_leave_with_no_record_leaves_half_a_day_unmarked(client):
    hr, pay = setup(client)
    c = person(client, hr, "c@example.test")
    salary(client, pay, c, 21000)
    days = working_days()
    for d in days[1:]:
        mark(client, hr, c, d, "present")
    from app.routers.leave import ensure_types
    with company_db("t1") as db:
        paid = next(t for t in ensure_types(db, "t1") if t.paid)
        db.commit()
        db.add(LeaveRequest(tenant_id="t1", member_id=c, leave_type_id=paid.id, start_date=days[0], end_date=days[0], half_day=True, days=0.5, year_split={"2026": 0.5},
                            status="approved"))
        db.commit()
    l = line(run(client, pay), c)
    assert (l["leave_paid"], l["unmarked"], l["unpaid_days"], l["net_pay"]) == (0.5, 0.5, 0.5, 20500.0)


def test_pending_or_rejected_leave_does_not_pay(client):
    hr, pay = setup(client)
    c = person(client, hr, "c@example.test")
    salary(client, pay, c, 21000)
    from app.routers.leave import ensure_types
    days = working_days()
    with company_db("t1") as db:
        paid = next(t for t in ensure_types(db, "t1") if t.paid)
        db.commit()
        for st, d in (("pending", days[0]), ("rejected", days[1])):
            db.add(LeaveRequest(tenant_id="t1", member_id=c, leave_type_id=paid.id, start_date=d, end_date=d, days=1, year_split={"2026": 1}, status=st))
        db.commit()
    assert line(run(client, pay), c)["net_pay"] == 0.0


def test_someone_who_joined_mid_month_is_paid_for_the_days_since(client):
    hr, pay = setup(client)
    d = person(client, hr, "d@example.test", joining_date="2026-03-16")
    salary(client, pay, d, 21000)
    for day in working_days():
        if day >= date(2026, 3, 16):
            mark(client, hr, d, day, "present")
    l = line(run(client, pay), d)
    assert l["employed_working_days"] == 12 and l["unpaid_days"] == 0
    assert l["net_pay"] == 12000.0  # 21000 x 12 / 21


def test_someone_who_left_mid_month(client):
    hr, pay = setup(client)
    e = person(client, hr, "e@example.test", joining_date="2025-01-01")
    client.patch(f"/api/employees/{e}", json={"exit_date": "2026-03-13"}, headers=hr)
    salary(client, pay, e, 21000)
    for day in working_days():
        if day <= date(2026, 3, 13):
            mark(client, hr, e, day, "present")
    l = line(run(client, pay), e)
    assert l["employed_working_days"] == 9 and l["net_pay"] == 9000.0


def test_amounts_are_rounded_half_up_to_two_decimals(client):
    hr, pay = setup(client)
    f = person(client, hr, "f@example.test")
    salary(client, pay, f, 10000)
    days = working_days()
    for d in days[:20]:
        mark(client, hr, f, d, "present")
    mark(client, hr, f, days[20], "absent")
    l = line(run(client, pay), f)
    assert l["earned"] == 9523.81 and l["loss_of_pay"] == 476.19  # 10000 x 20 / 21 = 9523.8095...


def test_the_salary_in_force_on_the_last_day_of_the_month_is_used(client):
    hr, pay = setup(client)
    g = person(client, hr, "g@example.test")
    salary(client, pay, g, 21000, "2026-01-01")
    salary(client, pay, g, 42000, "2026-03-20")  # a raise part-way through March applies to the whole month
    for d in working_days():
        mark(client, hr, g, d, "present")
    assert line(run(client, pay), g)["monthly_base"] == 42000.0
    assert line(run(client, pay, "2026-02"), g)["monthly_base"] == 21000.0


def test_people_without_a_salary_are_listed_not_paid(client):
    hr, pay = setup(client)
    h = person(client, hr, "h@example.test")
    d = run(client, pay)
    assert "h" in d["missing_salary"] and all(l["member_id"] != h for l in d["lines"])


def test_recalculating_replaces_the_draft_lines(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    salary(client, pay, a, 21000)
    assert line(run(client, pay), a)["net_pay"] == 0.0
    for d in working_days():
        mark(client, hr, a, d, "present")
    assert line(run(client, pay), a)["net_pay"] == 21000.0
    assert len(run(client, pay)["lines"]) == 1  # not duplicated


# ---- finalising ---------------------------------------------------------------------------------------------------------------

def _ready(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    salary(client, pay, a, 21000)
    for d in working_days():
        mark(client, hr, a, d, "present")
    return hr, pay, a


def test_finalising_freezes_the_month_and_notifies_people(client):
    hr, pay, a = _ready(client)
    run(client, pay)
    done = client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert done.status_code == 200 and done.json()["status"] == "final" and done.json()["total_net_pay"] == 21000.0
    assert client.post("/api/payroll/runs", json={"month": MONTH}, headers=pay).status_code == 409  # final: cannot be recalculated
    assert client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay).status_code == 409
    me_a = H("a", "employee")
    assert client.post(f"/api/payroll/runs/{MONTH}/reopen", headers=pay).json()["status"] == "draft"
    assert client.post(f"/api/payroll/runs/{MONTH}/reopen", headers=pay).status_code == 409


def test_finalising_needs_a_finished_month(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    salary(client, pay, a, 21000)
    this_month = date.today().strftime("%Y-%m")
    run(client, pay, this_month)
    r = client.post(f"/api/payroll/runs/{this_month}/finalize", json={}, headers=pay)
    assert r.status_code == 409 and "not ended" in r.json()["detail"]


def test_unmarked_days_need_confirmation(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    salary(client, pay, a, 21000)
    r = client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert r.status_code == 404  # calculate first
    run(client, pay)
    r = client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert r.status_code == 409 and "no attendance or leave" in r.json()["detail"]
    assert client.get(f"/api/payroll/runs/{MONTH}", headers=pay).json()["status"] == "draft"
    ok = client.post(f"/api/payroll/runs/{MONTH}/finalize", json={"confirm_unmarked": True}, headers=pay)
    assert ok.status_code == 200 and ok.json()["lines"][0]["net_pay"] == 0.0


def test_finalising_uses_the_latest_figures(client):
    hr, pay, a = _ready(client)
    run(client, pay)
    client.put(f"/api/attendance/{a}/{working_days()[0]}", json={"status": "absent"}, headers=hr)  # changed after the draft was calculated
    done = client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay).json()
    assert done["lines"][0]["net_pay"] == 20000.0


def test_nobody_to_pay(client):
    hr, pay = setup(client)
    run(client, pay)
    assert client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay).status_code == 422


def test_salary_cannot_change_under_a_final_month(client):
    hr, pay, a = _ready(client)
    run(client, pay)
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert client.put(f"/api/payroll/salary/{a}", json={"effective_from": "2026-03-01", "monthly_base": "30000"}, headers=pay).status_code == 409
    assert client.put(f"/api/payroll/salary/{a}", json={"effective_from": "2026-04-01", "monthly_base": "30000"}, headers=pay).status_code == 200  # a later month is fine


# ---- who sees what ---------------------------------------------------------------------------------------------------------------

def test_salaries_are_only_for_payroll(client):
    hr, pay = setup(client)
    emp = H("e1", "employee")
    me = client.get("/api/me", headers=emp).json()["member_id"]
    salary(client, pay, me, 50000)
    assert client.get("/api/payroll/salaries", headers=hr).status_code == 403  # HR administrator has no payroll capability by default
    assert client.get("/api/payroll/salaries", headers=emp).status_code == 403
    assert client.put(f"/api/payroll/salary/{me}", json={"effective_from": "2026-01-01", "monthly_base": "1"}, headers=emp).status_code == 403
    assert client.put(f"/api/payroll/salary/{me}", json={"effective_from": "2026-01-01", "monthly_base": "1"}, headers=hr).status_code == 403
    assert client.get(f"/api/payroll/salary/{me}", headers=emp).json()["history"][0]["monthly_base"] == 50000.0  # their own
    other = person(client, hr, "o@example.test")
    salary(client, pay, other, 99999)
    assert client.get(f"/api/payroll/salary/{other}", headers=emp).status_code == 403
    people = {p["email"]: p["current"] for p in client.get("/api/payroll/salaries", headers=pay).json()["people"]}
    assert people["o@example.test"]["monthly_base"] == 99999.0
    assert client.get(f"/api/payroll/salary/{other}", headers=H("pay9", "payroll", "t2")).status_code == 404  # another company


def test_salary_input_is_checked(client):
    hr, pay = setup(client)
    a = person(client, hr, "a@example.test")
    url = f"/api/payroll/salary/{a}"
    ok = {"effective_from": "2026-01-01"}
    assert client.put(url, json={**ok, "monthly_base": "0"}, headers=pay).status_code == 422
    assert client.put(url, json={**ok, "monthly_base": "-5"}, headers=pay).status_code == 422
    assert client.put(url, json={**ok, "monthly_base": "10000001"}, headers=pay).status_code == 422
    assert client.put(url, json={**ok, "monthly_base": "100.123"}, headers=pay).status_code == 422
    assert client.put(url, json={"effective_from": "2999-01-01", "monthly_base": "1000"}, headers=pay).status_code == 422
    assert client.put(url, json={**ok, "monthly_base": "1000.55"}, headers=pay).json()["monthly_base"] == 1000.55
    assert client.put(url, json={**ok, "monthly_base": "2000"}, headers=pay).json()["monthly_base"] == 2000.0  # same date: replaced
    assert len(client.get(url, headers=pay).json()["history"]) == 1
    assert client.put("/api/payroll/salary/nobody", json={**ok, "monthly_base": "1"}, headers=pay).status_code == 404


def test_people_see_only_their_own_final_payslip(client):
    hr, pay = setup(client)
    emp = H("a", "employee")
    me = client.get("/api/me", headers=emp).json()["member_id"]
    a = person(client, hr, "zed@example.test")  # someone else
    for who in (me, a):
        salary(client, pay, who, 21000)
        for d in working_days():
            mark(client, hr, who, d, "present")
    run(client, pay)
    assert client.get("/api/payroll/runs", headers=emp).json()["runs"] == []  # a draft is hidden from them
    assert client.get(f"/api/payroll/runs/{MONTH}", headers=emp).status_code == 404
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{me}", headers=emp).status_code == 404
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    n = client.get("/api/notifications", headers=emp).json()
    assert n["unread"] == 1 and "payslip for March 2026 is ready" in n["items"][0]["message"]
    got = client.get(f"/api/payroll/runs/{MONTH}", headers=emp).json()
    assert [l["member_id"] for l in got["lines"]] == [me] and "total_net_pay" not in got  # their own line only, no company totals
    assert client.get("/api/payroll/my-payslips", headers=emp).json()["payslips"] == [{"month": MONTH, "net_pay": 21000.0, "payable_days": 21.0}]
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}", headers=emp).status_code == 403  # someone else's
    assert client.get(f"/api/payroll/runs/{MONTH}", headers=H("x1", "employee", "t2")).status_code == 404


def test_payslip_pdf(client):
    hr, pay, a = _ready(client)
    client.put("/api/payroll/settings", json={"company_name": "Aadi Test Pvt Ltd"}, headers=pay)
    run(client, pay)
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=pay).status_code == 200  # HR/payroll may preview a draft
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    r = client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=pay)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert "payslip-2026-03-EMP-0" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=H("hr1", "hr_admin")).status_code == 403
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=H("pay9", "payroll", "t2")).status_code == 404
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}", headers=pay).json()["line"]["net_pay"] == 21000.0


def test_payslip_pdf_copes_with_names_the_built_in_font_cannot_print():
    from decimal import Decimal as D
    from types import SimpleNamespace

    from app.payslip import build_payslip
    l = SimpleNamespace(name="प्राजक्ता कुलकर्णी", employee_code="EMP-0001", designation="CEO", employed_working_days=21.0, present=21.0, half_day=0.0, absent=0.0,
                        leave_paid=0.0, leave_unpaid=0.0, unmarked=0.0, unpaid_days=0.0, monthly_base=D("21000"), loss_of_pay=D("0"), net_pay=D("21000"))
    assert build_payslip("Aadi – Test", "2026-03", l, 21).startswith(b"%PDF")


def test_run_input_and_company_settings(client):
    hr, pay = setup(client)
    assert client.post("/api/payroll/runs", json={"month": "March"}, headers=pay).status_code == 422
    assert client.post("/api/payroll/runs", json={"month": "2026-03"}, headers=hr).status_code == 403
    assert client.get("/api/payroll/runs/2026-13", headers=pay).status_code == 422
    assert client.get("/api/payroll/runs/2026-03", headers=pay).status_code == 404
    assert client.put("/api/payroll/settings", json={"company_name": "  Aadi  "}, headers=pay).json() == {"company_name": "Aadi"}
    assert client.get("/api/payroll/settings", headers=pay).json() == {"company_name": "Aadi"}
    assert client.get("/api/payroll/settings", headers=hr).status_code == 403
    assert client.get("/api/attendance/settings", headers=pay).json()["weekly_off"] == [5, 6]  # saving a name leaves the work week alone


def test_default_roles_and_migration():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("m0005", Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0005_payroll.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.with_new_caps("employee", ["leave.request"]) == ["leave.request", "payroll.view:own"]
    assert m.with_new_caps("payroll", []) == ["payroll.view:all", "payroll.manage"]
    assert m.with_new_caps("hr_admin", ["x"]) == ["x"]  # HR gets nothing: salaries are for Payroll
    assert m.with_new_caps("employee", m.with_new_caps("employee", [])) == ["payroll.view:own"]
