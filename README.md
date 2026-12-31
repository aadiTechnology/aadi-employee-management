# Aadi Employee Management

A separate Aadi product for the employee master record, built on `aadi-org-kit` (people, departments, roles and the audit log) and signed in through Aadi Identity.
Planned HR scope: employee records (Sprint 1), holidays and attendance (2, built), leave and approval (3, built; email moved to a later sprint), salary calculation and payslips (4, built; the shared document service moved to a later sprint), a mobile app (5).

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
- **Work week**: Sunday is off by default (Monday to Saturday are working days); the company administrator can change the weekly off days and the time zone (default Asia/Kolkata), which decides what "today" is.
- **Attendance**: each person has Check in and Check out buttons. HR can mark or correct any day, with times and a note, and clear it. A day with no record is "not marked", counted separately from "absent". A half day is recorded only by HR (see Working hours below).
- **Monthly summary**: working days, present, half days, absent, not marked and payable days (present plus half a day for each half day) for everyone the person may see: all, their team, or only themselves, by role.
- Capabilities: `holidays.view`, `holidays.manage`, `attendance.view` (all/team/own), `attendance.checkin`, `attendance.manage`. Migration `0003` gives them to the built-in roles of companies that already exist; roles an administrator created are not changed.
- `python -m app.seed_aadi_test` also adds sample 2026 holidays and last month's attendance for the Aadi-Test people (never on production).

## Leave and approval (Sprint 3)

- **Leave types**: every company starts with *Paid leave* (18 days a year) and *Unpaid leave* (not limited). HR can change the yearly days, add types and deactivate them.
- **Requests**: a person asks for leave (a range of dates, or a half day) with a reason. Only working days count: weekly offs and holidays are skipped. Paid leave is limited by the yearly days (pending and approved days both use it; a request over New Year uses each year's days). No overlap with another pending or approved request.
- **Approval**: the person's manager decides; a person with no manager, or a manager who cannot approve, sends it to everyone who may approve for the whole company (HR). Nobody decides their own request. Rejecting needs a reason. A person can cancel pending leave or approved leave that has not started; HR can cancel any.
- **Notices**: in-app (the Notices button in the header). Every notice is created in `app/notify.py`, so email and push can be added there later.
- **Attendance**: approved leave shows in the monthly summary as paid or unpaid leave. Payable days = present + half days x 0.5 + approved paid leave. A day that already has an attendance record is counted once, from the record.
- Capabilities: `leave.view` (all/team/own), `leave.request`, `leave.approve` (all/team), `leave.manage`. Migration `0004` gives them to the built-in roles of existing companies.
- Not in this sprint: carry-forward, pro-rating for people who join mid-year, email notices.

## Salary and payslips (Sprint 4)

- **Pay is worked out from base salary, attendance and approved leave only.** No PF, ESI, professional tax or TDS. The rules are written at the top of `backend/app/payrollcalc.py`.
- **Monthly base salary** is set per person from a date; history is kept. The salary in force on the last day of a month applies to that whole month.
- **A month's pay**: payable days = the person's working days in the month (not weekly offs or holidays, inside their joining and exit dates) minus unpaid days. Unpaid days: a half day counts 0.5, an absence 1, an approved unpaid leave day 1, and a day with neither attendance nor leave ("not marked") 1. Approved paid leave is paid. A day with an attendance record is counted from the record, not as leave. Net pay = base x payable days / the company's working days in the month, rounded to two decimals (half up). So someone who joined mid-month is paid from their joining date.
- **Runs**: Payroll calculates a draft for a month (as often as needed), then finalises it after the month ends. Unmarked days need an explicit confirmation. Finalising freezes the figures, tells each person their payslip is ready, and shows the payslip to them. Reopening a final month is possible and is recorded. A salary effective in or before a final month cannot be changed until it is reopened.
- **Payslip PDF**: generated on demand from the saved figures (nothing is stored). Names the built-in PDF font cannot print (for example Devanagari) appear as `?` until a Unicode font is bundled.
- **Who sees salaries**: only the Payroll role and administrators (`payroll.view:all`, `payroll.manage`). Everyone else sees only their own final payslips (`payroll.view:own`). The HR administrator role has no payroll capability by default; a company can give it one in People and roles.
- The payslip shows the company name set on the Payroll screen.

## Mobile app, push and hardening (Sprint 5)

- **`mobile/`** is an Expo app (check in/out, leave with approvals, payslips as PDF, notices, push). See `mobile/README.md`. Accounts the owner must create (Expo, Firebase/Apple, stores) are listed in `docs/MOBILE.md`.
- **Mobile sign-in** uses Identity's browser flow with a one-time code and a secret held by the phone (`/auth/mobile/exchange`); the API accepts the resulting bearer token next to the cookie. Tokens last 7 days.
- **Push**: phones register at `POST /api/devices`; a notice creates a push after the transaction commits (`backend/app/push.py`). Failures never affect the request.
- **Hardening**: cross-site request guard (a state-changing request carrying a foreign `Origin` and no bearer token is refused), `no-store` on API responses, security headers and a Content-Security-Policy on the web pages, 1 MB request limit, length limits on text fields, rate limit on the mobile code exchange, and sign-in tests with a fake Identity.


## Company isolation

Every database session is limited to one company twice over: the application guard (`aadi_org/tenancy.py`) adds the company filter to every query and refuses a query with no company chosen, and PostgreSQL row-level security (revision 0008) enforces the same rule in the database.
- A request gets its company from the signed-in person (`app/db.py: get_db`). Other code calls `tenancy.scope(db, tenant_id)` before its first query, or `tenancy.unscoped(db)` for the few jobs that must cross companies.
- A new table with a `tenant_id` needs a revision that calls `tenancy.enable_rls`; `tests/test_tenant_guard.py` fails otherwise.
- The product must run as an ordinary database login (`employees_app`): a superuser skips row-level security. The tests run that way too.


## Working hours, breaks and the week view (release 2)

- **Working hours** (administrator only, Attendance screen): the day starts and ends (default 09:00 to 19:00) and the standard lunch and tea time (default 60 minutes, not recorded). Required time on site = end - start (10 h); the target for the dashboard = that minus lunch and tea (9 h). The rules are written at the top of `backend/app/hours.py`.
- **Check out**: hours worked = check-out - check-in - recorded breaks. Until that reaches the required time the Check out button needs a note ("reason for leaving early"); the server enforces the same rule. An early check-out is still a normal present day: there is no automatic half day any more. HR can still mark a half day by hand (payroll counts it as half).
- **Breaks**: Start break / End break (optional note) while checked in, or add a forgotten break (from, to, note) for today; a person can remove their own break the same day. One open break at a time; end it before checking out. Break time is taken off the hours worked.
- **My week**: Monday to Sunday with Previous week / Next week and a date picker; nothing after today can be chosen (`GET /api/attendance/week`).
- Migration `0010` adds the working hours, the breaks table (with row-level security) and the early-checkout note, and moves companies still on the old Saturday-and-Sunday default to Monday to Saturday.

## Dashboard: hours against target (release 3)

- **Dashboard** is the first menu entry and the landing page for everyone who can see attendance. It shows the signed-in person's hours worked against the target for the week (Monday to Sunday) and the month that contain the chosen date (today by default; no future date). `GET /api/dashboard/hours?date=&member_id=` (a manager or HR may ask for someone they can see in attendance).
- **Target** per day = day length less the standard lunch and tea time (9 h by default), on a working day the person was employed. Weekly offs, holidays, full leave days and days outside the joining and exit dates have none; half-day leave halves it. "Target so far" counts up to today; "Target for the week/month" counts the whole period.
- **Hours worked** per day = check-out - check-in - recorded breaks - the standard lunch and tea time (never below zero); today counts up to now. A day HR marked without times counts as the target (present), half of it (half day) or nothing (absent). A passed day with a check-in and no check-out counts nothing and is reported. Hours worked on a weekly off or holiday count as extra. A day with an attendance record is counted from the record, not as leave. The rules are written at the top of `backend/app/routers/dashboard.py`.

## Upload employees from Excel (release 4)

Employees screen, **Upload from Excel** (needs `employees.manage`: administrator and HR administrator).

- `GET /api/employees/import/template` downloads the workbook: red headings (`*`) are mandatory (Email, Name, Role, Joining date) and the cells under them are tinted; grey headings are optional. Role, Designation and Employment type are strict drop-downs filled from the company's own data; Department is a drop-down that accepts a new name. A `Lists` sheet holds the allowed values and an `Instructions` sheet explains each column.
- `POST /api/employees/import?dry_run=true` checks a file and saves nothing; without `dry_run` it imports. All-or-nothing: any problem and nobody is added, every problem is listed by row.
- Rules: up to 200 rows and 2 MB; only new people (an existing email is an error, existing records are never changed); departments matched by name ignoring capitals and created once if missing; roles must be in the company's role list and the Administrator role cannot be given by upload; designations must already exist; manager is an existing person or another row (no loops); typed Employee IDs must be unused, blank ones are generated; text starting with `= + - @` is refused. Joining date is required.
- Each new person is then enrolled with Aadi Identity (invitation email); a failure there is reported per person and never undoes the import.
- Tests: `backend/tests/test_employee_import.py`.

## Release 5: dashboard per role, logout, simpler attendance

- `dashboard.view` is a capability (feature "Dashboard" on the Roles and features screen). Removing it from a role hides the Dashboard menu and the API (`/api/dashboard/hours`) refuses that role; migration `0011` gives it to every role that can already see attendance. Without it, people land on Attendance after sign-in.
- Logout: at sign-in the app asks Identity how many products the person can open (`/api/me/products`). If only this one, Logout sends them straight to the Identity sign-in page; otherwise they come back here as before. If Identity cannot say, the old behaviour applies.
- Attendance: the "Add a break I forgot to record" form is gone from the screen (the API stays). People who only see themselves see the week only; the month picker, team summary and month table remain for people who look after others (managers, HR, administrators).

## Attendance corrections (Release 6)

An employee can ask to correct a finished day of their own attendance (the last 7 days; today only after check-out): check-in, check-out and breaks, with a reason.
The request keeps what the system captured next to what the employee asked for. HR (any employee) or the person's manager (their team) approves or rejects, seeing
both versions and the difference in hours; the permission is `attendance.approve` (all or team). Only an approved request changes the day (source "corrected"), so
hours, the dashboard and payroll keep using the system times until then. Nobody decides their own request. HR's direct marking is unchanged. API: `/api/attendance/corrections`.
