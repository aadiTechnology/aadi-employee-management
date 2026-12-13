# Aadi Employee Management

A separate Aadi product for the employee master record, built on `aadi-org-kit` (people, departments, roles and the audit log) and signed in through Aadi Identity.
Planned HR scope: employee records (Sprint 1), holidays and attendance (2, built), leave and approval (3), salary calculation and payslips (4), a mobile app (5).

| Part | Where |
|---|---|
| API (FastAPI, PostgreSQL) | `backend/` |
| Web app (React, Vite) | `frontend/` |
| Organisation kit (pinned, checksummed copy; never edit) | `backend/aadi_org/`, `frontend/src/aadi-org/` |

## Roles (per company, editable by the administrator in the product)

Administrator (everything), HR administrator, Payroll, Manager (sees their team), Employee (sees their own record).

## Run it locally (Windows)

Run `setup.bat` once (needs Python, Node and Docker Desktop), then `run.bat`. Open http://localhost:5175. In development you act as an administrator of the
Aadi-Test company (15 fictional people). `python -m app.seed_aadi_test --reset` erases and reloads it.

Tests: `docker run -d --name employees-test-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=employees_test -p 15442:5432 postgres:16-alpine`, then `python -m pytest -q` in `backend/`.

## Deploy

Coolify, from `docker-compose.coolify.yml`, at https://employees.aaditechnology.com. Register the product `employees` and the client `employees-web` in Aadi Identity,
create the database and its two roles on the platform PostgreSQL, set the variables in `.env.example`. See `docs/DEPLOY.md`.

## Updating the kit

In the `aadi-org-kit` repository: `python tools/vendor.py install --backend <here>/backend --ui <here>/frontend/src`, then move `backend/app/aadi_org` to `backend/aadi_org`.

## Holidays and attendance (Sprint 2)

- **Holidays**: a list per company and year (Holidays screen). A holiday is not a working day.
- **Work week**: Saturday and Sunday are off by default; HR can change the weekly off days and the time zone (default Asia/Kolkata), which decides what "today" is.
- **Attendance**: each person has Check in and Check out buttons. Checking out less than 4 hours after checking in records a half day. HR can mark or correct any day, with times and a note, and clear it. A day with no record is "not marked", counted separately from "absent".
- **Monthly summary**: working days, present, half days, absent, not marked and payable days (present plus half a day for each half day) for everyone the person may see: all, their team, or only themselves, by role.
- Capabilities: `holidays.view`, `holidays.manage`, `attendance.view` (all/team/own), `attendance.checkin`, `attendance.manage`. Migration `0003` gives them to the built-in roles of companies that already exist; roles an administrator created are not changed.
- `python -m app.seed_aadi_test` also adds sample 2026 holidays and last month's attendance for the Aadi-Test people (never on production).

