"""The Aadi-Test seed: 15 people, 3 departments, an employee record each, and safe to run twice."""
from sqlalchemy import func, select

from tests.conftest import company_db
from app.models import Designation, EmployeeProfile
from app.org import M
from app import seed_aadi_test as seed


def test_seed_adds_the_company_once(client):
    assert seed.seed() is True
    assert seed.seed() is False
    with company_db(seed.TENANT_ID) as db:
        assert db.scalar(select(func.count()).select_from(M.Member).where(M.Member.tenant_id == seed.TENANT_ID)) == 15
        assert db.scalar(select(func.count()).select_from(M.Department).where(M.Department.tenant_id == seed.TENANT_ID)) == 3
        assert db.scalar(select(func.count()).select_from(EmployeeProfile).where(EmployeeProfile.tenant_id == seed.TENANT_ID)) == 15
        assert db.scalar(select(func.count()).select_from(Designation).where(Designation.tenant_id == seed.TENANT_ID)) >= 5


def test_a_seeded_manager_sees_the_team_and_an_employee_sees_themselves(client):
    seed.seed()
    h = {"X-Dev-Tenant": seed.TENANT_ID, "X-Dev-User": "ident-kalyani", "X-Dev-Email": seed.email_of("kalyani")}
    rows = client.get("/api/employees", headers=h).json()["employees"]
    assert {r["email"] for r in rows} == {seed.email_of(x) for x in ("kalyani", "namrata", "aman", "anjali", "prital", "anushka", "ankita")}
    h = {"X-Dev-Tenant": seed.TENANT_ID, "X-Dev-User": "ident-aman", "X-Dev-Email": seed.email_of("aman")}
    assert [r["email"] for r in client.get("/api/employees", headers=h).json()["employees"]] == [seed.email_of("aman")]


def test_seed_calendar_adds_holidays_and_last_months_attendance_once(client):
    from datetime import date

    from app.models import AttendanceRecord, Holiday
    assert seed.seed_calendar() is False  # no company yet: nothing to do
    seed.seed()
    assert seed.seed_calendar(today=date(2026, 12, 10)) is True
    assert seed.seed_calendar(today=date(2026, 12, 10)) is False
    with company_db(seed.TENANT_ID) as db:
        assert db.scalar(select(func.count()).select_from(Holiday).where(Holiday.tenant_id == seed.TENANT_ID)) == len(seed.HOLIDAYS_2026)
        days = db.scalars(select(AttendanceRecord.work_date).where(AttendanceRecord.tenant_id == seed.TENANT_ID)).all()
        assert days and all(date(2026, 11, 1) <= d <= date(2026, 11, 30) and d.weekday() < 5 for d in days)
    h = {"X-Dev-Tenant": seed.TENANT_ID, "X-Dev-User": "ident-kalyani", "X-Dev-Email": seed.email_of("kalyani")}
    rows = client.get("/api/attendance/summary?month=2026-11", headers=h).json()["rows"]
    assert len(rows) == 7 and all(r["present"] > 0 for r in rows)


def test_seed_leave_adds_sample_requests_once(client):
    assert seed.seed_leave() is False  # no company yet
    seed.seed()
    assert seed.seed_leave() is True
    assert seed.seed_leave() is False
    hr = {"X-Dev-Tenant": seed.TENANT_ID, "X-Dev-User": "ident-prajakta", "X-Dev-Email": seed.email_of("prajakta")}
    rows = client.get("/api/leave/requests", headers=hr).json()["requests"]
    assert sorted(r["status"] for r in rows) == ["approved", "pending", "rejected"]
    mgr = {"X-Dev-Tenant": seed.TENANT_ID, "X-Dev-User": "ident-kalyani", "X-Dev-Email": seed.email_of("kalyani")}
    assert [r["member"]["email"] for r in client.get("/api/leave/requests?to_approve=true", headers=mgr).json()["requests"]] == [seed.email_of("anjali")]


def test_seed_salaries_adds_one_per_person_once(client):
    from app.models import SalaryStructure
    assert seed.seed_salaries() is False
    seed.seed()
    assert seed.seed_salaries() is True and seed.seed_salaries() is False
    with company_db(seed.TENANT_ID) as db:
        assert db.scalar(select(func.count()).select_from(SalaryStructure).where(SalaryStructure.tenant_id == seed.TENANT_ID)) == 15
