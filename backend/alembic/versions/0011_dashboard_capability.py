"""dashboard.view: an administrator can take the Dashboard menu away from a role

Every role that can see attendance keeps the Dashboard (so nothing changes until an administrator removes it), custom roles included.

Revision ID: 0011
Revises: 0010
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAP = "dashboard.view"


def with_dashboard(caps: list) -> list:
    """Adds the capability to a role that can see attendance; leaves every other role, and a role that already has it, as it is."""
    names = {c.split(":")[0] for c in caps}
    return list(caps) + [CAP] if "attendance.view" in names and CAP not in names else list(caps)


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SELECT set_config('app.bypass_rls', 'on', true)"))  # the roles table is protected per company; this change covers every company
    for rid, caps in bind.execute(sa.text("SELECT id, caps FROM org_roles")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = with_dashboard(caps)
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("SELECT set_config('app.bypass_rls', 'on', true)"))
    for rid, caps in bind.execute(sa.text("SELECT id, caps FROM org_roles")).fetchall():
        caps = caps if isinstance(caps, list) else json.loads(caps or "[]")
        new = [c for c in caps if c != CAP]
        if new != caps:
            bind.execute(sa.text("UPDATE org_roles SET caps = CAST(:c AS JSON) WHERE id = :i"), {"c": json.dumps(new), "i": rid})
