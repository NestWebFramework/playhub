"""Whether a member is shown among those who are here now ("Arată când sunt aici", on one's own page): yes, until they say
no. Asked by whoever says who is here (``people.unseen``: an account's number, True of one who does not want it said)."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from sqlalchemy import delete, select

from .models import Unseen


def hidden(db: Any, ids: Collection[int]) -> set[int]:
    """Those of these accounts who are not to be shown as being here."""
    if not ids:
        return set()
    with db.session() as s:
        return set(s.scalars(select(Unseen.user_id).where(Unseen.user_id.in_(list(ids)))))


def choose(db: Any, user_id: int, shown: bool) -> None:
    with db.session() as s, s.begin():
        s.execute(delete(Unseen).where(Unseen.user_id == user_id))
        if not shown:
            s.add(Unseen(user_id=user_id))


def join(s: Any, old: int, new: int) -> None:
    """account.join: two accounts made one. Whoever hid with either stays hidden."""
    if (row := s.get(Unseen, old)) is None:
        return
    s.delete(row)
    if s.get(Unseen, new) is None:
        s.add(Unseen(user_id=new))
