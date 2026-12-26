"""An invitation into the team, and a report passed to somebody above."""

from __future__ import annotations

from datetime import datetime

from nest_db import model_base
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

Base = model_base("playhub_team")


class Invite(Base):
    """One for each account at a time: a new one takes its place, and its number, so that a page left open on the old one
    accepts nothing."""

    __tablename__ = "playhub_team_invite"
    __table_args__ = {"sqlite_autoincrement": True}  # a number is never given again

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, unique=True)
    held: Mapped[str] = mapped_column(String(1000))  # "moderator@game:voievodate, editor@zone:common"; "": only a way in, anew
    by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Raised(Base):
    """A reported message a helper passed to somebody above them."""

    __tablename__ = "playhub_team_raised"

    kind: Mapped[str] = mapped_column(String(10), primary_key=True)  # room | forum
    item: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    level: Mapped[int] = mapped_column(Integer)  # the lowest step that decides now (roles.rank)
    by: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime)
    why: Mapped[str] = mapped_column(String(500), default="")
