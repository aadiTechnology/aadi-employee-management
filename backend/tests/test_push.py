"""Push notices: registering phones, and a push going out when a notice is created."""
from datetime import date, timedelta

import pytest

from tests.conftest import company_db
from app import push


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


TOKEN_A = "ExponentPushToken[aaaaaaaaaaaaaaaaaaaaaa]"
TOKEN_B = "ExponentPushToken[bbbbbbbbbbbbbbbbbbbbbb]"


@pytest.fixture()
def sent(monkeypatch):
    """Capture what would go to Expo, and send synchronously."""
    class Log(list):
        tickets = {"reply": None}

    log = Log()
    tickets = log.tickets

    def fake(messages):
        log.extend(messages)
        return tickets["reply"] or [{"status": "ok"} for _ in messages]

    monkeypatch.setattr(push, "send_override", fake)
    monkeypatch.setattr(push, "run_in_thread", False)
    return log


def monday():
    d = date.today() + timedelta(days=14)
    while d.weekday() != 0 or (d.month == 12 and d.day >= 8):
        d += timedelta(days=1)
    return d


def team(client):
    hr, mgr, emp = H("hr1", "hr_admin"), H("m1", "manager"), H("e1", "employee")
    ids = {k: client.get("/api/me", headers=h).json()["member_id"] for k, h in (("hr", hr), ("mgr", mgr), ("emp", emp))}
    client.patch(f"/api/employees/{ids['emp']}", json={"manager_id": ids["mgr"]}, headers=hr)
    return hr, mgr, emp


def ask_leave(client, emp):
    pid = next(t["id"] for t in client.get("/api/leave/types", headers=emp).json()["types"] if t["paid"])
    d = monday()
    return client.post("/api/leave/requests", json={"leave_type_id": pid, "start_date": str(d), "end_date": str(d)}, headers=emp)


def test_register_and_unregister_a_phone(client):
    e = H("e1", "employee")
    assert client.post("/api/devices", json={"token": TOKEN_A, "platform": "android"}, headers=e).status_code == 204
    assert client.post("/api/devices", json={"token": TOKEN_A, "platform": "android"}, headers=e).status_code == 204  # again: no duplicate
    assert client.post("/api/devices", json={"token": "not-a-token"}, headers=e).status_code == 422
    assert client.post("/api/devices", json={"token": "ExponentPushToken[short]"}, headers=e).status_code == 422
    assert client.delete(f"/api/devices?token={TOKEN_A}", headers=H("other", "employee")).status_code == 204  # someone else's delete does nothing
    from sqlalchemy import func, select

    from app import db as database
    from app.models import PushDevice
    with company_db("t1") as db:
        assert db.scalar(select(func.count()).select_from(PushDevice)) == 1
    assert client.delete(f"/api/devices?token={TOKEN_A}", headers=e).status_code == 204
    with company_db("t1") as db:
        assert db.scalar(select(func.count()).select_from(PushDevice)) == 0


def test_a_leave_request_pushes_to_the_managers_phone(client, sent):
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A, "platform": "ios"}, headers=mgr)
    client.post("/api/devices", json={"token": TOKEN_B, "platform": "android"}, headers=emp)
    assert ask_leave(client, emp).status_code == 201
    assert [m["to"] for m in sent] == [TOKEN_A]  # the manager's phone, not the requester's
    assert "asked for 1 day" in sent[0]["body"] and sent[0]["data"]["kind"] == "leave.requested" and sent[0]["title"] == "Employee Management"


def test_a_decision_pushes_to_the_requesters_phones(client, sent):
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=emp)
    client.post("/api/devices", json={"token": TOKEN_B}, headers=emp)  # two phones
    rid = ask_leave(client, emp).json()["id"]
    assert sent == []  # asking notifies the manager, who has no phone registered
    client.post(f"/api/leave/requests/{rid}/approve", json={}, headers=mgr)
    assert sorted(m["to"] for m in sent) == [TOKEN_A, TOKEN_B] and "was approved" in sent[0]["body"]


def test_nothing_is_pushed_when_the_request_fails_or_there_is_no_phone(client, sent):
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=mgr)
    bad = client.post("/api/leave/requests", json={"leave_type_id": "nope", "start_date": str(monday()), "end_date": str(monday())}, headers=emp)
    assert bad.status_code == 422 and sent == []
    assert ask_leave(client, H("e2", "employee")).status_code == 201  # e2 has no manager: HR is told, HR has no phone
    assert sent == []


def test_a_push_failure_never_breaks_the_request(client, monkeypatch):
    def boom(messages):
        raise RuntimeError("expo is down")
    monkeypatch.setattr(push, "send_override", boom)
    monkeypatch.setattr(push, "run_in_thread", False)
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=mgr)
    assert ask_leave(client, emp).status_code == 201


def test_a_token_expo_no_longer_knows_is_forgotten(client, sent):
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=mgr)
    sent.tickets["reply"] = [{"status": "error", "message": "gone", "details": {"error": "DeviceNotRegistered"}}]
    ask_leave(client, emp)
    from sqlalchemy import func, select

    from app import db as database
    from app.models import PushDevice
    with company_db("t1") as db:
        assert db.scalar(select(func.count()).select_from(PushDevice)) == 0


def test_a_phone_that_changes_hands_follows_its_new_owner(client, sent):
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=emp)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=mgr)  # the same phone signs in as the manager
    ask_leave(client, emp)
    assert [m["to"] for m in sent] == [TOKEN_A]  # it now buzzes for the manager's notices
    other = H("x1", "employee", "t2")
    client.post("/api/devices", json={"token": TOKEN_A}, headers=other)  # and could move to another company; it never serves two people at once
    sent.clear()
    ask_leave(client, emp)
    assert sent == []


def test_push_can_be_switched_off(client, sent, monkeypatch):
    monkeypatch.setenv("PUSH_ENABLED", "0")
    hr, mgr, emp = team(client)
    client.post("/api/devices", json={"token": TOKEN_A}, headers=mgr)
    ask_leave(client, emp)
    assert sent == []
