"""The hours dashboard: actual against target for a week and a month (release 3). Weeks in the past are used so the clock does not matter."""
from datetime import date, datetime, timedelta, timezone

from app.models import AttendanceBreak, AttendanceRecord, LeaveRequest, LeaveType
from tests.conftest import company_db

MON = date(2026, 3, 2)  # Monday; the week is 2 to 8 March, the month is March 2026 (Sundays off, Mondays to Saturdays working)
DAY = 540               # target minutes a day: 09:00 to 19:00 less 60 minutes of lunch and tea


def H(user, role="employee", tenant="t1"):
    return {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user, "X-Dev-Role": role}


def member_id(client, who):
    return client.get("/api/me", headers=who).json()["member_id"]


def ist(d: date, hh: int, mm: int = 0) -> datetime:
    return (datetime(d.year, d.month, d.day, hh, mm) - timedelta(hours=5, minutes=30)).replace(tzinfo=timezone.utc)


def record(mid, d, cin=(9, 0), cout=(19, 0), status="present", tenant="t1"):
    with company_db(tenant) as db:
        db.add(AttendanceRecord(tenant_id=tenant, member_id=mid, work_date=d, status=status, source="manual",
                                check_in_at=ist(d, *cin) if cin else None, check_out_at=ist(d, *cout) if cout else None))
        db.commit()


def week(client, who, on=MON + timedelta(days=2), **q):
    qs = "".join(f"&{k}={v}" for k, v in q.items())
    r = client.get(f"/api/dashboard/hours?date={on.isoformat()}{qs}", headers=who)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_full_week_meets_the_target(client):
    e = H("e1")
    mid = member_id(client, e)
    for i in range(6):  # Monday to Saturday, 09:00 to 19:00
        record(mid, MON + timedelta(days=i))
    w = week(client, e)["week"]
    assert (w["start"], w["end"]) == ("2026-03-02", "2026-03-08")
    assert w["target_minutes"] == 6 * DAY and w["actual_minutes"] == 6 * DAY and w["balance_minutes"] == 0
    assert (w["working_days"], w["weekly_off_days"], w["holiday_days"], w["leave_days"], w["missing_checkout_days"]) == (6, 1, 0, 0, 0)
    m = week(client, e)["month"]
    assert m["start"] == "2026-03-01" and m["end"] == "2026-03-31" and m["working_days"] == 26  # 31 days less 5 Sundays
    assert m["target_minutes"] == 26 * DAY and m["actual_minutes"] == 6 * DAY and m["balance_minutes"] == 6 * DAY - 26 * DAY


def test_breaks_and_lunch_come_off_the_hours_worked(client):
    e = H("e1")
    mid = member_id(client, e)
    record(mid, MON)
    with company_db("t1") as db:  # a 45 minute break
        db.add(AttendanceBreak(tenant_id="t1", member_id=mid, work_date=MON, start_at=ist(MON, 12), end_at=ist(MON, 12, 45), note="Walk"))
        db.commit()
    w = week(client, e)["week"]
    assert w["actual_minutes"] == 600 - 45 - 60  # 10 h in the office, less the break, less the standard lunch and tea
    assert w["target_minutes"] == 6 * DAY


def test_holidays_leave_and_days_off_are_not_in_the_target(client):
    e, hr = H("e1"), H("hr1", "hr_admin")
    mid = member_id(client, e)
    assert client.post("/api/holidays", json={"date": "2026-03-04", "name": "Holi"}, headers=hr).status_code in (200, 201)  # Wednesday
    with company_db("t1") as db:
        lt = LeaveType(tenant_id="t1", name="Paid leave", paid=True, yearly_days=18)
        db.add(lt)
        db.flush()
        db.add(LeaveRequest(tenant_id="t1", member_id=mid, leave_type_id=lt.id, start_date=date(2026, 3, 5), end_date=date(2026, 3, 5), days=1, status="approved"))   # Thursday, full day
        db.add(LeaveRequest(tenant_id="t1", member_id=mid, leave_type_id=lt.id, start_date=date(2026, 3, 6), end_date=date(2026, 3, 6), half_day=True, days=0.5, status="approved"))  # Friday, half day
        db.commit()
    w = week(client, e)["week"]
    assert w["holiday_days"] == 1 and w["leave_days"] == 1.5 and w["working_days"] == 6 - 1 - 1.5
    assert w["target_minutes"] == round(3.5 * DAY)  # Monday, Tuesday, Saturday, and half of Friday
    assert w["actual_minutes"] == 0


def test_a_record_wins_over_leave_on_the_same_day(client):
    e = H("e1")
    mid = member_id(client, e)
    with company_db("t1") as db:
        lt = LeaveType(tenant_id="t1", name="Paid leave", paid=True, yearly_days=18)
        db.add(lt)
        db.flush()
        db.add(LeaveRequest(tenant_id="t1", member_id=mid, leave_type_id=lt.id, start_date=MON, end_date=MON, days=1, status="approved"))
        db.commit()
    record(mid, MON)
    w = week(client, e)["week"]
    assert w["leave_days"] == 0 and w["target_minutes"] == 6 * DAY and w["actual_minutes"] == DAY


def test_days_marked_by_hr_without_times(client):
    e = H("e1")
    mid = member_id(client, e)
    record(mid, MON, cin=None, cout=None, status="present")
    record(mid, MON + timedelta(days=1), cin=None, cout=None, status="half_day")
    record(mid, MON + timedelta(days=2), cin=None, cout=None, status="absent")
    assert week(client, e)["week"]["actual_minutes"] == DAY + DAY // 2


def test_a_missing_check_out_is_reported_and_counts_nothing(client):
    e = H("e1")
    mid = member_id(client, e)
    record(mid, MON, cout=None)
    w = week(client, e)["week"]
    assert w["missing_checkout_days"] == 1 and w["actual_minutes"] == 0


def test_hours_worked_on_a_day_off_are_extra(client):
    e = H("e1")
    mid = member_id(client, e)
    record(mid, MON + timedelta(days=6), cin=(10, 0), cout=(15, 0))  # a Sunday: 5 h in the office, 4 h after lunch
    w = week(client, e)["week"]
    assert w["actual_minutes"] == 240 and w["target_minutes"] == 6 * DAY


def test_days_outside_employment_have_no_target(client):
    hr, e = H("hr1", "hr_admin"), H("e1")
    r = client.post("/api/employees", json={"email": "new@example.test", "name": "New", "joining_date": "2026-03-05"}, headers=hr)
    assert r.status_code == 201
    mid = r.json()["id"]
    w = week(client, hr, member_id=mid)["week"]
    assert w["target_minutes"] == 3 * DAY  # Thursday, Friday, Saturday only


def test_the_future_is_refused_and_visibility_follows_attendance_rules(client):
    e, other, hr = H("e1"), H("e2"), H("hr1", "hr_admin")
    mine, theirs = member_id(client, e), member_id(client, other)
    tomorrow = (date.today() + timedelta(days=3)).isoformat()
    assert client.get(f"/api/dashboard/hours?date={tomorrow}", headers=e).status_code == 422
    assert client.get("/api/dashboard/hours?date=nonsense", headers=e).status_code == 422
    assert client.get(f"/api/dashboard/hours?member_id={theirs}", headers=e).status_code == 403
    assert client.get(f"/api/dashboard/hours?member_id={mine}", headers=hr).status_code == 200
    assert client.get("/api/dashboard/hours", headers=e).json()["member"]["id"] == mine


def test_the_current_week_counts_the_target_only_up_to_today(client):
    e = H("e1")
    d = client.get("/api/dashboard/hours", headers=e).json()
    w = d["week"]
    assert w["target_to_date_minutes"] <= w["target_minutes"]
    assert d["hours"]["target_minutes"] == DAY and d["hours"]["required_minutes"] == 600


def test_the_dashboard_is_per_company(client):
    a, b = H("e1", tenant="co-a"), H("e1", tenant="co-b")
    record(member_id(client, a), MON, tenant="co-a")
    assert week(client, a)["week"]["actual_minutes"] == DAY
    assert week(client, b)["week"]["actual_minutes"] == 0


# ---- release 5: an administrator can take the Dashboard menu away from a role -------------------------------------------------------------------------

def _remove_dashboard_from(client, role_key):
    admin = H("admin1", "admin")
    client.get("/api/me", headers=admin)
    roles = client.get("/api/org/roles", headers=admin).json()
    roles = roles["roles"] if isinstance(roles, dict) else roles
    r = next(x for x in roles if x["key"] == role_key)
    caps = [c for c in r["caps"] if c != "dashboard.view"]
    out = client.put(f"/api/org/roles/{r['id']}", headers=admin, json={"caps": caps})
    assert out.status_code == 200, out.text


def test_default_roles_hold_the_dashboard_capability_and_the_role_screen_lists_it(client):
    def caps(role):
        return set(client.get("/api/me", headers=H(f"u-{role}", role)).json()["caps"])
    for role in ("admin", "hr_admin", "payroll", "manager", "employee"):
        assert "dashboard.view" in caps(role), role
    client.get("/api/me", headers=H("admin1", "admin"))
    cat = client.get("/api/org/catalog", headers=H("admin1", "admin")).json()
    cat = cat.get("catalog", cat)
    assert any(c["key"] == "dashboard.view" and c["feature"] == "dashboard" for c in cat["capabilities"])


def test_a_role_without_dashboard_view_is_refused_but_keeps_attendance(client):
    e = H("e1")
    client.get("/api/me", headers=e)
    assert client.get("/api/dashboard/hours", headers=e).status_code == 200
    _remove_dashboard_from(client, "employee")
    assert client.get("/api/dashboard/hours", headers=e).status_code == 403
    me = client.get("/api/me", headers=e).json()
    assert "dashboard.view" not in me["caps"] and "attendance.view:own" in me["caps"]  # the menu goes, attendance stays
    assert client.get("/api/attendance/week", headers=e).status_code == 200


def test_the_dashboard_migration_keeps_it_for_roles_that_see_attendance():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0011_dashboard_capability.py"
    spec = importlib.util.spec_from_file_location("m0011", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.with_dashboard(["employees.view:own", "attendance.view:own"]) == ["employees.view:own", "attendance.view:own", "dashboard.view"]
    assert m.with_dashboard(["attendance.view:all", "dashboard.view"]) == ["attendance.view:all", "dashboard.view"]  # already there: unchanged
    assert m.with_dashboard(["employees.view:own"]) == ["employees.view:own"]  # no attendance: nothing added
