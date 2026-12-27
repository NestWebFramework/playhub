"""The games a member chose to show beside their name (none until chosen); those who are not shown as being here."""

from __future__ import annotations

from nest_db import model_base
from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

Base = model_base("playhub")


class Mark(Base):
    __tablename__ = "playhub_mark"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    game: Mapped[str] = mapped_column(String(60), primary_key=True)  # its slug


class Unseen(Base):
    """One who turned off "Arată când sunt aici" (seen.py); whoever has no row is shown."""

    __tablename__ = "playhub_unseen"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
