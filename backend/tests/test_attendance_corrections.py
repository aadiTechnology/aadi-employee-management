"""Attendance corrections: an employee asks to correct a finished day, HR or the person's manager approves or rejects with both versions in view."""
import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("five_day_week")


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


def setup(client):
    """HR, a manager, an employee who reports to the manager, and another manager. Returns headers and member ids."""
    hr, mgr, emp, other = H("hr1", "hr_admin"), H("m1", "manager"), H("e1", "employee"), H("m2", "manager")
    ids = {k: client.get("/api/me", headers=h).json()["member_id"] for k, h in (("hr", hr), ("mgr", mgr), ("emp", emp), ("other", other))}
    assert client.patch(f"/api/employees/{ids['emp']}", json={"manager_id": ids["mgr"]}, headers=hr).status_code == 200
    return hr, mgr, emp, other, ids


def day(back: int) -> str:
    return str(date.today() - timedelta(days=back))


def mark(client, hr, member, d, cin="09:00", cout="18:00"):
    r = client.put(f"/api/attendance/{member}/{d}", json={"status": "present", "check_in": cin, "check_out": cout}, headers=hr)
    assert r.status_code == 200, r.text


def ask(client, who, d, cin="09:30", cout="18:30", breaks=None, reason="Forgot to check in on time"):
    return client.post("/api/attendance/corrections", json={"date": d, "check_in": cin, "check_out": cout, "breaks": breaks or [], "reason": reason}, headers=who)


def record(client, hr, member, d):
    days = client.get(f"/api/attendance/week?date={d}&member_id={member}", headers=hr).json()["days"]
    return next(x for x in days if x["date"] == d)


def test_request_keeps_the_system_record_and_shows_both_versions(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    r = ask(client, emp, d, breaks=[{"start": "13:00", "end": "13:45", "note": "lunch"}])
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "pending" and c["reason"] == "Forgot to check in on time"
    assert c["system"]["check_in"] == "09:00" and c["system"]["check_out"] == "18:00" and c["system"]["breaks"] == []
    assert c["edited"]["check_in"] == "09:30" and c["edited"]["check_out"] == "18:30" and c["edited"]["break_minutes"] == 45
    assert c["edited"]["worked_minutes"] == 8 * 60 + 15  # 9 hours less a 45 minute break
    assert c["system"]["worked_minutes"] == 9 * 60
    # nothing changes until it is approved
    assert record(client, hr, ids["emp"], d)["record"]["check_in"] == "09:00"
    assert record(client, hr, ids["emp"], d)["break_minutes"] == 0
    # the manager (and only the manager) is told
    kinds = [n["kind"] for n in client.get("/api/notifications", headers=mgr).json()["items"]]
    assert "attendance.correction.requested" in kinds
    assert "attendance.correction.requested" not in [n["kind"] for n in client.get("/api/notifications", headers=other).json()["items"]]


def test_approval_applies_the_edit_and_keeps_the_history(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(3)
    mark(client, hr, ids["emp"], d)
    cid = ask(client, emp, d, breaks=[{"start": "13:00", "end": "13:30", "note": ""}]).json()["id"]
    listed = client.get("/api/attendance/corrections?to_approve=true", headers=mgr).json()["corrections"]
    assert [x["id"] for x in listed] == [cid] and listed[0]["can_approve"]
    ok = client.post(f"/api/attendance/corrections/{cid}/approve", json={"note": "fine"}, headers=mgr)
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    got = record(client, hr, ids["emp"], d)
    assert got["record"]["check_in"] == "09:30" and got["record"]["check_out"] == "18:30" and got["record"]["source"] == "corrected"
    assert got["break_minutes"] == 30 and got["worked_minutes"] == 9 * 60 - 30
    # the system-captured times stay on the request
    again = client.get("/api/attendance/corrections?status=approved", headers=emp).json()["corrections"][0]
    assert again["system"]["check_in"] == "09:00" and again["edited"]["check_in"] == "09:30" and again["decided_by"] == "m1@example.test"
    assert "attendance.correction.approved" in [n["kind"] for n in client.get("/api/notifications", headers=emp).json()["items"]]
    assert client.post(f"/api/attendance/corrections/{cid}/approve", json={}, headers=mgr).status_code == 409


def test_rejection_needs_a_reason_and_leaves_the_day_alone(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    cid = ask(client, emp, d).json()["id"]
    assert client.post(f"/api/attendance/corrections/{cid}/reject", json={"note": " "}, headers=hr).status_code == 422
    r = client.post(f"/api/attendance/corrections/{cid}/reject", json={"note": "Not what the door log shows"}, headers=hr)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert record(client, hr, ids["emp"], d)["record"]["check_in"] == "09:00"
    n = [x for x in client.get("/api/notifications", headers=emp).json()["items"] if x["kind"] == "attendance.correction.rejected"]
    assert n and "door log" in n[0]["message"]


def test_who_may_decide(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    cid = ask(client, emp, d).json()["id"]
    assert client.post(f"/api/attendance/corrections/{cid}/approve", json={}, headers=emp).status_code == 403   # not their own
    assert client.post(f"/api/attendance/corrections/{cid}/approve", json={}, headers=other).status_code == 403  # a manager of someone else
    assert client.get("/api/attendance/corrections?to_approve=true", headers=other).json()["corrections"] == []
    assert len(client.get("/api/attendance/corrections?to_approve=true", headers=hr).json()["corrections"]) == 1  # HR decides for everyone
    # HR asking for their own day cannot approve it either
    mark(client, hr, ids["hr"], d)
    mine = ask(client, hr, d).json()["id"]
    assert client.post(f"/api/attendance/corrections/{mine}/approve", json={}, headers=hr).status_code == 403


def test_the_seven_day_window_and_today_after_checkout(client):
    hr, mgr, emp, other, ids = setup(client)
    assert ask(client, emp, day(8)).status_code == 409
    assert ask(client, emp, str(date.today() + timedelta(days=1))).status_code == 409
    old = day(7)
    mark(client, hr, ids["emp"], old)
    assert ask(client, emp, old).status_code == 201  # the 7th day back is still inside the window
    # today: only after check-out
    today = str(date.today())
    assert ask(client, emp, today).status_code == 409
    assert client.post("/api/attendance/check-in", headers=emp).status_code == 201
    assert ask(client, emp, today, "09:00", "17:00").status_code == 409  # still checked in
    assert client.post("/api/attendance/check-out", json={"note": "doctor"}, headers=emp).status_code == 200
    r = ask(client, emp, today, "00:01", "23:58")
    assert r.status_code == 201, r.text


def test_a_day_hr_marked_as_absent_is_not_corrected_here(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    assert client.put(f"/api/attendance/{ids['emp']}/{d}", json={"status": "absent"}, headers=hr).status_code == 200
    r = ask(client, emp, d)
    assert r.status_code == 409 and "absent" in r.json()["detail"]


def test_a_day_with_no_record_can_be_added(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    c = ask(client, emp, d, "09:00", "17:30").json()
    assert c["system"]["exists"] is False and c["system_status"] == ""
    assert client.post(f"/api/attendance/corrections/{c['id']}/approve", json={}, headers=mgr).status_code == 200
    got = record(client, hr, ids["emp"], d)
    assert got["record"]["status"] == "present" and got["record"]["check_out"] == "17:30" and got["worked_minutes"] == 510


def test_one_waiting_request_per_day_and_withdraw(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    cid = ask(client, emp, d).json()["id"]
    assert ask(client, emp, d, "10:00", "18:00").status_code == 409
    assert client.post(f"/api/attendance/corrections/{cid}/withdraw", headers=mgr).status_code == 403
    assert client.post(f"/api/attendance/corrections/{cid}/withdraw", headers=emp).json()["status"] == "withdrawn"
    assert ask(client, emp, d, "10:00", "18:00").status_code == 201
    assert client.post(f"/api/attendance/corrections/{cid}/approve", json={}, headers=mgr).status_code == 409  # already withdrawn


def test_approval_refused_when_the_day_changed_after_the_request(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    cid = ask(client, emp, d).json()["id"]
    mark(client, hr, ids["emp"], d, "08:00", "17:00")  # HR edits the day meanwhile
    r = client.post(f"/api/attendance/corrections/{cid}/approve", json={}, headers=mgr)
    assert r.status_code == 409 and "changed" in r.json()["detail"]
    assert record(client, hr, ids["emp"], d)["record"]["check_in"] == "08:00"


@pytest.mark.parametrize("body, code", [
    ({"check_in": "18:00", "check_out": "09:00"}, 422),                                                      # out before in
    ({"check_in": "09:00", "check_out": "10:00", "reason": "  "}, 422),                                       # no reason
    ({"check_in": "09:00", "check_out": "18:00", "breaks": [{"start": "08:00", "end": "08:30"}]}, 422),      # break outside the day
    ({"check_in": "09:00", "check_out": "18:00", "breaks": [{"start": "12:00", "end": "13:00"}, {"start": "12:30", "end": "13:30"}]}, 422),  # overlap
    ({"check_in": "09:00", "check_out": "18:00"}, 422),                                                       # same as the system
    ({"check_in": "9am", "check_out": "18:00"}, 422),                                                         # not a time
])
def test_bad_requests_are_refused(client, body, code):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    r = ask(client, emp, d, body.get("check_in"), body.get("check_out"), body.get("breaks"), body.get("reason", "A real reason"))
    assert r.status_code == code, r.text


def test_the_week_view_tells_the_employee_what_they_can_correct(client):
    hr, mgr, emp, other, ids = setup(client)
    d = day(2)
    mark(client, hr, ids["emp"], d)
    mine = record(client, emp, ids["emp"], d)
    assert mine["can_correct"] is True and mine["correction"] is None
    cid = ask(client, emp, d).json()["id"]
    pending = record(client, emp, ids["emp"], d)
    assert pending["can_correct"] is False and pending["correction"]["status"] == "pending"
    client.post(f"/api/attendance/corrections/{cid}/reject", json={"note": "no"}, headers=mgr)
    again = record(client, emp, ids["emp"], d)
    assert again["can_correct"] is True and again["correction"]["status"] == "rejected"
    # a manager looking at someone else's week gets no correction fields set
    assert record(client, mgr, ids["emp"], d)["can_correct"] is False


def test_default_roles_and_the_migration_helper(client):
    def caps(role):
        return set(client.get("/api/me", headers=H(f"u-{role}", role)).json()["caps"])
    assert "attendance.approve:all" in caps("hr_admin") and "attendance.approve:team" in caps("manager")
    assert not any(c.startswith("attendance.approve") for c in caps("employee") | caps("payroll"))
    client.get("/api/me", headers=H("admin1", "admin"))
    cat = client.get("/api/org/catalog", headers=H("admin1", "admin")).json()
    cat = cat.get("catalog", cat)
    assert any(c["key"] == "attendance.approve" and c["feature"] == "attendance" for c in cat["capabilities"])
    spec = importlib.util.spec_from_file_location("m0012", Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0012_attendance_corrections.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.with_approve(["attendance.view:all", "attendance.manage"]) == ["attendance.view:all", "attendance.manage", "attendance.approve:all"]
    assert mod.with_approve(["leave.approve:team", "attendance.view:team"]) == ["leave.approve:team", "attendance.view:team", "attendance.approve:team"]
    assert mod.with_approve(["attendance.view:own", "attendance.checkin"]) == ["attendance.view:own", "attendance.checkin"]
    assert mod.with_approve(["attendance.manage", "attendance.approve:team"]) == ["attendance.manage", "attendance.approve:team"]
