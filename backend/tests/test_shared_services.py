"""Employee Management's use of the shared Email and Document services: emails go out with notices, payslips are stored, and a failing service never blocks anything."""
import httpx
import pytest

from app import sharedsvc
from tests.test_leave import H, ask, next_weekday, paid_id, setup as leave_setup
from tests.test_payroll import MONTH, _ready, run


pytestmark = pytest.mark.usefixtures("five_day_week")


class FakeSvc:
    email_enabled = document_enabled = True

    def __init__(self):
        self.emails, self.docs, self.deleted = [], {}, []

    def send_email(self, tenant, to, subject, text, key=""):
        self.emails.append((tenant, to, subject, text, key))
        return True

    def store_document(self, tenant, name, data, content_type, reference):
        self.docs[(tenant, reference)] = data
        return reference

    def find_document(self, tenant, reference):
        return reference if (tenant, reference) in self.docs else None

    def get_document(self, tenant, doc_id):
        return self.docs.get((tenant, doc_id))

    def delete_documents(self, tenant, reference):
        self.deleted.append(reference)
        self.docs.pop((tenant, reference), None)


@pytest.fixture()
def svc():
    f = FakeSvc()
    sharedsvc.configure(f)
    yield f
    sharedsvc.configure(None)


def test_leave_decision_is_emailed_to_the_employee(client, svc):
    hr, mgr, emp, ids = leave_setup(client)
    start = next_weekday(14)
    req = ask(client, emp, paid_id(client, emp), start, start).json()
    assert client.post(f"/api/leave/requests/{req['id']}/approve", json={}, headers=mgr).status_code == 200
    mails = [m for m in svc.emails if m[2] == "Your leave was approved"]
    assert len(mails) == 1 and mails[0][1] == ["e1@example.test"] and mails[0][0] == "t1"
    assert mails[0][4].startswith("leave.approved:")  # idempotency key: a retried decision cannot send twice


def test_finalising_stores_each_payslip_and_serves_it_from_the_service(client, svc):
    hr, pay, a = _ready(client)
    run(client, pay)
    assert client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay).status_code == 200
    key = ("t1", f"payslip:{MONTH}:{a}")
    assert key in svc.docs and svc.docs[key].startswith(b"%PDF")
    svc.docs[key] = b"%PDF-FROM-STORE"
    got = client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=pay)
    assert got.content == b"%PDF-FROM-STORE"  # served from the Document service, not regenerated


def test_reopening_removes_stored_payslips(client, svc):
    hr, pay, a = _ready(client)
    run(client, pay)
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert client.post(f"/api/payroll/runs/{MONTH}/reopen", headers=pay).status_code == 200
    assert ("t1", f"payslip:{MONTH}:{a}") not in svc.docs


def test_nobody_else_can_fetch_a_stored_payslip(client, svc):
    hr, pay, a = _ready(client)
    run(client, pay)
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    other = H("e9", "employee")
    client.get("/api/me", headers=other)
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=other).status_code in (403, 404)


def test_payslip_still_generated_when_the_document_service_is_off(client):
    hr, pay, a = _ready(client)
    run(client, pay)
    client.post(f"/api/payroll/runs/{MONTH}/finalize", json={}, headers=pay)
    assert client.get(f"/api/payroll/runs/{MONTH}/payslips/{a}.pdf", headers=pay).content.startswith(b"%PDF")


class FakeIdentity:
    token_mode = True

    def token(self, scope, tenant_id="", audience="identity"):
        return (f"tok-{audience}-{scope}-{tenant_id}", "")


def test_client_sends_the_right_token_and_never_raises_when_the_service_fails():
    seen = []

    def handler(request: httpx.Request):
        seen.append((request.url.path, request.headers["authorization"], request.headers.get("idempotency-key")))
        return httpx.Response(500) if "documents" in request.url.path else httpx.Response(201, json={"id": "e1"})
    s = sharedsvc.SharedServices("http://mail", "http://docs", FakeIdentity(), httpx.Client(transport=httpx.MockTransport(handler)))
    assert s.send_email("t1", ["a@x.com"], "S", "T", "k1") is True
    assert seen[0] == ("/v1/emails", "Bearer tok-email-email:send-t1", "k1")
    assert s.find_document("t1", "ref") is None and s.store_document("t1", "a.pdf", b"x", "application/pdf", "ref") is None  # a 500 is absorbed


def test_client_is_off_without_urls_or_service_token():
    class NoToken(FakeIdentity):
        token_mode = False
    assert sharedsvc.SharedServices("", "", FakeIdentity()).email_enabled is False
    assert sharedsvc.SharedServices("http://m", "http://d", NoToken()).email_enabled is False
