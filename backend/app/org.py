"""Employee Management's use of the organization kit (aadi-org-kit): its capabilities, default roles and tables.

Capabilities are what code checks; roles are data per company, seeded from ROLES below and editable by the company's administrator in the product.
Scopes: "all" every employee, "team" the person and the people who report to them, "own" only themselves.

Sprints 2 to 4 added holidays, attendance, leave and payroll. Only the Payroll role and administrators see salaries: the HR administrator role has no
payroll capability by default (a company can give it one). Every new capability needs a migration that gives it to the default roles of companies that
already exist, because roles are stored per company."""
from __future__ import annotations

from aadi_org.catalog import Capability, ProductCatalog, RoleDef
from aadi_org.models import build_models

from app.models import Base

M = build_models(Base)

CAPABILITIES = [
    Capability("employees.view", "See employee records", ("all", "team", "own"), "employees"),
    Capability("employees.manage", "Add employees and change their records", (), "employees"),
    Capability("designations.manage", "Create and change designations", (), "employees"),
    Capability("holidays.view", "See the holiday list", (), "holidays"),
    Capability("holidays.manage", "Add, change and remove holidays", (), "holidays"),
    Capability("dashboard.view", "See the Dashboard menu (hours against target)", (), "dashboard"),
    Capability("attendance.view", "See attendance", ("all", "team", "own"), "attendance"),
    Capability("attendance.checkin", "Check in and out for themselves", (), "attendance"),
    Capability("attendance.manage", "Mark or correct anyone's attendance and set the work week", (), "attendance"),
    Capability("attendance.approve", "Approve or reject attendance corrections that employees ask for", ("all", "team"), "attendance"),
    Capability("leave.view", "See leave requests and balances", ("all", "team", "own"), "leave"),
    Capability("leave.request", "Ask for leave and cancel their own requests", (), "leave"),
    Capability("leave.approve", "Approve or reject leave requests", ("all", "team"), "leave"),
    Capability("leave.manage", "Set up leave types and yearly days, and cancel anyone's leave", (), "leave"),
    Capability("payroll.view", "See salaries and payslips", ("all", "own"), "payroll"),
    Capability("payroll.manage", "Set salaries, calculate and finalise payroll", (), "payroll"),
    Capability("settings.manage", "Change the company's look and feel (name, logo, colours, layout)", (), "settings"),
]
ROLES = [
    RoleDef("admin", "Administrator", description="Everything, including people, departments and roles"),
    RoleDef("hr_admin", "HR administrator", ("employees.view:all", "employees.manage", "designations.manage", "org.users.view", "org.users.manage", "org.departments.manage",
            "holidays.view", "holidays.manage", "dashboard.view", "attendance.view:all", "attendance.checkin", "attendance.manage", "attendance.approve:all",
            "leave.view:all", "leave.request", "leave.approve:all", "leave.manage"),
            "Keeps the employee records, departments and designations"),
    RoleDef("payroll", "Payroll", ("employees.view:all", "org.users.view", "holidays.view", "dashboard.view", "attendance.view:all", "leave.view:all", "payroll.view:all", "payroll.manage"), "Sets salaries and runs payroll"),
    RoleDef("manager", "Manager", ("employees.view:team", "org.users.view", "holidays.view", "dashboard.view", "attendance.view:team", "attendance.checkin", "attendance.approve:team", "leave.view:team", "leave.request", "leave.approve:team", "payroll.view:own"), "Sees the people who report to them"),
    RoleDef("employee", "Employee", ("employees.view:own", "holidays.view", "dashboard.view", "attendance.view:own", "attendance.checkin", "leave.view:own", "leave.request", "payroll.view:own"), "Sees their own record, checks in, asks for leave and reads their payslips"),
]
CATALOG = ProductCatalog("employees", CAPABILITIES, ROLES, admin_role="admin", default_role="employee", features={"employees": "Employees", "dashboard": "Dashboard", "holidays": "Holidays", "attendance": "Attendance", "leave": "Leave", "payroll": "Payroll", "settings": "Settings"})
