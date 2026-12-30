"""Tests need PostgreSQL. Start a local one, for example:
docker run -d --name employees-test-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=employees_test -p 15442:5432 postgres:16-alpine
Override with EMPLOYEES_TEST_DATABASE_URL.
"""

import os
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from aadi_org import tenancy
from app import db as app_db
from app import migrate
from app.config import Settings, _normalise_url
from app.main import create_app

TEST_URL = _normalise_url(os.environ.get("EMPLOYEES_TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:15442/employees_test"))


# The app under test signs in as an ordinary login, as in production: a superuser would skip row-level security and the tests would prove nothing.
APP_URL = make_url(TEST_URL).set(username="employees_app_test", password="app-test-only").render_as_string(hide_password=False)


def make_settings(**over) -> Settings:
    base = dict(app_env="test", database_url=APP_URL, auth_mode="dev", app_base_url="http://testserver", session_secret="test-secret",
                identity_issuer_url="", identity_client_id="", identity_client_secret="")
    base.update(over)
    return Settings(**base)


@pytest.fixture(scope="session", autouse=True)
def database():
    eng = create_engine(TEST_URL)
    try:
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        pytest.skip("PostgreSQL test database is not reachable", allow_module_level=True)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    migrate.upgrade(TEST_URL)
    with pytest.MonkeyPatch.context() as env:  # the same function that sets up the runtime login in production
        env.setenv("MIGRATION_DATABASE_URL", TEST_URL)
        env.setenv("DATABASE_URL", APP_URL)
        migrate.ensure_runtime_role()
    yield eng


@pytest.fixture(autouse=True)
def clean(database):
    with database.begin() as c:
        c.execute(text("TRUNCATE attendance_breaks, tenant_ui_config, push_devices, payroll_lines, payroll_runs, salary_structures, notifications, leave_requests, leave_types, attendance_records, attendance_settings, holidays, employee_profiles, designations, app_users, org_members, org_roles, org_departments, org_audit CASCADE"))


@pytest.fixture()
def client():
    with TestClient(create_app(make_settings())) as c:
        yield c


@pytest.fixture()
def five_day_week(monkeypatch):
    """The company default is a Monday to Saturday week. The leave and payroll tests were written around Saturday and Sunday off, so they ask for that
    default explicitly (a company without saved settings, and a settings row created without weekly_off)."""
    from app import models, workcalendar

    monkeypatch.setattr(workcalendar, "DEFAULT_WEEKLY_OFF", "5,6")
    monkeypatch.setattr(models.AttendanceSettings.__table__.c.weekly_off.default, "arg", "5,6")


def as_role(role: str, tenant: str = "t1", user: str = "u-" + "x") -> dict:
    return {"X-Dev-Tenant": tenant, "X-Dev-User": user, "X-Dev-Role": role}


@contextmanager
def company_db(tenant: str):
    """A test's own session, limited to one company like everything else."""
    with app_db.session() as db:
        tenancy.scope(db, tenant)
        yield db
