"""The problems the games told of, and who says that a mended one came back."""

from __future__ import annotations

from datetime import UTC, date, datetime

from nest_db import model_base
from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

Base = model_base("playhub_issues")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Problem(Base):
    """One, as its game told of it last. ``gone``: the game tells of it no more; nothing of its words is kept."""

    __tablename__ = "playhub_issues_problem"
    __table_args__ = (UniqueConstraint("source", "number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(40))  # the world that told of it (its name in vouch_from)
    number: Mapped[int] = mapped_column(Integer)  # its number there
    game: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(Text, default="{}")  # JSON, by language
    text: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), default="")
    category_title: Mapped[str] = mapped_column(Text, default="{}")  # JSON, by language
    step: Mapped[str] = mapped_column(String(20), default="sent", index=True)
    found_in: Mapped[str] = mapped_column(String(40), default="")
    fixed_in: Mapped[str] = mapped_column(String(40), default="", index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    answers: Mapped[str] = mapped_column(Text, default="[]")  # JSON: the game team's, for everyone
    sent: Mapped[date] = mapped_column(Date)
    same_as: Mapped[int | None] = mapped_column(Integer, nullable=True)  # a number of the same source
    topic_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gone: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)  # by this site's moderators
    digest: Mapped[str] = mapped_column(String(64), default="")  # of what was told last


class Again(Base):
    """A member says that one mended in this version came back."""

    __tablename__ = "playhub_issues_again"

    problem_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    version: Mapped[str] = mapped_column(String(40), primary_key=True, default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
