"""playhub-site: those who are not shown as being here

Revision ID: playhub_0002
Revises: playhub_0001
Created: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "playhub_0002"
down_revision: str | Sequence[str] | None = "playhub_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playhub_unseen",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_playhub_unseen")),
    )


def downgrade() -> None:
    op.drop_table("playhub_unseen")
