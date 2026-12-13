"""holidays, attendance settings, attendance records, and the new capabilities for existing companies' default roles

Revision ID: 0003
Revises: 0002
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Roles are stored per company, so a company that already exists does not get a new capability by itself. Only the built-in (system) roles are
# updated; a role the administrator created is theirs and is left alone.
NEW_CAPS = {
    "admin": ["holidays.view", "holidays.manage", "attendance.view:all", "attendance.checkin", "attendance.manage"],
    "hr_admin": ["holidays.view", "holidays.manage", "attendance.view:all", "attendance.checkin", "attendance.manage"],
    "payroll": ["holidays.view", "attendance.view:all"],
    "manager": ["holidays.view", "attendance.view:team", "attendance.checkin"],
    "employee": ["holidays.view", "attendance.view:own", "attendance.checkin"],
}


def with_new_caps(role_key: str, caps: list) -> list:
    """The role's capabilities plus any new ones it lacks (matching on the capability name, so an edited scope is kept)."""
    have = {c.split(":")[0] for c in caps}
    return list(caps) + [c for c in NEW_CAPS.get(role_key, []) if c.split(":")[0] not in have]


def _tenanted() -> list:
    return [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table("holidays", *_tenanted(), sa.Column("holiday_date", sa.Date, nullable=False), sa.Column("name", sa.String(120), nullable=False),
                    sa.UniqueConstraint("tenant_id", "holiday_date", name="uq_holiday_date"))
    op.create_index("ix_holidays_tenant_id", "holidays", ["tenant_id"])
    op.create_table("attendance_settings", *_tenanted(), sa.Column("weekly_off", sa.String(20), nullable=False, server_default="5,6"),
                    sa.Column("timezone", sa.String(60), nullable=False, server_default="Asia/Kolkata"),
                    sa.UniqueConstraint("tenant_id", name="uq_attendance_settings_tenant"))
    op.create_index("ix_attendance_settings_tenant_id", "attendance_settings", ["tenant_id"])
    op.create_table("attendance_records", *_tenanted(), sa.Column("member_id", sa.String(36), nullable=False), sa.Column("work_date", sa.Date, nullable=False),
                    sa.Column("status", sa.String(12), nullable=False), sa.Column("check_in_at", sa.DateTime(timezone=True), nullable=True),
                    sa.Column("check_out_at", sa.DateTime(timezone=True), nullable=True), sa.Column("source", sa.String(12), nullable=False, server_default="manual"),
                    sa.Column("note", sa.String(300), nullable=False, server_default=""), sa.Column("marked_by", sa.String(200), nullable=False, server_default=""),
                    sa.UniqueConstraint("tenant_id", "member_id", "work_date", name="uq_attendance_day"))
    op.create_index("ix_attendance_records_tenant_id", "attendance_records", ["tenant_id"])
    op.create_index("ix_attendance_tenant_date", "attendance_records", ["tenant_id", "work_date"])

    bind = op.get_bind()
    roles = bind.execute(sa.text("SELECT id, key, caps FROM org_roles WHERE is_system")).fetchall()
    for rid, key, caps in roles:
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = with_new_caps(key, caps)
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    op.drop_table("attendance_records")
    op.drop_table("attendance_settings")
    op.drop_table("holidays")
