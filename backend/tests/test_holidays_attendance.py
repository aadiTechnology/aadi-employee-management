"""Holidays, the work week and attendance: who may do what, and the counts."""
import pytest
import importlib.util
from pathlib import Path


pytestmark = pytest.mark.usefixtures("five_day_week")


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


def add_employee(client, hr, email, **body):
    r = client.post("/api/employees", json={"email": email, "name": email.split("@")[0], **body}, headers=hr)
    assert r.status_code == 201, r.text
    return r.json()


# ---- holidays ---------------------------------------------------------------------------------------------------------

def test_hr_manages_holidays_and_everyone_can_read_them(client):
    hr, emp = H("hr1", "hr_admin"), H("e1", "employee")
    r = client.post("/api/holidays", json={"date": "2026-08-15", "name": " Independence Day "}, headers=hr)
    assert r.status_code == 201 and r.json()["name"] == "Independence Day" and r.json()["weekday"] == "Saturday"
    assert client.post("/api/holidays", json={"date": "2026-08-15", "name": "Again"}, headers=hr).status_code == 409
    seen = client.get("/api/holidays?year=2026", headers=emp)
    assert [h["date"] for h in seen.json()["holidays"]] == ["2026-08-15"]
    assert client.get("/api/holidays?year=2027", headers=emp).json()["holidays"] == []
    assert client.post("/api/holidays", json={"date": "2026-10-02", "name": "Gandhi Jayanti"}, headers=emp).status_code == 403
    hid = r.json()["id"]
    assert client.patch(f"/api/holidays/{hid}", json={"name": "Independence Day (India)"}, headers=hr).json()["name"] == "Independence Day (India)"
    assert client.patch(f"/api/holidays/{hid}", json={"date": "2026-08-16"}, headers=hr).json()["date"] == "2026-08-16"
    assert client.delete(f"/api/holidays/{hid}", headers=emp).status_code == 403
    assert client.delete(f"/api/holidays/{hid}", headers=hr).status_code == 204
    assert client.delete(f"/api/holidays/{hid}", headers=hr).status_code == 404


def test_holidays_are_per_company_and_validated(client):
    hr1, hr2 = H("hr1", "hr_admin"), H("hr2", "hr_admin", "t2")
    hid = client.post("/api/holidays", json={"date": "2026-01-26", "name": "Republic Day"}, headers=hr1).json()["id"]
    assert client.get("/api/holidays?year=2026", headers=hr2).json()["holidays"] == []
    assert client.post("/api/holidays", json={"date": "2026-01-26", "name": "Republic Day"}, headers=hr2).status_code == 201  # another company may use the same date
    assert client.patch(f"/api/holidays/{hid}", json={"name": "x"}, headers=hr2).status_code == 404
    assert client.post("/api/holidays", json={"date": "2026-02-01", "name": "  "}, headers=hr1).status_code == 422
    assert client.get("/api/holidays?year=1999", headers=hr1).status_code == 422


# ---- the work week ----------------------------------------------------------------------------------------------------

def test_only_the_administrator_changes_the_work_week(client):
    admin, hr, emp = H("ad1", "admin"), H("hr1", "hr_admin"), H("e1", "employee")
    assert client.put("/api/attendance/settings", json={"weekly_off": [6], "timezone": "Asia/Kolkata"}, headers=emp).status_code == 403
    assert client.put("/api/attendance/settings", json={"weekly_off": [6], "timezone": "Asia/Kolkata"}, headers=hr).status_code == 403
    r = client.put("/api/attendance/settings", json={"weekly_off": [5, 6, 6], "timezone": "Asia/Kolkata"}, headers=admin)
    assert r.json()["weekly_off_names"] == ["Saturday", "Sunday"]
    assert client.get("/api/attendance/settings", headers=emp).json()["weekly_off"] == [5, 6]
    assert client.put("/api/attendance/settings", json={"weekly_off": [7], "timezone": "Asia/Kolkata"}, headers=admin).status_code == 422
    assert client.put("/api/attendance/settings", json={"weekly_off": [0, 1, 2, 3, 4, 5, 6], "timezone": "Asia/Kolkata"}, headers=admin).status_code == 422
    assert client.put("/api/attendance/settings", json={"weekly_off": [6], "timezone": "Mars/Base"}, headers=admin).status_code == 422
    assert client.get("/api/attendance/settings", headers=H("e9", "employee", "t2")).json()["weekly_off"] == [5, 6]  # another company is unaffected


# ---- the check-in button ----------------------------------------------------------------------------------------------

def test_check_in_and_out(client):
    e = H("e1", "employee")
    assert client.get("/api/attendance/today", headers=e).json()["record"] is None
    r = client.post("/api/attendance/check-in", headers=e)
    assert r.status_code == 201 and r.json()["status"] == "present" and r.json()["source"] == "check_in" and r.json()["check_in"]
    assert client.post("/api/attendance/check-in", headers=e).status_code == 409
    early = client.post("/api/attendance/check-out", headers=e)  # minutes after checking in: needs a note (see test_working_hours.py)
    assert early.status_code == 422
    out = client.post("/api/attendance/check-out", json={"note": "Doctor's appointment"}, headers=e)
    assert out.status_code == 200 and out.json()["check_out"]
    assert out.json()["status"] == "present" and out.json()["checkout_note"] == "Doctor's appointment"  # no automatic half day
    assert client.post("/api/attendance/check-out", headers=e).status_code == 409
    assert client.get("/api/attendance/today", headers=e).json()["record"]["status"] == "present"


def test_check_out_needs_a_check_in(client):
    assert client.post("/api/attendance/check-out", headers=H("e1", "employee")).status_code == 409


def test_a_day_marked_by_hr_cannot_be_checked_into(client):
    hr, e = H("hr1", "hr_admin"), H("e1", "employee")
    me = client.get("/api/me", headers=e).json()["member_id"]
    today = client.get("/api/attendance/today", headers=e).json()["date"]
    assert client.put(f"/api/attendance/{me}/{today}", json={"status": "absent"}, headers=hr).status_code == 200
    r = client.post("/api/attendance/check-in", headers=e)
    assert r.status_code == 409 and "HR" in r.json()["detail"]


def test_cannot_check_in_outside_employment_dates(client):
    hr = H("hr1", "hr_admin")
    e = H("e1", "employee")
    me = client.get("/api/me", headers=e).json()["member_id"]
    client.get(f"/api/employees/{me}", headers=hr)  # creates the profile
    assert client.patch(f"/api/employees/{me}", json={"joining_date": "2999-01-01"}, headers=hr).status_code == 200
    assert client.post("/api/attendance/check-in", headers=e).status_code == 409


def test_a_role_without_the_capability_cannot_check_in(client):
    assert client.post("/api/attendance/check-in", headers=H("p1", "payroll")).status_code == 403


# ---- manual marking ---------------------------------------------------------------------------------------------------

def test_hr_marks_and_clears_attendance(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test")
    url = f"/api/attendance/{emp['id']}/2026-03-03"
    r = client.put(url, json={"status": "present", "check_in": "09:30", "check_out": "18:00", "note": "worked from client site"}, headers=hr)
    assert r.status_code == 200 and r.json()["check_in"] == "09:30" and r.json()["check_out"] == "18:00" and r.json()["source"] == "manual"
    assert client.put(url, json={"status": "absent"}, headers=hr).json()["status"] == "absent"  # correcting replaces the record
    assert client.put(url, json={"status": "sick"}, headers=hr).status_code == 422
    assert client.put(url, json={"status": "present", "check_in": "18:00", "check_out": "09:00"}, headers=hr).status_code == 422
    assert client.put(url, json={"status": "present", "check_in": "9.30"}, headers=hr).status_code == 422
    assert client.put(f"/api/attendance/{emp['id']}/2999-01-01", json={"status": "present"}, headers=hr).status_code == 422
    assert client.put(f"/api/attendance/{emp['id']}/not-a-date", json={"status": "present"}, headers=hr).status_code == 422
    assert client.put(f"/api/attendance/no-such-person/2026-03-03", json={"status": "present"}, headers=hr).status_code == 404
    assert client.put(url, json={"status": "present"}, headers=H("e1", "employee")).status_code == 403
    assert client.delete(url, headers=H("e1", "employee")).status_code == 403
    assert client.delete(url, headers=hr).status_code == 204
    assert client.delete(url, headers=hr).status_code == 404


def test_marking_respects_employment_dates_and_company(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test", joining_date="2026-03-10")
    assert client.put(f"/api/attendance/{emp['id']}/2026-03-09", json={"status": "present"}, headers=hr).status_code == 409
    assert client.put(f"/api/attendance/{emp['id']}/2026-03-10", json={"status": "present"}, headers=hr).status_code == 200
    assert client.put(f"/api/attendance/{emp['id']}/2026-03-11", json={"status": "present"}, headers=H("hr2", "hr_admin", "t2")).status_code == 404


# ---- viewing and the monthly counts -------------------------------------------------------------------------------------

def test_month_summary_counts_working_days_holidays_and_unmarked(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test")
    client.post("/api/holidays", json={"date": "2026-03-04", "name": "Weekday holiday"}, headers=hr)   # Wednesday: takes a working day away
    client.post("/api/holidays", json={"date": "2026-03-07", "name": "Saturday holiday"}, headers=hr)  # already a weekly off: changes nothing
    for day, status in [("2026-03-02", "present"), ("2026-03-03", "present"), ("2026-03-05", "present"), ("2026-03-06", "half_day"), ("2026-03-09", "absent")]:
        assert client.put(f"/api/attendance/{emp['id']}/{day}", json={"status": status}, headers=hr).status_code == 200
    s = client.get("/api/attendance/summary?month=2026-03", headers=hr).json()
    row = next(r for r in s["rows"] if r["member_id"] == emp["id"])
    assert s["holidays_on_working_days"] == 1
    assert row["working_days"] == 21  # 22 weekdays in March 2026, less the Wednesday holiday
    assert (row["present"], row["half_day"], row["absent"]) == (3, 1, 1)
    assert row["unmarked"] == 21 - 5 and row["payable_days"] == 3.5


def test_working_days_start_at_the_joining_date(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test", joining_date="2026-03-16")
    row = next(r for r in client.get("/api/attendance/summary?month=2026-03", headers=hr).json()["rows"] if r["member_id"] == emp["id"])
    assert row["working_days"] == 12  # 16 to 31 March: 12 weekdays


def test_the_work_week_changes_the_working_days(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test")
    client.put("/api/attendance/settings", json={"weekly_off": [6], "timezone": "Asia/Kolkata"}, headers=H("ad1", "admin"))  # six day week
    row = next(r for r in client.get("/api/attendance/summary?month=2026-03", headers=hr).json()["rows"] if r["member_id"] == emp["id"])
    assert row["working_days"] == 26  # 31 days less 5 Sundays


def test_month_for_one_person_shows_each_day(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test")
    client.post("/api/holidays", json={"date": "2026-03-04", "name": "Holi"}, headers=hr)
    client.put(f"/api/attendance/{emp['id']}/2026-03-02", json={"status": "present", "check_in": "09:00", "check_out": "17:30"}, headers=hr)
    m = client.get(f"/api/attendance?month=2026-03&member_id={emp['id']}", headers=hr).json()
    assert len(m["days"]) == 31
    by = {d["date"]: d for d in m["days"]}
    assert by["2026-03-01"]["kind"] == "weekly_off" and by["2026-03-04"]["kind"] == "holiday" and by["2026-03-04"]["holiday_name"] == "Holi"
    assert by["2026-03-02"]["kind"] == "working" and by["2026-03-02"]["record"]["check_in"] == "09:00"
    assert by["2026-03-03"]["record"] is None
    assert client.get("/api/attendance?month=2026-13", headers=hr).status_code == 422
    assert client.get("/api/attendance?month=March", headers=hr).status_code == 422


def test_who_sees_whose_attendance(client):
    hr, mgr = H("hr1", "hr_admin"), H("m1", "manager")
    mgr_id = client.get("/api/me", headers=mgr).json()["member_id"]
    report = add_employee(client, hr, "report@example.test", manager_id=mgr_id)
    other = add_employee(client, hr, "other@example.test")
    for who in (report, other):
        client.put(f"/api/attendance/{who['id']}/2026-03-02", json={"status": "present"}, headers=hr)
    team = {r["member_id"] for r in client.get("/api/attendance/summary?month=2026-03", headers=mgr).json()["rows"]}
    assert report["id"] in team and other["id"] not in team and mgr_id in team
    assert client.get(f"/api/attendance?month=2026-03&member_id={report['id']}", headers=mgr).status_code == 200
    assert client.get(f"/api/attendance?month=2026-03&member_id={other['id']}", headers=mgr).status_code == 403
    emp = H("e1", "employee")
    mine = client.get("/api/attendance/summary?month=2026-03", headers=emp).json()["rows"]
    assert len(mine) == 1 and mine[0]["email"] == "e1@example.test"
    assert client.get(f"/api/attendance?member_id={other['id']}", headers=emp).status_code == 403
    assert client.get("/api/attendance/summary?month=2026-03", headers=H("p1", "payroll")).status_code == 200
    assert len(client.get("/api/attendance/summary?month=2026-03", headers=H("p1", "payroll")).json()["rows"]) >= 3


def test_attendance_is_invisible_across_companies(client):
    hr1, hr2 = H("hr1", "hr_admin"), H("hr2", "hr_admin", "t2")
    emp = add_employee(client, hr1, "a@example.test")
    client.put(f"/api/attendance/{emp['id']}/2026-03-02", json={"status": "present"}, headers=hr1)
    assert emp["id"] not in {r["member_id"] for r in client.get("/api/attendance/summary?month=2026-03", headers=hr2).json()["rows"]}
    assert client.get(f"/api/attendance?month=2026-03&member_id={emp['id']}", headers=hr2).status_code == 404


def test_suspended_people_are_left_out_of_the_summary(client):
    hr = H("hr1", "hr_admin")
    emp = add_employee(client, hr, "a@example.test")
    client.get("/api/me", headers=hr)
    assert client.post(f"/api/org/users/{emp['id']}/suspend", headers=hr).status_code in (200, 204)
    assert emp["id"] not in {r["member_id"] for r in client.get("/api/attendance/summary?month=2026-03", headers=hr).json()["rows"]}


# ---- roles and the migration --------------------------------------------------------------------------------------------

def test_default_roles_hold_the_new_capabilities(client):
    def caps(role):
        return set(client.get("/api/me", headers=H(f"u-{role}", role)).json()["caps"])
    assert {"holidays.manage", "attendance.manage", "attendance.view:all", "attendance.checkin"} <= caps("hr_admin")
    assert {"holidays.view", "attendance.view:own", "attendance.checkin"} <= caps("employee")
    assert "attendance.manage" not in caps("employee") and "holidays.manage" not in caps("manager")
    assert "attendance.checkin" not in caps("payroll")
    assert {"attendance.view:team", "attendance.checkin"} <= caps("manager")


def _migration():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0003_holidays_attendance.py"
    spec = importlib.util.spec_from_file_location("m0003", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_gives_existing_roles_the_new_capabilities_without_changing_edits():
    m = _migration()
    old_employee = ["employees.view:own"]
    assert m.with_new_caps("employee", old_employee) == ["employees.view:own", "holidays.view", "attendance.view:own", "attendance.checkin"]
    edited = ["employees.view:own", "attendance.view:team"]  # an administrator already widened the scope: that is kept, not replaced
    assert m.with_new_caps("employee", edited) == ["employees.view:own", "attendance.view:team", "holidays.view", "attendance.checkin"]
    assert m.with_new_caps("employee", m.with_new_caps("employee", old_employee)) == m.with_new_caps("employee", old_employee)  # running twice adds nothing
    assert m.with_new_caps("some_custom_role", ["employees.view:own"]) == ["employees.view:own"]
