# Aadi Employee Management

A separate Aadi product for the employee master record, built on `aadi-org-kit` (people, departments, roles and the audit log) and signed in through Aadi Identity.
Planned HR scope: employee records (Sprint 1), holidays and attendance (2), leave and approval (3), salary calculation and payslips (4), a mobile app (5).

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
