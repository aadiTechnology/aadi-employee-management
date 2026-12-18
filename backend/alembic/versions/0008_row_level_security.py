"""row-level security on every company table: the database itself keeps one company's rows from another

Revision ID: 0008
Revises: 0007
"""
from typing import Sequence, Union

from alembic import op

from aadi_org import tenancy

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_TABLES = ['app_users', 'designations', 'employee_profiles', 'holidays', 'attendance_settings', 'attendance_records', 'leave_types', 'leave_requests', 'notifications', 'salary_structures', 'payroll_runs', 'payroll_lines', 'push_devices', 'tenant_ui_config', 'org_departments', 'org_roles', 'org_members', 'org_audit']


def upgrade() -> None:
    tenancy.enable_rls(op.get_bind(), TENANT_TABLES)


def downgrade() -> None:
    tenancy.disable_rls(op.get_bind(), TENANT_TABLES)
