"""push devices for mobile notices

Revision ID: 0006
Revises: 0005
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table("push_devices", sa.Column("id", sa.String(36), primary_key=True), sa.Column("tenant_id", sa.String(64), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("member_id", sa.String(36), nullable=False),
                    sa.Column("token", sa.String(200), nullable=False), sa.Column("platform", sa.String(10), nullable=False, server_default=""),
                    sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("token", name="uq_push_token"))
    op.create_index("ix_push_devices_tenant_id", "push_devices", ["tenant_id"])
    op.create_index("ix_push_member", "push_devices", ["tenant_id", "member_id"])


def downgrade() -> None:
    op.drop_table("push_devices")
