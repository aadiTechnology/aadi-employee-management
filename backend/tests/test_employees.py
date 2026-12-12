"""The employee master record: who may see and change it, and what is kept."""
from tests.conftest import make_settings  # noqa: F401  (settings come from the client fixture)


def H(user, role=None, tenant="t1"):
    h = {"X-Dev-User": user, "X-Dev-Tenant": tenant, "X-Dev-Email": f"{user}@example.test", "X-Dev-Name": user}
    if role:
        h["X-Dev-Role"] = role
    return h


def add(client, who, **body):
    body.setdefault("email", "new@example.test")
    return client.post("/api/employees", json=body, headers=who)


def test_hr_admin_adds_an_employee_with_a_generated_id(client):
    hr = H("hr1", "hr_admin")
    des = client.post("/api/designations", json={"name": "Software Engineer"}, headers=hr).json()
    r = add(client, hr, email="Asha@Example.test", name="Asha", designation_id=des["id"], joining_date="2026-04-01", employment_type="full_time", work_location="Pune")
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["employee_code"] == "EMP-0001"  # the first free number in the company
    assert e["email"] == "asha@example.test" and e["designation"] == "Software Engineer" and e["title"] == "Software Engineer"
    assert e["joining_date"] == "2026-04-01" and e["status"] == "invited" and e["work_location"] == "Pune"


def test_employee_ids_are_unique_per_company(client):
    hr = H("hr1", "hr_admin")
    assert add(client, hr, email="a@example.test", employee_code="E-1").status_code == 201
    assert add(client, hr, email="b@example.test", employee_code="E-1").status_code == 409
    assert add(client, H("hr2", "hr_admin", "t2"), email="a@example.test", employee_code="E-1").status_code == 201  # another company may reuse it


def test_employment_type_is_checked(client):
    assert add(client, H("hr1", "hr_admin"), employment_type="slave").status_code == 422


def test_an_employee_sees_only_their_own_record(client):
    hr = H("hr1", "hr_admin")
    add(client, hr, email="other@example.test", name="Other")
    me = H("emp1", "employee")
    rows = client.get("/api/employees", headers=me).json()["employees"]
    assert [r["email"] for r in rows] == ["emp1@example.test"]
    other_id = next(r["id"] for r in client.get("/api/employees", headers=hr).json()["employees"] if r["email"] == "other@example.test")
    assert client.get(f"/api/employees/{other_id}", headers=me).status_code == 403
    assert add(client, me).status_code == 403


def test_a_manager_sees_themselves_and_their_reports_only(client):
    hr = H("hr1", "hr_admin")
    boss = client.get("/api/employees", headers=H("mgr1", "manager")).json()["employees"][0]
    add(client, hr, email="rep@example.test", name="Report", manager_id=boss["id"])
    add(client, hr, email="stranger@example.test", name="Stranger")
    rows = client.get("/api/employees", headers=H("mgr1", "manager")).json()["employees"]
    assert sorted(r["email"] for r in rows) == ["mgr1@example.test", "rep@example.test"]


def test_search_matches_name_email_and_employee_id(client):
    hr = H("hr1", "hr_admin")
    add(client, hr, email="zed@example.test", name="Zed Zephyr", employee_code="Z-77")
    for q, n in (("zephyr", 1), ("zed@", 1), ("z-77", 1), ("nobody", 0)):
        assert len(client.get("/api/employees", params={"q": q}, headers=hr).json()["employees"]) == n


def test_update_changes_the_profile_and_the_title(client):
    hr = H("hr1", "hr_admin")
    des = client.post("/api/designations", json={"name": "Analyst"}, headers=hr).json()
    e = add(client, hr, email="u@example.test").json()
    r = client.patch(f"/api/employees/{e['id']}", json={"designation_id": des["id"], "work_location": "Mumbai", "joining_date": "2026-01-15"}, headers=hr)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "Analyst" and r.json()["work_location"] == "Mumbai" and r.json()["joining_date"] == "2026-01-15"


def test_a_person_added_through_the_people_screen_gets_a_record(client):
    admin = H("adm", "admin")
    made = client.post("/api/org/users", json={"email": "viaorg@example.test", "name": "Via Org"}, headers=admin)
    assert made.status_code == 201
    rows = client.get("/api/employees", headers=admin).json()["employees"]
    row = next(r for r in rows if r["email"] == "viaorg@example.test")
    assert row["employee_code"].startswith("EMP-")


def test_designations_need_the_capability_and_stay_in_the_company(client):
    assert client.post("/api/designations", json={"name": "X"}, headers=H("emp1", "employee")).status_code == 403
    hr = H("hr1", "hr_admin")
    assert client.post("/api/designations", json={"name": "Lead"}, headers=hr).status_code == 201
    assert client.post("/api/designations", json={"name": "lead"}, headers=hr).status_code == 409
    other = H("hr2", "hr_admin", "t2")
    assert client.get("/api/designations", headers=other).json()["designations"] == []


def test_another_company_cannot_see_or_change_an_employee(client):
    e = add(client, H("hr1", "hr_admin")).json()
    other = H("hr2", "hr_admin", "t2")
    assert client.get(f"/api/employees/{e['id']}", headers=other).status_code == 404
    assert client.patch(f"/api/employees/{e['id']}", json={"work_location": "x"}, headers=other).status_code == 404


def test_the_role_screen_cannot_give_a_capability_the_product_does_not_have(client):
    admin = H("adm", "admin")
    roles = client.get("/api/org/roles", headers=admin).json()
    roles = roles["roles"] if isinstance(roles, dict) else roles
    emp = next(r for r in roles if r["key"] == "employee")
    assert client.put(f"/api/org/roles/{emp['id']}", json={"caps": ["payroll.run"]}, headers=admin).status_code in (400, 422)
