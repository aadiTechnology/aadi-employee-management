"""working hours per company, breaks, early-checkout note; the work week becomes Monday to Saturday

Revision ID: 0010
Revises: 0009
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from aadi_org import tenancy

revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("attendance_settings", sa.Column("work_start", sa.String(5), nullable=False, server_default="09:00"))
    op.add_column("attendance_settings", sa.Column("work_end", sa.String(5), nullable=False, server_default="19:00"))
    op.add_column("attendance_settings", sa.Column("lunch_minutes", sa.Integer, nullable=False, server_default="60"))
    op.alter_column("attendance_settings", "weekly_off", server_default="6")
    # Companies still on the old default (Saturday and Sunday off) move to Monday to Saturday; a company that chose its own days keeps them.
    op.execute("UPDATE attendance_settings SET weekly_off = '6' WHERE weekly_off = '5,6'")
    op.add_column("attendance_records", sa.Column("checkout_note", sa.String(300), nullable=False, server_default=""))
    op.create_table("attendance_breaks",
                    sa.Column("id", sa.String(36), primary_key=True), sa.Column("tenant_id", sa.String(64), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("member_id", sa.String(36), nullable=False), sa.Column("work_date", sa.Date, nullable=False),
                    sa.Column("start_at", sa.DateTime(timezone=True), nullable=False), sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
                    sa.Column("note", sa.String(200), nullable=False, server_default=""))
    op.create_index("ix_attendance_breaks_tenant_id", "attendance_breaks", ["tenant_id"])
    op.create_index("ix_breaks_tenant_member_date", "attendance_breaks", ["tenant_id", "member_id", "work_date"])
    tenancy.enable_rls(op.get_bind(), ["attendance_breaks"])


def downgrade() -> None:
    tenancy.disable_rls(op.get_bind(), ["attendance_breaks"])
    op.drop_table("attendance_breaks")
    op.drop_column("attendance_records", "checkout_note")
    op.alter_column("attendance_settings", "weekly_off", server_default="5,6")
    op.drop_column("attendance_settings", "lunch_minutes")
    op.drop_column("attendance_settings", "work_end")
    op.drop_column("attendance_settings", "work_start")
