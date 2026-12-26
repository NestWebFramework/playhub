"""playhub-site: the games shown beside a member's name

Revision ID: playhub_0001
Revises:
Created: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "playhub_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playhub_mark",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("game", sa.String(length=60), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "game", name=op.f("pk_playhub_mark")),
    )


def downgrade() -> None:
    op.drop_table("playhub_mark")
