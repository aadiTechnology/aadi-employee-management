"""Employee Management's use of the organization kit (aadi-org-kit): its capabilities, default roles and tables.

Capabilities are what code checks; roles are data per company, seeded from ROLES below and editable by the company's administrator in the product.
Scopes: "all" every employee, "team" the person and the people who report to them, "own" only themselves.

Later sprints add attendance, holiday, leave and payroll capabilities here (each needs a migration that gives the new capability to the default roles of
companies that already exist, because roles are stored per company)."""
from __future__ import annotations

from aadi_org.catalog import Capability, ProductCatalog, RoleDef
from aadi_org.models import build_models

from app.models import Base

M = build_models(Base)

CAPABILITIES = [
    Capability("employees.view", "See employee records", ("all", "team", "own"), "employees"),
    Capability("employees.manage", "Add employees and change their records", (), "employees"),
    Capability("designations.manage", "Create and change designations", (), "employees"),
]
ROLES = [
    RoleDef("admin", "Administrator", description="Everything, including people, departments and roles"),
    RoleDef("hr_admin", "HR administrator", ("employees.view:all", "employees.manage", "designations.manage", "org.users.view", "org.users.manage", "org.departments.manage"),
            "Keeps the employee records, departments and designations"),
    RoleDef("payroll", "Payroll", ("employees.view:all", "org.users.view"), "Reads employee records for payroll"),
    RoleDef("manager", "Manager", ("employees.view:team", "org.users.view"), "Sees the people who report to them"),
    RoleDef("employee", "Employee", ("employees.view:own",), "Sees their own record"),
]
CATALOG = ProductCatalog("employees", CAPABILITIES, ROLES, admin_role="admin", default_role="employee", features={"employees": "Employees"})
