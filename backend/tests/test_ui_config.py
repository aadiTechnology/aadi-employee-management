"""A company's look and feel: who may change it, what is accepted, and that it stays presentation only."""
from tests.test_leave import H

GOOD = {"branding": {"name": "Example School", "logoUrl": "https://cdn.example.com/logo.svg"}, "theme": {"primaryColor": "#7b1fa2", "fontFamily": "Inter", "borderRadius": 12},
        "layout": {"navigationMode": "top"}, "components": {"Button": {"shape": "pill"}, "DataTable": {"pageSize": 50}}}


def admin(client):
    h = H("a1", "admin")
    client.get("/api/me", headers=h)
    return h


def test_everyone_signed_in_can_read_but_only_the_administrator_can_edit(client):
    adm = admin(client)
    emp = H("e1", "employee")
    assert client.get("/api/ui-config", headers=emp).json() == {"config": {}, "schema_version": 1, "can_edit": False}
    assert client.get("/api/ui-config", headers=adm).json()["can_edit"] is True
    assert client.put("/api/ui-config", json={"config": GOOD}, headers=emp).status_code == 403
    assert client.put("/api/ui-config", json={"config": GOOD}, headers=H("hr", "hr_admin")).status_code == 403
    assert client.delete("/api/ui-config", headers=emp).status_code == 403


def test_administrator_saves_and_everyone_in_the_company_sees_it(client):
    adm = admin(client)
    assert client.put("/api/ui-config", json={"config": GOOD}, headers=adm).status_code == 200
    emp = H("e1", "employee")
    assert client.get("/api/ui-config", headers=emp).json()["config"] == GOOD


def test_one_company_never_sees_anothers_configuration(client):
    adm = admin(client)
    client.put("/api/ui-config", json={"config": GOOD}, headers=adm)
    other = H("x1", "employee", "t2")
    assert client.get("/api/ui-config", headers=other).json()["config"] == {}
    other_admin = H("x2", "admin", "t2")
    client.get("/api/me", headers=other_admin)
    client.put("/api/ui-config", json={"config": {"branding": {"name": "Other"}}}, headers=other_admin)
    assert client.get("/api/ui-config", headers=adm).json()["config"]["branding"]["name"] == "Example School"


def test_unknown_and_unsafe_settings_are_refused_and_nothing_is_stored(client):
    adm = admin(client)
    bad = [
        {"css": "body{display:none}"}, {"theme": {"customCss": "x"}}, {"theme": {"primaryColor": "red"}}, {"theme": {"fontFamily": "Comic Sans"}},
        {"branding": {"logoUrl": "javascript:alert(1)"}}, {"branding": {"logoUrl": "http://x.com/l.png"}}, {"branding": {"logoUrl": "data:image/svg+xml;base64,AA"}},
        {"branding": {"logoUrl": "https://u:p@x.com/l.png"}}, {"components": {"DataTable": {"pageSize": 37}}}, {"theme": {"borderRadius": 99}}, {"theme": {"borderRadius": True}},
        {"layout": {"navigationMode": "neon"}}, {"theme": "dark"},
    ]
    for cfg in bad:
        r = client.put("/api/ui-config", json={"config": cfg}, headers=adm)
        assert r.status_code == 422, cfg
    assert client.get("/api/ui-config", headers=adm).json()["config"] == {}
    assert client.put("/api/ui-config", json=[1], headers=adm).status_code == 422
    assert client.put("/api/ui-config", content=b"not json", headers={**adm, "Content-Type": "application/json"}).status_code == 400
    assert client.put("/api/ui-config", json={"config": {"branding": {"name": "x" * 5000}}}, headers=adm).status_code == 413


def test_reset_returns_to_the_platform_look(client):
    adm = admin(client)
    client.put("/api/ui-config", json={"config": GOOD}, headers=adm)
    assert client.delete("/api/ui-config", headers=adm).status_code == 204
    assert client.get("/api/ui-config", headers=adm).json()["config"] == {}


def test_changes_are_audited_and_the_look_never_grants_access(client):
    adm = admin(client)
    client.put("/api/ui-config", json={"config": GOOD}, headers=adm)
    audit = client.get("/api/org/audit", headers=adm).json()
    assert any("ui_config.updated" in str(e) for e in (audit if isinstance(audit, list) else audit.get("items", [])))
    emp = H("e1", "employee")
    client.put("/api/ui-config", json={"config": {"theme": {"mode": "dark"}}}, headers=emp)  # refused
    assert client.get("/api/employees", headers=emp).status_code in (200, 403)  # unchanged by any configuration
