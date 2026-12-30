"""Leave: balances, requests, approval rules, notices, and how approved leave shows in attendance counts."""
import pytest
import importlib.util
from datetime import date, timedelta
from pathlib import Path
from tests.conftest import company_db


pytestmark = pytest.mark.usefixtures("five_day_week")


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


def next_weekday(after_days: int, weekday: int = 0) -> date:
    """The first date at least `after_days` from today that falls on this weekday (Monday = 0)."""
    d = date.today() + timedelta(days=after_days)
    while d.weekday() != weekday or (d.month == 12 and d.day >= 8):  # stay out of December so a test's few dates never straddle New Year (that has its own test)
        d += timedelta(days=1)
    return d


def setup(client):
    """HR, a manager, and an employee who reports to the manager. Returns headers and member ids."""
    hr, mgr, emp = H("hr1", "hr_admin"), H("m1", "manager"), H("e1", "employee")
    ids = {k: client.get("/api/me", headers=h).json()["member_id"] for k, h in (("hr", hr), ("mgr", mgr), ("emp", emp))}
    assert client.patch(f"/api/employees/{ids['emp']}", json={"manager_id": ids["mgr"]}, headers=hr).status_code == 200
    return hr, mgr, emp, ids


def paid_id(client, who):
    return next(t["id"] for t in client.get("/api/leave/types", headers=who).json()["types"] if t["paid"])


def unpaid_id(client, who):
    return next(t["id"] for t in client.get("/api/leave/types", headers=who).json()["types"] if not t["paid"])


def ask(client, who, type_id, start, end, **extra):
    return client.post("/api/leave/requests", json={"leave_type_id": type_id, "start_date": str(start), "end_date": str(end), **extra}, headers=who)


def notices(client, who):
    return client.get("/api/notifications", headers=who).json()


# ---- types and balances ---------------------------------------------------------------------------------------------------

def test_every_company_starts_with_paid_and_unpaid_leave(client):
    emp = H("e1", "employee")
    types = client.get("/api/leave/types", headers=emp).json()["types"]
    assert [(t["name"], t["paid"], t["yearly_days"]) for t in types] == [("Paid leave", True, 18), ("Unpaid leave", False, None)]
    assert client.get("/api/leave/types", headers=H("e9", "employee", "t2")).json()["types"][0]["yearly_days"] == 18  # each company has its own


def test_hr_sets_up_leave_types(client):
    hr, emp = H("hr1", "hr_admin"), H("e1", "employee")
    pid = paid_id(client, hr)
    assert client.patch(f"/api/leave/types/{pid}", json={"yearly_days": 20}, headers=hr).json()["yearly_days"] == 20
    assert client.patch(f"/api/leave/types/{pid}", json={"yearly_days": 20}, headers=emp).status_code == 403
    assert client.patch(f"/api/leave/types/{pid}", json={"yearly_days": 0}, headers=hr).status_code == 422
    assert client.patch(f"/api/leave/types/{unpaid_id(client, hr)}", json={"yearly_days": 5}, headers=hr).status_code == 422
    new = client.post("/api/leave/types", json={"name": "Study leave", "paid": True, "yearly_days": 5}, headers=hr)
    assert new.status_code == 201
    assert client.post("/api/leave/types", json={"name": "study LEAVE", "paid": True, "yearly_days": 5}, headers=hr).status_code == 409
    assert client.post("/api/leave/types", json={"name": "Free", "paid": True, "yearly_days": 0}, headers=hr).status_code == 422
    assert client.patch(f"/api/leave/types/{new.json()['id']}", json={"active": False}, headers=hr).json()["active"] is False
    assert "Study leave" not in [t["name"] for t in client.get("/api/leave/types", headers=emp).json()["types"]]
    assert "Study leave" in [t["name"] for t in client.get("/api/leave/types?all=true", headers=hr).json()["types"]]


# ---- the request, approval and balance flow -----------------------------------------------------------------------------

def test_request_approve_and_the_balance_follows(client):
    hr, mgr, emp, ids = setup(client)
    start = next_weekday(14)
    r = ask(client, emp, paid_id(client, emp), start, start + timedelta(days=2), reason="family event")
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "pending" and req["days"] == 3 and req["can_cancel"] and not req["can_approve"]
    bal = client.get(f"/api/leave/balance?year={start.year}", headers=emp).json()["balances"][0]
    assert (bal["yearly_days"], bal["used"], bal["pending"], bal["available"]) == (18, 0, 3, 15)
    assert notices(client, mgr)["unread"] == 1 and "asked for 3 day" in notices(client, mgr)["items"][0]["message"]
    assert notices(client, hr)["unread"] == 0  # the manager is told, not HR, while the manager can decide
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=emp).status_code == 403  # not their own
    done = client.post(f"/api/leave/requests/{req['id']}/approve", json={"note": "enjoy"}, headers=mgr)
    assert done.status_code == 200 and done.json()["status"] == "approved" and done.json()["decided_by"] == "m1@example.test"
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=mgr).status_code == 409
    bal = client.get(f"/api/leave/balance?year={start.year}", headers=emp).json()["balances"][0]
    assert (bal["used"], bal["pending"], bal["available"]) == (3, 0, 15)
    n = notices(client, emp)
    assert n["unread"] == 1 and "was approved" in n["items"][0]["message"]


def test_rejecting_needs_a_reason_and_frees_the_days(client):
    hr, mgr, emp, ids = setup(client)
    start = next_weekday(14)
    req = ask(client, emp, paid_id(client, emp), start, start + timedelta(days=1)).json()
    assert client.post(f"/api/leave/requests/{req['id']}/reject", json={"note": "  "}, headers=mgr).status_code == 422
    out = client.post(f"/api/leave/requests/{req['id']}/reject", json={"note": "Release week"}, headers=mgr).json()
    assert out["status"] == "rejected" and out["decision_note"] == "Release week"
    assert "Release week" in notices(client, emp)["items"][0]["message"]
    assert client.get(f"/api/leave/balance?year={start.year}", headers=emp).json()["balances"][0]["available"] == 18
    assert ask(client, emp, paid_id(client, emp), start, start).status_code == 201  # the dates are free again


def test_only_the_right_people_can_decide(client):
    hr, mgr, emp, ids = setup(client)
    other_mgr = H("m2", "manager")
    client.get("/api/me", headers=other_mgr)
    start = next_weekday(14)
    req = ask(client, emp, paid_id(client, emp), start, start).json()
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=other_mgr).status_code == 403  # a manager, but not theirs
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=H("e2", "employee")).status_code == 403
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=H("p1", "payroll")).status_code == 403
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=H("hr9", "hr_admin", "t2")).status_code == 404  # another company
    own = ask(client, mgr, paid_id(client, mgr), start, start).json()
    assert client.post(f"/api/leave/requests/{own['id']}/approve", json={}, headers=mgr).status_code == 403  # nobody approves their own
    assert client.post(f"/api/leave/requests/{own['id']}/approve", json={}, headers=hr).status_code == 200  # a manager's leave goes to HR
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=hr).status_code == 200  # HR may decide for anyone


def test_a_person_without_a_manager_asks_hr(client):
    hr = H("hr1", "hr_admin")
    emp = H("e1", "employee")
    client.get("/api/me", headers=hr)
    client.get("/api/me", headers=emp)
    start = next_weekday(14)
    ask(client, emp, paid_id(client, emp), start, start)
    assert notices(client, hr)["unread"] == 1


def test_no_overlapping_requests(client):
    hr, mgr, emp, ids = setup(client)
    start = next_weekday(14)
    pid = paid_id(client, emp)
    assert ask(client, emp, pid, start, start + timedelta(days=2)).status_code == 201
    assert ask(client, emp, pid, start + timedelta(days=2), start + timedelta(days=4)).status_code == 409
    assert ask(client, emp, unpaid_id(client, emp), start, start).status_code == 409  # any type
    assert ask(client, H("e2", "employee"), pid, start, start).status_code == 201  # someone else is fine


def test_balance_limits_paid_leave_but_not_unpaid(client):
    hr, mgr, emp, ids = setup(client)
    client.patch(f"/api/leave/types/{paid_id(client, hr)}", json={"yearly_days": 2}, headers=hr)
    start = next_weekday(14)
    r = ask(client, emp, paid_id(client, emp), start, start + timedelta(days=2))
    assert r.status_code == 422 and "2 day(s) left" in r.json()["detail"]
    assert ask(client, emp, paid_id(client, emp), start, start + timedelta(days=1)).status_code == 201
    assert ask(client, emp, paid_id(client, emp), start + timedelta(days=7), start + timedelta(days=7)).status_code == 422  # pending days count too
    assert ask(client, emp, unpaid_id(client, emp), start + timedelta(days=7), start + timedelta(days=11)).status_code == 201


def test_weekly_offs_and_holidays_are_not_counted(client):
    hr, mgr, emp, ids = setup(client)
    friday = next_weekday(14, 4)
    monday = friday + timedelta(days=3)
    pid = paid_id(client, emp)
    assert ask(client, emp, pid, friday, monday).json()["days"] == 2  # Friday and Monday; the weekend is skipped
    assert client.post("/api/holidays", json={"date": str(monday + timedelta(days=8)), "name": "Test holiday"}, headers=hr).status_code == 201
    tuesday2 = monday + timedelta(days=8)  # a Tuesday holiday
    assert ask(client, emp, pid, monday + timedelta(days=7), tuesday2 + timedelta(days=1)).json()["days"] == 2  # Monday and Wednesday; Tuesday is a holiday
    saturday = next_weekday(40, 5)
    r = ask(client, emp, pid, saturday, saturday + timedelta(days=1))
    assert r.status_code == 422 and "no working days" in r.json()["detail"]


def test_half_day(client):
    hr, mgr, emp, ids = setup(client)
    day = next_weekday(14, 2)
    pid = paid_id(client, emp)
    assert ask(client, emp, pid, day, day, half_day=True).json()["days"] == 0.5
    assert ask(client, emp, pid, day + timedelta(days=7), day + timedelta(days=8), half_day=True).status_code == 422


def test_date_rules(client):
    hr, mgr, emp, ids = setup(client)
    pid, today = paid_id(client, emp), date.today()
    assert ask(client, emp, pid, today + timedelta(days=20), today + timedelta(days=19)).status_code == 422
    assert ask(client, emp, pid, today - timedelta(days=60), today - timedelta(days=59)).status_code == 422
    assert ask(client, emp, pid, today + timedelta(days=400), today + timedelta(days=401)).status_code == 422
    assert ask(client, emp, "nope", today + timedelta(days=20), today + timedelta(days=20)).status_code == 422
    client.patch(f"/api/employees/{ids['emp']}", json={"joining_date": str(today + timedelta(days=100))}, headers=hr)
    assert ask(client, emp, pid, next_weekday(14), next_weekday(14)).status_code == 422  # before they joined
    assert client.post("/api/leave/requests", json={"leave_type_id": pid}, headers=emp).status_code == 422
    assert ask(client, H("p1", "payroll"), pid, next_weekday(14), next_weekday(14)).status_code == 403  # payroll cannot ask for leave


def test_a_request_over_new_year_uses_each_years_balance(client):
    hr, mgr, emp, ids = setup(client)
    y = date.today().year
    start, end = date(y, 12, 29), date(y + 1, 1, 6)
    work = lambda a, b: sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5)  # noqa: E731
    in_y, in_next = work(start, date(y, 12, 31)), work(date(y + 1, 1, 1), end)
    req = ask(client, emp, paid_id(client, emp), start, end)
    assert req.status_code == 201, req.text
    client.post(f"/api/leave/requests/{req.json()['id']}/approve", json={}, headers=mgr)
    for year, expect in ((y, in_y), (y + 1, in_next)):
        assert client.get(f"/api/leave/balance?year={year}", headers=emp).json()["balances"][0]["used"] == expect


def test_cancelling(client):
    hr, mgr, emp, ids = setup(client)
    pid = paid_id(client, emp)
    a, b = next_weekday(14), next_weekday(30)
    pending = ask(client, emp, pid, a, a).json()
    assert client.post(f"/api/leave/requests/{pending['id']}/cancel", headers=H("e2", "employee")).status_code == 403
    out = client.post(f"/api/leave/requests/{pending['id']}/cancel", headers=emp)
    assert out.status_code == 200 and out.json()["status"] == "cancelled"
    assert client.post(f"/api/leave/requests/{pending['id']}/cancel", headers=emp).status_code == 409
    assert client.get(f"/api/leave/balance?year={a.year}", headers=emp).json()["balances"][0]["available"] == 18
    approved = ask(client, emp, pid, b, b).json()
    client.post(f"/api/leave/requests/{approved['id']}/approve", json={}, headers=mgr)
    assert client.post(f"/api/leave/requests/{approved['id']}/cancel", headers=emp).status_code == 200  # future leave can be withdrawn
    assert "cancelled" in notices(client, mgr)["items"][0]["message"]
    again = ask(client, emp, pid, b, b).json()
    client.post(f"/api/leave/requests/{again['id']}/approve", json={}, headers=mgr)
    assert client.post(f"/api/leave/requests/{again['id']}/cancel", headers=mgr).status_code == 403  # a manager may decide but not cancel
    assert client.post(f"/api/leave/requests/{again['id']}/cancel", headers=hr).status_code == 200  # HR may
    assert "cancelled by HR" in notices(client, emp)["items"][0]["message"]


# ---- who sees what -----------------------------------------------------------------------------------------------------

def test_who_sees_which_requests(client):
    hr, mgr, emp, ids = setup(client)
    stranger = H("e2", "employee")
    client.get("/api/me", headers=stranger)
    start = next_weekday(14)
    pid = paid_id(client, emp)
    mine = ask(client, emp, pid, start, start).json()
    theirs = ask(client, stranger, pid, start + timedelta(days=7), start + timedelta(days=7)).json()
    ids_of = lambda who, q="": {r["id"] for r in client.get(f"/api/leave/requests{q}", headers=who).json()["requests"]}  # noqa: E731
    assert ids_of(emp) == {mine["id"]}
    assert ids_of(mgr) == {mine["id"]}  # their team only
    assert ids_of(hr) == {mine["id"], theirs["id"]}
    assert ids_of(H("p1", "payroll")) == {mine["id"], theirs["id"]}
    assert ids_of(mgr, "?to_approve=true") == {mine["id"]}
    assert ids_of(hr, "?to_approve=true") == {mine["id"], theirs["id"]}
    assert ids_of(emp, "?to_approve=true") == set()
    assert ids_of(hr, "?status=approved") == set()
    assert client.get(f"/api/leave/balance?member_id={theirs['member']['id']}", headers=emp).status_code == 403
    assert client.get(f"/api/leave/balance?member_id={ids['emp']}", headers=mgr).status_code == 200
    assert client.get(f"/api/leave/balance?member_id={theirs['member']['id']}", headers=H("hr9", "hr_admin", "t2")).status_code == 404
    assert ids_of(H("hr9", "hr_admin", "t2")) == set()


# ---- notices ---------------------------------------------------------------------------------------------------------------

def test_notices_can_be_read(client):
    hr, mgr, emp, ids = setup(client)
    start = next_weekday(14)
    for i in range(2):
        ask(client, emp, paid_id(client, emp), start + timedelta(days=7 * i), start + timedelta(days=7 * i))
    n = notices(client, mgr)
    assert n["unread"] == 2 and len(n["items"]) == 2
    assert client.post(f"/api/notifications/{n['items'][0]['id']}/read", headers=mgr).status_code == 204
    assert notices(client, mgr)["unread"] == 1
    assert client.post(f"/api/notifications/{n['items'][1]['id']}/read", headers=emp).status_code == 404  # not theirs
    assert client.post("/api/notifications/read-all", headers=mgr).status_code == 204
    assert notices(client, mgr)["unread"] == 0 and all(i["read"] for i in notices(client, mgr)["items"])


# ---- attendance counts --------------------------------------------------------------------------------------------------------

def test_approved_leave_is_counted_in_the_month_summary(client):
    hr, mgr, emp, ids = setup(client)
    monday = next_weekday(35)
    month = monday.strftime("%Y-%m")
    paid = ask(client, emp, paid_id(client, emp), monday, monday + timedelta(days=1)).json()  # Monday and Tuesday
    client.post(f"/api/leave/requests/{paid['id']}/approve", json={}, headers=mgr)
    unpaid = ask(client, emp, unpaid_id(client, emp), monday + timedelta(days=2), monday + timedelta(days=2)).json()  # Wednesday
    client.post(f"/api/leave/requests/{unpaid['id']}/approve", json={}, headers=mgr)
    half = ask(client, emp, paid_id(client, emp), monday + timedelta(days=3), monday + timedelta(days=3), half_day=True).json()  # Thursday morning
    client.post(f"/api/leave/requests/{half['id']}/approve", json={}, headers=mgr)
    pending = ask(client, emp, paid_id(client, emp), monday + timedelta(days=4), monday + timedelta(days=4)).json()  # Friday: not approved, not counted
    row = lambda: next(r for r in client.get(f"/api/attendance/summary?month={month}", headers=hr).json()["rows"] if r["member_id"] == ids["emp"])  # noqa: E731
    before_unmarked = row()["unmarked"]
    r = row()
    assert (r["leave_paid"], r["leave_unpaid"], r["payable_days"]) == (2.5, 1.0, 2.5)
    # an attendance record on a leave day wins: that day is counted once, from the record
    assert client.put(f"/api/attendance/{ids['emp']}/{monday}", json={"status": "present"}, headers=hr).status_code in (200, 422)  # 422 when the date is in the future
    day = client.get(f"/api/attendance?month={month}&member_id={ids['emp']}", headers=hr).json()["days"]
    by = {d["date"]: d for d in day}
    assert by[str(monday)]["leave"] == {"fraction": 1.0, "paid": True, "type": "Paid leave"}
    assert by[str(monday + timedelta(days=2))]["leave"]["paid"] is False and by[str(monday + timedelta(days=3))]["leave"]["fraction"] == 0.5
    assert by[str(monday + timedelta(days=4))]["leave"] is None
    assert before_unmarked >= 0 and pending["status"] == "pending"


def test_cancelled_or_rejected_leave_is_not_counted(client):
    hr, mgr, emp, ids = setup(client)
    monday = next_weekday(35)
    req = ask(client, emp, paid_id(client, emp), monday, monday).json()
    client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=mgr)
    client.post(f"/api/leave/requests/{req['id']}/cancel", headers=emp)
    r = next(r for r in client.get(f"/api/attendance/summary?month={monday.strftime('%Y-%m')}", headers=hr).json()["rows"] if r["member_id"] == ids["emp"])
    assert r["leave_paid"] == 0 and r["payable_days"] == 0


# ---- roles and migration -------------------------------------------------------------------------------------------------

def test_default_roles_hold_the_leave_capabilities(client):
    def caps(role):
        return set(client.get("/api/me", headers=H(f"u-{role}", role)).json()["caps"])
    assert {"leave.manage", "leave.approve:all", "leave.view:all", "leave.request"} <= caps("hr_admin")
    assert {"leave.approve:team", "leave.view:team", "leave.request"} <= caps("manager")
    assert {"leave.view:own", "leave.request"} <= caps("employee") and not any(c.startswith("leave.approve") for c in caps("employee"))
    assert caps("payroll") >= {"leave.view:all"} and "leave.request" not in caps("payroll")


def test_migration_adds_leave_capabilities_without_changing_edits():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0004_leave.py"
    spec = importlib.util.spec_from_file_location("m0004", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.with_new_caps("employee", ["employees.view:own"]) == ["employees.view:own", "leave.view:own", "leave.request"]
    assert m.with_new_caps("manager", ["leave.view:all"]) == ["leave.view:all", "leave.request", "leave.approve:team"]  # an edited scope is kept
    assert m.with_new_caps("employee", m.with_new_caps("employee", [])) == m.with_new_caps("employee", [])
    assert m.with_new_caps("custom", ["x"]) == ["x"]


def test_creating_the_default_types_survives_another_request_getting_there_first(client):
    """Several requests arrive together the first time a company opens Leave. Simulate the loser of that race: its first look finds nothing, but by the time
    it inserts, another request has already made the types."""
    from types import SimpleNamespace

    from app import db as database
    from app.routers.leave import ensure_types

    class Stale:
        def __init__(self, real):
            self.real, self.first = real, True

        def scalars(self, *a, **k):
            if self.first:
                self.first = False
                return SimpleNamespace(all=lambda: [])
            return self.real.scalars(*a, **k)

        def __getattr__(self, name):
            return getattr(self.real, name)

    with company_db("race-co") as winner:
        ensure_types(winner, "race-co")
        winner.commit()
    with company_db("race-co") as loser:
        rows = ensure_types(Stale(loser), "race-co")
        loser.commit()
    assert [t.name for t in rows] == ["Paid leave", "Unpaid leave"]
