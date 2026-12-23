"""leave rules: monthly earning, once-per-occasion leave, calendar-day leave, and the event date of a request

Revision ID: 0009
Revises: 0008
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing types keep working as before: all days at once, working days only, no occasion limits.
    op.add_column("leave_types", sa.Column("accrual", sa.String(10), nullable=False, server_default="yearly"))
    op.add_column("leave_types", sa.Column("calendar_days", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("leave_types", sa.Column("max_events", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("leave_types", sa.Column("event_months", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("leave_requests", sa.Column("event_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("leave_requests", "event_date")
    for c in ("event_months", "max_events", "calendar_days", "accrual"):
        op.drop_column("leave_types", c)
