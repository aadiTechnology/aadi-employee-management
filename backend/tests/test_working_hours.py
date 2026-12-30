"""Working hours, the early check-out note, short breaks and the week view (release 2)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models import AttendanceBreak, AttendanceRecord
from tests.conftest import company_db

IST = ZoneInfo("Asia/Kolkata")


def not_just_after_midnight():
    """Times of day are read as today's, so a test that places a break shortly before now cannot run in the first two hours of the day."""
    if datetime.now(IST).hour < 2:
        pytest.skip("too close to midnight in the company's time zone")


def H(user, role="employee", tenant="t1"):
    return {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user, "X-Dev-Role": role}


def check_in_hours_ago(client, who, hours, tenant="t1"):
    """Checks in, then moves the check-in back in time so a long day can be tested."""
    r = client.post("/api/attendance/check-in", headers=who)
    assert r.status_code == 201, r.text
    with company_db(tenant) as db:
        rec = db.scalar(select(AttendanceRecord))
        rec.check_in_at = datetime.now(timezone.utc) - timedelta(hours=hours)
        db.commit()


# ---- the company's working hours -------------------------------------------------------------------------------------

def test_default_hours_are_monday_to_saturday_nine_to_seven_with_an_hour_of_lunch(client):
    s = client.get("/api/attendance/settings", headers=H("e1")).json()
    assert s["weekly_off"] == [6] and s["weekly_off_names"] == ["Sunday"]
    assert (s["work_start"], s["work_end"], s["lunch_minutes"]) == ("09:00", "19:00", 60)
    assert (s["required_minutes"], s["target_minutes"]) == (600, 540)
    assert s["can_edit"] is False and client.get("/api/attendance/settings", headers=H("ad1", "admin")).json()["can_edit"] is True


def test_only_the_administrator_changes_the_hours_and_they_are_validated(client):
    admin, hr, emp = H("ad1", "admin"), H("hr1", "hr_admin"), H("e1")
    body = {"weekly_off": [6], "timezone": "Asia/Kolkata", "work_start": "09:30", "work_end": "18:30", "lunch_minutes": 45}
    assert client.put("/api/attendance/settings", json=body, headers=hr).status_code == 403
    assert client.put("/api/attendance/settings", json=body, headers=emp).status_code == 403
    r = client.put("/api/attendance/settings", json=body, headers=admin)
    assert r.status_code == 200 and (r.json()["required_minutes"], r.json()["target_minutes"]) == (540, 495)
    assert client.get("/api/attendance/settings", headers=emp).json()["work_start"] == "09:30"
    for bad in ({"work_start": "9:30"}, {"work_start": "25:00"}, {"work_end": "09:00"}, {"work_end": "09:30"}, {"lunch_minutes": -1}, {"lunch_minutes": 541}, {"lunch_minutes": 300}):
        assert client.put("/api/attendance/settings", json={**body, **bad}, headers=admin).status_code == 422, bad
    assert client.put("/api/attendance/settings", json={"weekly_off": [6], "timezone": "Asia/Kolkata"}, headers=admin).json()["work_start"] == "09:30"  # not sent: kept
    assert client.get("/api/attendance/settings", headers=H("e9", tenant="t2")).json()["work_start"] == "09:00"  # another company is unaffected


# ---- check-out before the full hours ---------------------------------------------------------------------------------

def test_leaving_early_needs_a_note_and_the_day_stays_present(client):
    e = H("e1")
    client.post("/api/attendance/check-in", headers=e)
    r = client.post("/api/attendance/check-out", headers=e)
    assert r.status_code == 422 and "note" in r.json()["detail"].lower()
    assert client.post("/api/attendance/check-out", json={"note": "   "}, headers=e).status_code == 422  # blank is not a note
    t = client.get("/api/attendance/today", headers=e).json()
    assert t["check_out_at"] is None and t["required_minutes"] == 600 and t["worked_minutes"] < 5
    out = client.post("/api/attendance/check-out", json={"note": "Family function"}, headers=e)
    assert out.status_code == 200 and out.json()["status"] == "present" and out.json()["checkout_note"] == "Family function"


def test_a_full_day_needs_no_note(client):
    e = H("e1")
    check_in_hours_ago(client, e, 10.1)
    out = client.post("/api/attendance/check-out", headers=e)
    assert out.status_code == 200 and out.json()["checkout_note"] == "" and out.json()["status"] == "present"


def test_break_time_counts_against_the_full_day(client):
    e = H("e1")
    check_in_hours_ago(client, e, 10.1)  # 10 h 06 min since checking in
    with company_db("t1") as db:
        rec = db.scalar(select(AttendanceRecord))
        db.add(AttendanceBreak(tenant_id="t1", member_id=rec.member_id, work_date=rec.work_date, start_at=rec.check_in_at + timedelta(hours=1),
                               end_at=rec.check_in_at + timedelta(hours=1, minutes=30), note="Tea"))
        db.commit()
    t = client.get("/api/attendance/today", headers=e).json()
    assert 570 <= t["worked_minutes"] <= 580  # about 10 h 06 min minus the 30 min break: short of the 10 h required
    assert client.post("/api/attendance/check-out", headers=e).status_code == 422
    assert client.post("/api/attendance/check-out", json={"note": "Left 25 minutes early"}, headers=e).status_code == 200


# ---- short breaks ----------------------------------------------------------------------------------------------------

def test_start_and_end_a_break_with_a_note(client):
    e = H("e1")
    assert client.post("/api/attendance/breaks/start", json={"note": "Tea"}, headers=e).status_code == 409  # not checked in
    client.post("/api/attendance/check-in", headers=e)
    b = client.post("/api/attendance/breaks/start", json={"note": "Tea"}, headers=e)
    assert b.status_code == 201 and b.json()["open"] is True and b.json()["note"] == "Tea"
    assert client.post("/api/attendance/breaks/start", headers=e).status_code == 409  # one at a time
    assert client.get("/api/attendance/today", headers=e).json()["open_break"] is True
    assert client.post("/api/attendance/check-out", json={"note": "x"}, headers=e).status_code == 409  # end the break first
    done = client.post("/api/attendance/breaks/end", headers=e)
    assert done.status_code == 200 and done.json()["open"] is False
    assert client.post("/api/attendance/breaks/end", headers=e).status_code == 409
    t = client.get("/api/attendance/today", headers=e).json()
    assert len(t["breaks"]) == 1 and t["open_break"] is False


def test_a_break_added_afterwards_must_fit_the_day_and_not_overlap(client):
    not_just_after_midnight()
    e = H("e1")
    check_in_hours_ago(client, e, 1.5)
    now = datetime.now(IST)
    t0 = now - timedelta(minutes=70)
    fmt = lambda d: d.strftime("%H:%M")  # noqa: E731
    ok = client.post("/api/attendance/breaks", json={"start": fmt(t0), "end": fmt(t0 + timedelta(minutes=10)), "note": "Call"}, headers=e)
    assert ok.status_code == 201
    assert client.post("/api/attendance/breaks", json={"start": fmt(t0 + timedelta(minutes=5)), "end": fmt(t0 + timedelta(minutes=20))}, headers=e).status_code == 409
    assert client.post("/api/attendance/breaks", json={"start": fmt(now - timedelta(minutes=100)), "end": fmt(now - timedelta(minutes=95))}, headers=e).status_code == 422  # before check-in
    assert client.post("/api/attendance/breaks", json={"start": fmt(t0 + timedelta(minutes=30)), "end": fmt(t0 + timedelta(minutes=30))}, headers=e).status_code == 422  # no length
    assert client.post("/api/attendance/breaks", json={"start": "xx", "end": "10:00"}, headers=e).status_code == 422
    bid = ok.json()["id"]
    assert client.delete(f"/api/attendance/breaks/{bid}", headers=H("e2")).status_code == 404  # not theirs
    assert client.delete(f"/api/attendance/breaks/{bid}", headers=e).status_code == 204
    assert client.get("/api/attendance/today", headers=e).json()["breaks"] == []


def test_breaks_belong_to_one_company(client):
    a, b = H("e1", tenant="co-a"), H("e1", tenant="co-b")
    client.post("/api/attendance/check-in", headers=a)
    client.post("/api/attendance/breaks/start", headers=a)
    client.post("/api/attendance/check-in", headers=b)
    assert client.get("/api/attendance/today", headers=b).json()["breaks"] == []


# ---- the week view ---------------------------------------------------------------------------------------------------

def test_the_week_runs_monday_to_sunday_and_future_dates_are_refused(client):
    e = H("e1")
    client.post("/api/attendance/check-in", headers=e)
    w = client.get("/api/attendance/week", headers=e).json()
    assert [d["weekday"] for d in w["days"]] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    assert w["week_start"] == w["days"][0]["date"] and w["week_end"] == w["days"][6]["date"] and w["can_go_next"] is False
    today = next(d for d in w["days"] if d["date"] == w["today"])
    assert today["record"]["check_in"] and today["worked_minutes"] is not None
    last_week = (datetime.fromisoformat(w["week_start"]) - timedelta(days=3)).date().isoformat()
    p = client.get(f"/api/attendance/week?date={last_week}", headers=e).json()
    assert p["can_go_next"] is True and p["week_end"] < w["week_start"]
    future = (datetime.fromisoformat(w["today"]) + timedelta(days=1)).date().isoformat()
    assert client.get(f"/api/attendance/week?date={future}", headers=e).status_code == 422
    assert client.get("/api/attendance/week?date=nonsense", headers=e).status_code == 422


def test_the_week_follows_the_visibility_rules(client):
    emp, other = H("e1"), H("e2")
    client.post("/api/attendance/check-in", headers=other)
    mine = client.get("/api/attendance/week", headers=emp).json()
    assert client.get(f"/api/attendance/week?member_id={client.get('/api/me', headers=other).json()['member_id']}", headers=emp).status_code == 403
    assert client.get(f"/api/attendance/week?member_id={mine['member']['id']}", headers=H("hr1", "hr_admin")).status_code == 200
