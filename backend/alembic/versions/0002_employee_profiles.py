"""designations and employee profiles

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "designations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "name", name="uq_designation_name"),
    )
    op.create_index("ix_designations_tenant_id", "designations", ["tenant_id"])
    op.create_table(
        "employee_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("employee_code", sa.String(30), nullable=False),
        sa.Column("joining_date", sa.Date, nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=False, server_default="full_time"),
        sa.Column("designation_id", sa.String(36), sa.ForeignKey("designations.id"), nullable=True),
        sa.Column("work_location", sa.String(120), nullable=False, server_default=""),
        sa.Column("exit_date", sa.Date, nullable=True),
        sa.UniqueConstraint("tenant_id", "member_id", name="uq_profile_member"),
        sa.UniqueConstraint("tenant_id", "employee_code", name="uq_profile_code"),
    )
    op.create_index("ix_employee_profiles_tenant_id", "employee_profiles", ["tenant_id"])


def downgrade() -> None:
    op.drop_table("employee_profiles")
    op.drop_table("designations")
