"""The Aadi-Test company in Employee Management: the same 15 people as the other products (with the roles below), the three departments of the Matrix
workbook, a designation for every job title and an employee record for each person. ALL NAMES ARE FICTIONAL. Keep PEOPLE identical to identity/app/test_tenant.py.

    python -m app.seed_aadi_test            add the company if it is missing (safe to repeat)
    python -m app.seed_aadi_test --reset    ERASES every row of every table, then adds it. Asks you to type YES

The company id is the Aadi Identity company id, so Identity's "Aadi-Test" people land in it. People are added by email and linked on their first sign-in."""
from __future__ import annotations

import sys
from datetime import date

from sqlalchemy import select

from aadi_org import tenancy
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
        tenancy.scope(db, TENANT_ID)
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


HOLIDAYS_2026 = [("2026-01-26", "Republic Day"), ("2026-03-04", "Holi"), ("2026-05-01", "Maharashtra Day"), ("2026-08-15", "Independence Day"),
                 ("2026-10-02", "Gandhi Jayanti"), ("2026-11-08", "Diwali (Lakshmi Pujan)"), ("2026-12-25", "Christmas")]  # illustrative, for demos


def seed_calendar(today=None) -> bool:
    """Holidays for 2026, and the previous full month's attendance for every person (mostly present, a few half days, absences and unmarked days).
    Only adds what is missing, so it is safe to run again. Returns True when something was added."""
    from datetime import date, timedelta

    from app.models import AttendanceRecord, Holiday
    from app.org import M
    from app.workcalendar import day_kind

    added = False
    today = today or date.today()
    with database.session() as db:
        tenancy.scope(db, TENANT_ID)
        if not db.scalar(select(M.Member).where(M.Member.tenant_id == TENANT_ID)):
            return False
        if not db.scalar(select(Holiday).where(Holiday.tenant_id == TENANT_ID)):
            for d, n in HOLIDAYS_2026:
                db.add(Holiday(tenant_id=TENANT_ID, holiday_date=date.fromisoformat(d), name=n))
            added = True
        last_of_prev = today.replace(day=1) - timedelta(days=1)
        first_of_prev = last_of_prev.replace(day=1)
        if not db.scalar(select(AttendanceRecord).where(AttendanceRecord.tenant_id == TENANT_ID, AttendanceRecord.work_date >= first_of_prev,
                                                       AttendanceRecord.work_date <= last_of_prev)):
            hol = {date.fromisoformat(d): n for d, n in HOLIDAYS_2026}
            members = db.scalars(select(M.Member).where(M.Member.tenant_id == TENANT_ID).order_by(M.Member.email)).all()
            for i, m in enumerate(members):
                d = first_of_prev
                while d <= last_of_prev:
                    if day_kind(d, {5, 6}, hol) == "working":
                        k = d.day + i
                        status = "absent" if k % 17 == 0 else "half_day" if k % 11 == 0 else None if k % 19 == 0 else "present"
                        if status:
                            db.add(AttendanceRecord(tenant_id=TENANT_ID, member_id=m.id, work_date=d, status=status, source="manual", marked_by="seed",
                                                    note="sample data"))
                    d += timedelta(days=1)
            added = True
        db.commit()
    return added


def seed_leave(today=None) -> bool:
    """A few sample leave requests (one approved, one pending, one rejected) so the screens have something to show. Adds nothing when the company already has leave."""
    from datetime import date, timedelta

    from app.models import LeaveRequest
    from app.org import M
    from app.routers.leave import ensure_types

    today = today or date.today()
    with database.session() as db:
        tenancy.scope(db, TENANT_ID)
        members = {m.email: m for m in db.scalars(select(M.Member).where(M.Member.tenant_id == TENANT_ID)).all()}
        if not members or db.scalar(select(LeaveRequest).where(LeaveRequest.tenant_id == TENANT_ID)):
            return False
        paid = next(t for t in ensure_types(db, TENANT_ID) if t.paid)
        monday = today + timedelta(days=(7 - today.weekday()) % 7 + 7)
        rows = [("aman", monday, monday + timedelta(days=1), "approved", "Family function", "kalyani"),
                ("anjali", monday + timedelta(days=7), monday + timedelta(days=9), "pending", "Short trip", ""),
                ("prital", monday + timedelta(days=14), monday + timedelta(days=14), "rejected", "Personal work", "kalyani")]
        for who, a, b, status, reason, by in rows:
            m = members.get(email_of(who))
            if m is None:
                continue
            days = sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() < 5)
            split: dict[str, float] = {}
            for i in range((b - a).days + 1):
                d = a + timedelta(days=i)
                if d.weekday() < 5:
                    split[str(d.year)] = split.get(str(d.year), 0) + 1
            db.add(LeaveRequest(tenant_id=TENANT_ID, member_id=m.id, leave_type_id=paid.id, start_date=a, end_date=b, days=days, year_split=split, reason=reason,
                                status=status, decided_by=email_of(by) if by else "", decision_note="Release week" if status == "rejected" else ""))
        db.commit()
    return True


def seed_salaries() -> bool:
    """A sample monthly base salary for each person (made up, for demos), effective from their joining date. Adds nothing when salaries exist."""
    from decimal import Decimal

    from app.models import EmployeeProfile, SalaryStructure
    from app.org import M

    with database.session() as db:
        tenancy.scope(db, TENANT_ID)
        members = db.scalars(select(M.Member).where(M.Member.tenant_id == TENANT_ID).order_by(M.Member.email)).all()
        if not members or db.scalar(select(SalaryStructure).where(SalaryStructure.tenant_id == TENANT_ID)):
            return False
        profiles = {p.member_id: p for p in db.scalars(select(EmployeeProfile).where(EmployeeProfile.tenant_id == TENANT_ID)).all()}
        for i, m in enumerate(members):
            joined = profiles[m.id].joining_date if m.id in profiles and profiles[m.id].joining_date else None
            db.add(SalaryStructure(tenant_id=TENANT_ID, member_id=m.id, effective_from=joined or __import__("datetime").date(2025, 1, 1),
                                   monthly_base=Decimal(30000 + 5000 * (i % 9)), note="sample data", set_by="seed"))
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
        with database.session() as db, tenancy.unscoped(db):  # erasing the whole (non-production) database
            print("Erased:", wipe(db))
            db.commit()
    print("Aadi-Test company added." if seed() else "Aadi-Test company already present; nothing changed.")
    print("Holidays and sample attendance added." if seed_calendar() else "Holidays and attendance already present; nothing changed.")
    print("Sample leave added." if seed_leave() else "Leave already present; nothing changed.")
    print("Sample salaries added." if seed_salaries() else "Salaries already present; nothing changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
