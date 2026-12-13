"""salary structures, payroll runs and lines, the company name for payslips, and the payroll capabilities for existing companies' default roles

Revision ID: 0005
Revises: 0004
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Same rule as migrations 0003 and 0004: only built-in (system) roles are updated. The HR administrator role gets nothing: salaries are for Payroll.
NEW_CAPS = {
    "admin": ["payroll.view:all", "payroll.manage"],
    "payroll": ["payroll.view:all", "payroll.manage"],
    "manager": ["payroll.view:own"],
    "employee": ["payroll.view:own"],
}


def with_new_caps(role_key: str, caps: list) -> list:
    have = {c.split(":")[0] for c in caps}
    return list(caps) + [c for c in NEW_CAPS.get(role_key, []) if c.split(":")[0] not in have]


def _tenanted() -> list:
    return [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.add_column("attendance_settings", sa.Column("company_name", sa.String(120), nullable=False, server_default=""))
    op.create_table("salary_structures", *_tenanted(), sa.Column("member_id", sa.String(36), nullable=False), sa.Column("effective_from", sa.Date, nullable=False),
                    sa.Column("monthly_base", sa.Numeric(12, 2), nullable=False), sa.Column("note", sa.String(300), nullable=False, server_default=""),
                    sa.Column("set_by", sa.String(200), nullable=False, server_default=""),
                    sa.UniqueConstraint("tenant_id", "member_id", "effective_from", name="uq_salary_effective"))
    op.create_index("ix_salary_structures_tenant_id", "salary_structures", ["tenant_id"])
    op.create_table("payroll_runs", *_tenanted(), sa.Column("month", sa.String(7), nullable=False), sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
                    sa.Column("month_working_days", sa.Integer, nullable=False, server_default="0"), sa.Column("company_name", sa.String(120), nullable=False, server_default=""),
                    sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=True), sa.Column("finalised_at", sa.DateTime(timezone=True), nullable=True),
                    sa.Column("finalised_by", sa.String(200), nullable=False, server_default=""), sa.UniqueConstraint("tenant_id", "month", name="uq_payroll_month"))
    op.create_index("ix_payroll_runs_tenant_id", "payroll_runs", ["tenant_id"])
    op.create_table("payroll_lines", *_tenanted(), sa.Column("run_id", sa.String(36), sa.ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("member_id", sa.String(36), nullable=False), sa.Column("name", sa.String(200), nullable=False, server_default=""),
                    sa.Column("employee_code", sa.String(30), nullable=False, server_default=""), sa.Column("designation", sa.String(120), nullable=False, server_default=""),
                    sa.Column("monthly_base", sa.Numeric(12, 2), nullable=False), sa.Column("employed_working_days", sa.Float, nullable=False),
                    *[sa.Column(c, sa.Float, nullable=False, server_default="0") for c in ("present", "half_day", "absent", "unmarked", "leave_paid", "leave_unpaid", "unpaid_days")],
                    sa.Column("earned", sa.Numeric(12, 2), nullable=False), sa.Column("loss_of_pay", sa.Numeric(12, 2), nullable=False), sa.Column("net_pay", sa.Numeric(12, 2), nullable=False),
                    sa.UniqueConstraint("run_id", "member_id", name="uq_payroll_line"))
    op.create_index("ix_payroll_lines_tenant_id", "payroll_lines", ["tenant_id"])

    bind = op.get_bind()
    for rid, key, caps in bind.execute(sa.text("SELECT id, key, caps FROM org_roles WHERE is_system")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = with_new_caps(key, caps)
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    op.drop_table("payroll_lines")
    op.drop_table("payroll_runs")
    op.drop_table("salary_structures")
    op.drop_column("attendance_settings", "company_name")
