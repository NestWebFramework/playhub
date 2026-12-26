"""playhub-issues: the problems the games told of, and who says one came back

Revision ID: playhub_issues_0001
Revises:
Created: 2026-12-26 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "playhub_issues_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playhub_issues_problem",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("game", sa.String(length=60), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("category_title", sa.Text(), nullable=False),
        sa.Column("step", sa.String(length=20), nullable=False),
        sa.Column("found_in", sa.String(length=40), nullable=False),
        sa.Column("fixed_in", sa.String(length=40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("answers", sa.Text(), nullable=False),
        sa.Column("sent", sa.Date(), nullable=False),
        sa.Column("same_as", sa.Integer(), nullable=True),
        sa.Column("topic_id", sa.Integer(), nullable=True),
        sa.Column("gone", sa.Boolean(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "number"),
    )
    for column in ("game", "step", "fixed_in", "gone"):
        op.create_index(op.f(f"ix_playhub_issues_problem_{column}"), "playhub_issues_problem", [column])
    op.create_table(
        "playhub_issues_again",
        sa.Column("problem_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("problem_id", "user_id", "version"),
    )
    op.create_index(op.f("ix_playhub_issues_again_user_id"), "playhub_issues_again", ["user_id"])


def downgrade() -> None:
    op.drop_table("playhub_issues_again")
    op.drop_table("playhub_issues_problem")
