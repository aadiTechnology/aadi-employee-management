"""attendance corrections: an employee asks to correct a day, an approver decides; attendance.approve capability

Roles that can already mark anyone's attendance (attendance.manage) get attendance.approve:all; roles that approve leave for their team
(leave.approve:team) get attendance.approve:team. Nothing changes for anyone else until an administrator edits a role.

Revision ID: 0012
Revises: 0011
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from aadi_org import tenancy

revision: str = "0012"
down_revision: Union[str, Sequence[str], None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAP = "attendance.approve"


def with_approve(caps: list) -> list:
    """Adds the approval capability to a role that marks attendance (all) or approves leave for the team (team); other roles and roles that have it stay as they are."""
    names = {c.split(":")[0] for c in caps}
    if CAP in names:
        return list(caps)
    if "attendance.manage" in names:
        return list(caps) + [CAP + ":all"]
    if "leave.approve:team" in caps:
        return list(caps) + [CAP + ":team"]
    return list(caps)


def upgrade() -> None:
    op.create_table("attendance_corrections",
                    sa.Column("id", sa.String(36), primary_key=True), sa.Column("tenant_id", sa.String(64), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("member_id", sa.String(36), nullable=False), sa.Column("work_date", sa.Date, nullable=False),
                    sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
                    sa.Column("orig_exists", sa.Boolean, nullable=False, server_default=sa.false()), sa.Column("orig_status", sa.String(12), nullable=False, server_default=""),
                    sa.Column("orig_check_in", sa.DateTime(timezone=True), nullable=True), sa.Column("orig_check_out", sa.DateTime(timezone=True), nullable=True),
                    sa.Column("orig_breaks", sa.JSON, nullable=False),
                    sa.Column("new_check_in", sa.DateTime(timezone=True), nullable=False), sa.Column("new_check_out", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("new_breaks", sa.JSON, nullable=False),
                    sa.Column("reason", sa.String(300), nullable=False, server_default=""),
                    sa.Column("decided_by", sa.String(200), nullable=False, server_default=""), sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
                    sa.Column("decision_note", sa.String(500), nullable=False, server_default=""))
    op.create_index("ix_attendance_corrections_tenant_id", "attendance_corrections", ["tenant_id"])
    op.create_index("ix_corrections_tenant_member_date", "attendance_corrections", ["tenant_id", "member_id", "work_date"])
    op.create_index("ix_corrections_tenant_status", "attendance_corrections", ["tenant_id", "status"])
    tenancy.enable_rls(op.get_bind(), ["attendance_corrections"])
    bind = op.get_bind()
    bind.execute(sa.text("SELECT set_config('app.bypass_rls', 'on', true)"))  # the roles table is protected per company; this change covers every company
    for rid, caps in bind.execute(sa.text("SELECT id, caps FROM org_roles")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = with_approve(caps)
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SELECT set_config('app.bypass_rls', 'on', true)"))
    for rid, caps in bind.execute(sa.text("SELECT id, caps FROM org_roles")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = [c for c in caps if c.split(":")[0] != CAP]
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})
    tenancy.disable_rls(bind, ["attendance_corrections"])
    op.drop_table("attendance_corrections")
