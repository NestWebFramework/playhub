"""The small marks beside a member's name: the games they chose to show, of those linked to their account. None until
chosen; a game taken off the account is shown no more; all go with the account."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from sqlalchemy import delete, select

from .models import Mark


def chosen(db: Any, ids: Collection[int]) -> dict[int, set[str]]:
    with db.session() as s:
        rows = s.execute(select(Mark.user_id, Mark.game).where(Mark.user_id.in_(list(ids)))).all()
    out: dict[int, set[str]] = {}
    for user_id, game in rows:
        out.setdefault(user_id, set()).add(game)
    return out


def choose(db: Any, user_id: int, games: Collection[str]) -> None:
    with db.session() as s, s.begin():
        s.execute(delete(Mark).where(Mark.user_id == user_id))
        s.add_all(Mark(user_id=user_id, game=g) for g in dict.fromkeys(games))


def forget(db: Any, user_id: int) -> None:
    choose(db, user_id, ())


def join(s: Any, old: int) -> None:
    """account.join: two accounts made one. What one chose to show beside the name that goes is not shown beside the
    other, whose own choice stays."""
    s.execute(delete(Mark).where(Mark.user_id == old))


def beside(db: Any, levels: Any, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """people.marks: the games each chose and still has, in their order."""
    return {
        user_id: [{"text": levels.games[g]["title"], "colour": g} for g in levels.played(user_id) if g in games]
        for user_id, games in chosen(db, ids).items()
    }
