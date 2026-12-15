"""a company's look and feel (Aadi UI libraries) and the settings.manage capability

Revision ID: 0007
Revises: 0006
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Same rule as migrations 0003 to 0005: only built-in (system) roles are updated. Only the administrator may change the company's look and feel.
NEW_CAPS = {"admin": ["settings.manage"]}


def upgrade() -> None:
    op.create_table("tenant_ui_config", sa.Column("tenant_id", sa.String(64), primary_key=True), sa.Column("config", sa.JSON(), nullable=False),
                    sa.Column("updated_by", sa.String(200), nullable=False, server_default=""), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    bind = op.get_bind()
    for rid, key, caps in bind.execute(sa.text("SELECT id, key, caps FROM org_roles WHERE is_system")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = list(caps) + [c for c in NEW_CAPS.get(key, []) if c.split(":")[0] not in {x.split(":")[0] for x in caps}]
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    op.drop_table("tenant_ui_config")
