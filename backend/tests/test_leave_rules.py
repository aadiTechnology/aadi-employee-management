"""The leave rules of the 2027 policy: earned one day a month, once-per-occasion leave, calendar-week maternity leave."""
from datetime import date, timedelta

from app import leaverules
from tests.conftest import as_role

HR = as_role("admin", user="hr")
EMP = as_role("employee", user="emp")
PATERNITY = {"name": "Paternity leave", "paid": True, "yearly_days": 2, "accrual": "event", "max_events": 2, "event_months": 6}


def make(client, **body):
    r = client.post("/api/leave/types", json=body, headers=HR)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def monday_after(days: int) -> date:
    d = date.today() + timedelta(days=days)
    return d + timedelta(days=(7 - d.weekday()) % 7)


def ask(client, type_id, start, end=None, **extra):
    return client.post("/api/leave/requests", json={"leave_type_id": type_id, "start_date": start.isoformat(), "end_date": (end or start).isoformat(), **extra}, headers=EMP)


def test_earned_days():
    assert leaverules.earned(12, 2027, 1, None) == 1 and leaverules.earned(12, 2027, 12, None) == 12
    assert leaverules.earned(12, 2027, 6, date(2027, 4, 20)) == 3  # April, May, June
    assert leaverules.earned(12, 2027, 3, date(2027, 4, 20)) == 0 and leaverules.earned(12, 2027, 12, date(2028, 1, 1)) == 0
    assert leaverules.months_after(date(2027, 8, 31), 6) == date(2028, 2, 29)


def test_an_earlier_request_cannot_use_days_a_later_one_needs():
    # 3 days already in March leave nothing spare for February, although February alone has 2 earned.
    assert leaverules.month_short_of(12, 2027, None, [(3, 3)], 2, 1) == (3, 0)
    assert leaverules.month_short_of(12, 2027, None, [(3, 2)], 2, 1) is None


def test_monthly_leave_is_limited_to_what_has_been_earned(client):
    t = make(client, name="Monthly paid leave", paid=True, yearly_days=12, accrual="monthly")
    start = monday_after(100)
    earned = start.month  # no joining date on record: earned from January
    weekdays = [start + timedelta(days=i) for i in range(30) if (start + timedelta(days=i)).weekday() < 5]
    over = ask(client, t, weekdays[0], weekdays[earned])  # one more day than earned
    if over.status_code != 422:  # the range crossed into the next month, where one more day is earned
        assert weekdays[earned].month != start.month, over.text
    else:
        assert "Not enough monthly paid leave" in over.json()["detail"]
        assert ask(client, t, weekdays[0]).status_code == 201


def test_marriage_leave_once_and_a_cancelled_request_does_not_count(client):
    t = make(client, name="Marriage leave", paid=True, yearly_days=3, accrual="event", max_events=1)
    a, b = monday_after(20), monday_after(60)
    assert "at most 3" in ask(client, t, a, a + timedelta(days=3)).json()["detail"]
    first = ask(client, t, a, a + timedelta(days=2))
    assert first.status_code == 201, first.text
    assert "can be taken once" in ask(client, t, b).json()["detail"]
    assert client.post(f"/api/leave/requests/{first.json()['id']}/cancel", headers=EMP).status_code == 200
    assert ask(client, t, b).status_code == 201


def test_paternity_needs_the_birth_date_and_six_months(client):
    t = make(client, **PATERNITY)
    day = monday_after(30)
    assert "date of the event" in ask(client, t, day).json()["detail"]
    assert "must be taken between" in ask(client, t, day, event_date=(day - timedelta(days=200)).isoformat()).json()["detail"]
    r = ask(client, t, day, event_date=(day - timedelta(days=10)).isoformat())
    assert r.status_code == 201 and r.json()["event_date"] == (day - timedelta(days=10)).isoformat()
    row = next(b for b in client.get("/api/leave/balance", headers=EMP).json()["balances"] if b["leave_type_id"] == t)
    assert row["events_left"] == 1 and row["available"] == 2


def test_maternity_counts_every_day_of_26_weeks_and_is_unpaid(client):
    t = make(client, name="Maternity leave", paid=False, yearly_days=182, accrual="event", calendar_days=True)
    start = monday_after(14)
    assert ask(client, t, start, start + timedelta(days=182)).status_code == 422  # one day too long
    assert "whole days" in ask(client, t, start, half_day=True).json()["detail"]
    r = ask(client, t, start, start + timedelta(days=181))
    assert r.status_code == 201, r.text
    assert r.json()["days"] == 182 and r.json()["leave_type"]["paid"] is False


def test_rules_that_make_no_sense_are_refused_and_old_types_work_as_before(client):
    for bad in ({"name": "a", "paid": False, "yearly_days": 0, "accrual": "monthly"}, {"name": "b", "paid": False, "yearly_days": 0, "accrual": "event"}):
        assert client.post("/api/leave/types", json=bad, headers=HR).status_code == 422
    types = client.get("/api/leave/types", headers=HR).json()["types"]
    assert {(t["name"], t["accrual"], t["calendar_days"]) for t in types} == {("Paid leave", "yearly", False), ("Unpaid leave", "yearly", False)}
