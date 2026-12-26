"""playhub-team: the invitations, and the reports passed up

Revision ID: playhub_team_0001
Revises:
Created: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "playhub_team_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playhub_team_invite",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("held", sa.String(length=1000), nullable=False),
        sa.Column("by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_playhub_team_invite")),
        sa.UniqueConstraint("user_id", name=op.f("uq_playhub_team_invite_user_id")),
        sqlite_autoincrement=True,  # a number is never given again
    )
    op.create_table(
        "playhub_team_raised",
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("item", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("by", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("why", sa.String(length=500), nullable=False),
        sa.PrimaryKeyConstraint("kind", "item", name=op.f("pk_playhub_team_raised")),
    )


def downgrade() -> None:
    op.drop_table("playhub_team_raised")
    op.drop_table("playhub_team_invite")
