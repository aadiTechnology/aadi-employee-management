"""One company never sees another's data: by the application's guard AND by the database's own policy (the app under test signs in as an ordinary login)."""
import pytest
from sqlalchemy import func, select, text

from aadi_org import tenancy
from app import db as app_db
from app.models import Base, Holiday, PushDevice
from app.org import M
from tests.conftest import as_role, company_db

TOKEN = "ExponentPushToken[abcdefghij0123456789]"


def hr(tenant, user):
    return as_role("admin", tenant=tenant, user=user)


def add_holiday(client, headers, name):
    r = client.post("/api/holidays", json={"date": "2026-08-14", "name": name}, headers=headers)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_every_company_table_has_the_database_policy(client, database):
    with database.connect() as c:
        secured = {r[0] for r in c.execute(text("SELECT relname FROM pg_class WHERE relrowsecurity AND relforcerowsecurity"))}
    assert secured == set(tenancy.tenant_tables(Base)), "a table with tenant_id needs a revision that calls tenancy.enable_rls"


def test_the_app_under_test_is_not_a_superuser(client):
    with app_db.session() as db:
        assert db.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one() == (False, False)


def test_one_company_cannot_see_change_or_delete_another_companys_rows(client):
    a, b = hr("co-a", "ann"), hr("co-b", "bo")
    hid = add_holiday(client, a, "A's day")
    add_holiday(client, b, "B's day")
    assert [h["name"] for h in client.get("/api/holidays?year=2026", headers=a).json()["holidays"]] == ["A's day"]
    assert client.patch(f"/api/holidays/{hid}", json={"name": "taken"}, headers=b).status_code == 404
    assert client.delete(f"/api/holidays/{hid}", headers=b).status_code == 404
    assert [h["name"] for h in client.get("/api/holidays?year=2026", headers=a).json()["holidays"]] == ["A's day"]
    assert {u["email"] for u in client.get("/api/org/users", headers=a).json()} == {"ann@example.test"}


def test_a_query_without_a_company_is_refused_and_raw_sql_returns_nothing(client):
    add_holiday(client, hr("co-a", "ann"), "A's day")
    with app_db.session() as db:
        with pytest.raises(tenancy.TenantNotSet):
            db.scalar(select(func.count()).select_from(Holiday))
        with pytest.raises(tenancy.TenantNotSet):
            db.scalars(select(M.Member)).all()
    with app_db.session() as db:
        assert db.execute(text("SELECT count(*) FROM holidays")).scalar() == 0  # the database's own policy, with the guard bypassed
    with company_db("co-b") as db:
        assert db.execute(text("SELECT count(*) FROM holidays")).scalar() == 0
    with company_db("co-a") as db:
        assert db.execute(text("SELECT count(*) FROM holidays")).scalar() == 1


def test_a_phone_used_by_someone_in_another_company_moves_there(client):
    a, b = hr("co-a", "ann"), hr("co-b", "bo")
    assert client.post("/api/devices", json={"token": TOKEN}, headers=a).status_code == 204
    assert client.post("/api/devices", json={"token": TOKEN}, headers=b).status_code == 204
    with company_db("co-a") as db:
        assert db.scalars(select(PushDevice)).all() == []
    with company_db("co-b") as db:
        assert [d.token for d in db.scalars(select(PushDevice)).all()] == [TOKEN]
