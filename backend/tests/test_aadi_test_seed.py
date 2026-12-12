"""The Aadi-Test seed: 15 people, 3 departments, an employee record each, and safe to run twice."""
from sqlalchemy import func, select

from app import db as database
from app.models import Designation, EmployeeProfile
from app.org import M
from app import seed_aadi_test as seed


def test_seed_adds_the_company_once(client):
    assert seed.seed() is True
    assert seed.seed() is False
    with database.session() as db:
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
