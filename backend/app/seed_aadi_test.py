"""The Aadi-Test company in Employee Management: the same 15 people as the other products (with the roles below), the three departments of the Matrix
workbook, a designation for every job title and an employee record for each person. ALL NAMES ARE FICTIONAL. Keep PEOPLE identical to identity/app/test_tenant.py.

    python -m app.seed_aadi_test            add the company if it is missing (safe to repeat)
    python -m app.seed_aadi_test --reset    ERASES every row of every table, then adds it. Asks you to type YES

The company id is the Aadi Identity company id, so Identity's "Aadi-Test" people land in it. People are added by email and linked on their first sign-in."""
from __future__ import annotations

import sys
from datetime import date

from sqlalchemy import select

from app import db as database
from app.config import load_settings

TENANT_ID = "5ca1ab1e-aad1-4e57-8000-000000000001"  # the Aadi Identity company id of Aadi-Test
DOMAIN = "aadi-test.example.com"

# first name: (full name, job title, product role, department, manager first name, joining date)
PEOPLE = {
    "prajakta": ("Prajakta Kulkarni", "CEO", "admin", "Management", None, date(2022, 4, 1)),
    "akanksha": ("Akanksha Joshi", "Project Manager", "manager", "Software Development", "prajakta", date(2022, 6, 15)),
    "aarti": ("Aarti Deshmukh", "Product Owner", "hr_admin", "Software Development", "prajakta", date(2022, 8, 1)),
    "kalyani": ("Kalyani Patil", "Team Lead", "manager", "Software Development", "akanksha", date(2023, 1, 9)),
    "namrata": ("Namrata More", "Software Engineer", "employee", "Software Development", "kalyani", date(2023, 3, 20)),
    "aman": ("Aman Shah", "Software Engineer", "employee", "Software Development", "kalyani", date(2023, 5, 2)),
    "anjali": ("Anjali Rao", "Software Engineer", "employee", "Software Development", "kalyani", date(2023, 7, 17)),
    "prital": ("Prital Naik", "Software Engineer", "employee", "Software Development", "kalyani", date(2024, 1, 8)),
    "anushka": ("Anushka Iyer", "QA Engineer", "employee", "Software Development", "kalyani", date(2024, 2, 12)),
    "ankita": ("Ankita Sawant", "Software Engineer", "employee", "Software Development", "kalyani", date(2024, 6, 3)),
    "manasi": ("Manasi Gokhale", "Marketing Lead", "manager", "Marketing & Sales", "prajakta", date(2022, 9, 5)),
    "gayatri": ("Gayatri Pawar", "Marketing Executive", "employee", "Marketing & Sales", "manasi", date(2023, 10, 16)),
    "jyoti": ("Jyoti Menon", "Finance Manager", "payroll", "Marketing & Sales", "prajakta", date(2022, 11, 1)),
    "dhande": ("Dhande Kamat", "Delivery Manager", "manager", "Marketing & Sales", "prajakta", date(2023, 2, 6)),
    "pravin": ("Pravin Dixit", "Sales Lead", "employee", "Marketing & Sales", "prajakta", date(2024, 4, 22)),
}
DEPARTMENTS = ("Management", "Software Development", "Marketing & Sales")


def email_of(first: str) -> str:
    return f"{first}@{DOMAIN}"


def seed() -> bool:
    """Adds the company if it is missing. Returns True when something was added."""
    from aadi_org.service import OrgService
    from app.models import Designation, EmployeeProfile
    from app.org import CATALOG, M

    with database.session() as db:
        svc = OrgService(db, M, CATALOG)
        if db.scalar(select(M.Member).where(M.Member.tenant_id == TENANT_ID)):
            return False
        svc.ensure_roles(TENANT_ID)
        dept = {n: svc.create_department(TENANT_ID, "seed", n)["id"] for n in DEPARTMENTS}
        roles = {r.key: r.id for r in db.scalars(select(M.Role).where(M.Role.tenant_id == TENANT_ID))}
        titles = sorted({p[1] for p in PEOPLE.values()})
        des = {}
        for t in titles:
            d = Designation(tenant_id=TENANT_ID, name=t)
            db.add(d)
            db.flush()
            des[t] = d.id
        made: dict[str, str] = {}
        for n, (first, (name, title, role, dname, mgr, joined)) in enumerate(PEOPLE.items(), start=1):
            out = svc.create_member(TENANT_ID, "seed", email_of(first), name, roles[role], title, dept[dname], made.get(mgr) if mgr else None)
            made[first] = out["id"]
            db.add(EmployeeProfile(tenant_id=TENANT_ID, member_id=out["id"], employee_code=f"EMP-{n:04d}", joining_date=joined, employment_type="full_time",
                                   designation_id=des[title], work_location="Pune"))
        db.commit()
    return True


def wipe(db) -> dict:
    """Deletes every row of every table except the migration marker."""
    from sqlalchemy import delete

    from app.models import Base
    from app.org import M  # noqa: F401  (the kit's tables are part of the same metadata)

    counts = {}
    for table in reversed(Base.metadata.sorted_tables):
        if table.name != "alembic_version":
            counts[table.name] = db.execute(delete(table)).rowcount
    return {k: v for k, v in counts.items() if v}


def main(argv: list[str]) -> int:
    settings = load_settings()
    if not settings.database_url:
        print("Set DATABASE_URL first.")
        return 1
    if settings.is_production:
        print("Refusing to seed a production database.")
        return 1
    database.init_db(settings.database_url)
    if "--reset" in argv:
        if input("This ERASES every row of every table. Type YES to continue: ").strip() != "YES":
            print("Cancelled.")
            return 1
        with database.session() as db:
            print("Erased:", wipe(db))
            db.commit()
    print("Aadi-Test company added." if seed() else "Aadi-Test company already present; nothing changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
