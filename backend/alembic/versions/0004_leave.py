"""leave types, leave requests, in-app notifications, and the leave capabilities for existing companies' default roles

Revision ID: 0004
Revises: 0003
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Same rule as migration 0003: only the built-in (system) roles are updated; roles an administrator created are left alone.
NEW_CAPS = {
    "admin": ["leave.view:all", "leave.request", "leave.approve:all", "leave.manage"],
    "hr_admin": ["leave.view:all", "leave.request", "leave.approve:all", "leave.manage"],
    "payroll": ["leave.view:all"],
    "manager": ["leave.view:team", "leave.request", "leave.approve:team"],
    "employee": ["leave.view:own", "leave.request"],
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
    op.create_table("leave_types", *_tenanted(), sa.Column("name", sa.String(80), nullable=False), sa.Column("paid", sa.Boolean, nullable=False, server_default=sa.true()),
                    sa.Column("yearly_days", sa.Float, nullable=False, server_default="0"), sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
                    sa.UniqueConstraint("tenant_id", "name", name="uq_leave_type_name"))
    op.create_index("ix_leave_types_tenant_id", "leave_types", ["tenant_id"])
    op.create_table("leave_requests", *_tenanted(), sa.Column("member_id", sa.String(36), nullable=False),
                    sa.Column("leave_type_id", sa.String(36), sa.ForeignKey("leave_types.id"), nullable=False), sa.Column("start_date", sa.Date, nullable=False),
                    sa.Column("end_date", sa.Date, nullable=False), sa.Column("half_day", sa.Boolean, nullable=False, server_default=sa.false()),
                    sa.Column("days", sa.Float, nullable=False), sa.Column("year_split", sa.JSON, nullable=False), sa.Column("reason", sa.String(500), nullable=False, server_default=""),
                    sa.Column("status", sa.String(12), nullable=False, server_default="pending"), sa.Column("decided_by", sa.String(200), nullable=False, server_default=""),
                    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True), sa.Column("decision_note", sa.String(500), nullable=False, server_default=""))
    op.create_index("ix_leave_requests_tenant_id", "leave_requests", ["tenant_id"])
    op.create_index("ix_leave_member_dates", "leave_requests", ["tenant_id", "member_id", "start_date"])
    op.create_table("notifications", *_tenanted(), sa.Column("member_id", sa.String(36), nullable=False), sa.Column("kind", sa.String(40), nullable=False),
                    sa.Column("message", sa.String(300), nullable=False), sa.Column("ref_id", sa.String(36), nullable=False, server_default=""),
                    sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])
    op.create_index("ix_notification_member", "notifications", ["tenant_id", "member_id", "read_at"])

    bind = op.get_bind()
    for rid, key, caps in bind.execute(sa.text("SELECT id, key, caps FROM org_roles WHERE is_system")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = with_new_caps(key, caps)
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("leave_requests")
    op.drop_table("leave_types")
