"""Employee Management's use of the organization kit: conformance with every other product, and the pinned copy."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from aadi_org import vendoring
from aadi_org.conformance import CONFORMANCE_TESTS
from app.main import create_app
from tests.conftest import make_settings

ACTORS = {"admin": ("u-admin", "A", "admin@example.test"), "limited": ("u-limited", "A", "limited@example.test"),
          "stranger": ("u-stranger", "A", "stranger@example.test"), "other": ("u-other", "B", "other@example.test")}


class Adapter:
    limited_role_key = "employee"

    def __init__(self, client, database):
        self.client, self.database = client, database

    def reset(self):
        with self.database.begin() as c:
            c.execute(text("TRUNCATE employee_profiles, designations, org_members, org_roles, org_departments, org_audit, app_users CASCADE"))

    def request(self, actor, method, path, json=None):
        user, tenant, email = ACTORS[actor]
        r = self.client.request(method, f"/api{path}", json=json, headers={"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": email})
        try:
            body = r.json() if r.content else None
        except ValueError:
            body = r.text
        return r.status_code, body


@pytest.fixture()
def adapter(database):
    with TestClient(create_app(make_settings())) as c:
        yield Adapter(c, database)


@pytest.mark.parametrize("name,fn", CONFORMANCE_TESTS, ids=[n for n, _ in CONFORMANCE_TESTS])
def test_employee_management_conforms_to_the_kit(adapter, name, fn):
    adapter.reset()
    fn(adapter)


def test_the_pinned_kit_copy_is_exactly_the_recorded_version():
    kit = Path(__file__).resolve().parents[1] / "aadi_org"
    assert vendoring.verify(kit, (kit.parent.parent.parent / "aadi-org-kit" / "VERSION").read_text().strip() if (kit.parent.parent.parent / "aadi-org-kit" / "VERSION").exists() else "0.3.0") == []


def test_default_roles(adapter):
    status, me = adapter.request("admin", "GET", "/org/me")
    assert status == 200 and me["member"]["role"] == "admin"
    status, roles = adapter.request("admin", "GET", "/org/roles")
    keys = {r["key"] for r in roles["roles"]} if isinstance(roles, dict) else {r["key"] for r in roles}
    assert {"admin", "hr_admin", "payroll", "manager", "employee"} <= keys
