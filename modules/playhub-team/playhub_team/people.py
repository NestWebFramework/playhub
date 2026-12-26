"""The people of the team: who they are, those called and not yet come, and what is told of them on the site."""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from nest_auth import ONE, AccountError, entrust, find_named, held_by, move_rows, name_taken, record, told
from nest_auth.models import Grant, User, utcnow
from nest_auth.permissions import look_again
from nest_vouch import service as vouch
from sqlalchemy import delete, select, update

from .models import Invite, Raised
from .roles import COMMON, FLAG, Held, parse, role_of

MOST = 2**31  # a number past this is no row's
KEPT = 20  # seconds what is asked on every page is remembered, in each process


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    held: frozenset[Held]  # all their roles
    by_hand: frozenset[Held]  # those given here, not by a game
    stands: frozenset[Held]  # those they are shown to the others with (``beside``)
    owner: bool
    seen: datetime | None  # last in the panel


class People:
    def __init__(self, db: Any) -> None:
        self._db = db
        self._kept: dict[str, tuple[float, Any]] = {}

    def changed(self, _user_id: Any = None) -> None:
        self._kept.clear()

    def _keep(self, key: str, read: Any) -> Any:
        at, value = self._kept.get(key, (0.0, None))
        if value is None or time.monotonic() - at > KEPT:
            value = read()
            self._kept[key] = (time.monotonic(), value)
        return value

    # --- who is in it --------------------------------------------------------------------------

    def all(self) -> list[Person]:
        """Everybody with a role: the owner first, the others by name."""
        with self._db.session() as s:
            granted: dict[int, set[Held]] = defaultdict(set)
            given: dict[int, set[Held]] = defaultdict(set)
            told_now: dict[int, set[Held]] = defaultdict(set)
            now = utcnow()
            for uid, role, scope, source, until in s.execute(select(Grant.user_id, Grant.role, Grant.scope, Grant.source, Grant.until)):
                granted[uid].add((role, scope))
                if not source:
                    given[uid].add((role, scope))
                elif until is not None and until > now:
                    told_now[uid].add((role, scope))
            rows = s.scalars(select(User).where(User.active.is_(True), (User.roles != "") | User.id.in_(granted))).all()
            out = []
            for u in rows:
                everywhere = {r for r in (u.roles or "").split(",") if r}
                held = frozenset(h for h in {(r, "") for r in everywhere} | granted[u.id] if role_of(h))
                by_hand = frozenset(h for h in {(r, "") for r in everywhere} | given[u.id] if role_of(h))
                owner = "admin" in everywhere
                if owner or held:
                    stands = by_hand | (held & told_now[u.id] if u.panel_at else frozenset())
                    out.append(Person(u.id, u.name or "?", held, by_hand, stands, owner, u.panel_at))
        return sorted(out, key=lambda p: (not p.owner, p.name.casefold()))

    def beside(self, scope: str) -> set[int]:
        """Who stands for the team in a zone, wherever they are and whether or not their panel is open: those with a role
        there, and those with one everywhere. One with a role from a game once they opened the panel for the first time (until
        then nothing here told them the others see it), and while the game answers that they have it."""

        def read() -> dict[str, set[int]]:
            out: dict[str, set[int]] = defaultdict(set)
            for p in self.all():
                for where in {""} if p.owner else {sc for _r, sc in p.stands}:
                    out[where].add(p.id)
            return out

        found = self._keep("beside", read)
        return found.get("", set()) | found.get(scope or COMMON, set())

    # --- those called ----------------------------------------------------------------------------

    def called(self) -> list[Invite]:
        with self._db.session() as s, s.begin():
            s.execute(delete(Invite).where(Invite.expires_at <= utcnow()))
        with self._db.session() as s:
            rows = list(s.scalars(select(Invite).order_by(Invite.created_at)))
            s.expunge_all()
            return rows

    def waits(self, user_id: int) -> bool:
        """Whether an invitation waits for them, cheaply: asked on every page they open."""
        ends = self._keep("called", lambda: {i.user_id: i.expires_at for i in self.called()})
        return ends.get(user_id, datetime.min) > utcnow()

    def invitation(self, user_id: int) -> Invite | None:
        if not 0 < user_id < MOST:
            return None
        with self._db.session() as s:
            row = s.scalar(select(Invite).where(Invite.user_id == user_id, Invite.expires_at > utcnow()))
            if row is not None:
                s.expunge(row)
            return row

    def call(self, user_id: int, held: set[Held], by: int, days: int) -> None:
        """An invitation, in place of any they had."""
        now = utcnow()
        with self._db.session() as s, s.begin():
            s.execute(delete(Invite).where(Invite.user_id == user_id))
            s.add(Invite(user_id=user_id, held=told(held), by=by, created_at=now, expires_at=now + timedelta(days=days)))
        self.changed()

    def take(self, user_id: int, number: int) -> set[Held] | None:
        """The invitation used up, by one request alone; what it gave, or None when it is no more (used, withdrawn,
        too old, another in its place)."""
        if not 0 < number < MOST:
            return None
        with self._db.session() as s, s.begin():
            mine = (Invite.id == number, Invite.user_id == user_id, Invite.expires_at > utcnow())
            held = s.scalar(select(Invite.held).where(*mine))
            gone = s.execute(delete(Invite).where(*mine)).rowcount
        self.changed()
        return parse(held or "") if gone == 1 else None

    def forget(self, user_id: int) -> None:
        with self._db.session() as s, s.begin():
            s.execute(delete(Invite).where(Invite.user_id == user_id))
            for by in (Invite.by, Raised.by):  # what they asked of others waits still, asked by nobody
                s.execute(update(by.class_).where(by == user_id).values(by=0))
        self.changed()

    def export(self, user_id: int) -> dict[str, Any] | None:
        """account.export: the invitation that waits for them, if one does."""
        i = self.invitation(user_id)
        return {"invitation": {"roles": i.held, "at": f"{i.created_at:%Y-%m-%d}", "until": f"{i.expires_at:%Y-%m-%d}"}} if i is not None else None

    def join(self, s: Any, old: int, new: int) -> Any:
        """account.join, in its session: an invitation that waited for the account that goes waits for the one that stays, unless
        that has its own. (One with a role is not joined; whoever had one before may be named by what they did then.)"""
        move_rows(s, Invite.user_id, old, new, ONE)
        move_rows(s, Invite.by, old, new)
        move_rows(s, Raised.by, old, new)
        return self.changed

    # --- finding one ------------------------------------------------------------------------------

    def named(self, name: str) -> User | None:
        """The member of exactly this name (large and small letters alike), as auth tells names apart; nobody else is ever
        listed or hinted at. Not the owner's accounts."""
        found = find_named(self._db, name)
        return self.member(found.id) if found is not None else None

    def alike(self, found: User) -> bool:
        """Whether another's name reads like theirs, or did until lately: both are from before auth refused such names."""
        return name_taken(self._db, found.name, but=found.id)

    def member(self, user_id: int) -> User | None:
        """One who may have a role from here."""
        if not 0 < user_id < MOST:
            return None
        with self._db.session() as s:
            u = s.get(User, user_id)
            if u is None or not u.active or u.staff or "admin" in (u.roles or "").split(","):
                return None
            s.expunge(u)
            return u

    def held(self, user_id: int) -> set[Held]:
        """All their roles, given here or told by a game."""
        return {h for h in held_by(self._db, user_id) if role_of(h)}

    def by_hand(self, user_id: int) -> set[Held]:
        """Those given here: what is changed and taken away here."""
        return {h for h in held_by(self._db, user_id, by_hand=True) if role_of(h)}

    def only_from_games(self, nest: Any) -> None:
        """A role given by hand that is not PlayHub's keeper's (in a part of the site, or a moderator's or an editor's
        everywhere), from before the games told theirs, is taken away; so is an invitation to one. The owner's stay."""
        with self._db.session() as s:
            old = set(s.scalars(select(Grant.user_id).where(Grant.source == "")))
            for uid, held in s.execute(select(User.id, User.roles).where(User.roles != "")):
                everywhere = {(r, "") for r in held.split(",") if r}
                if ("admin", "") not in everywhere and not everywhere <= FLAG:
                    old.add(uid)
            asked = [(i.id, i.user_id, i.held) for i in s.scalars(select(Invite)) if i.held and not parse(i.held) <= FLAG]
        for user_id in old:
            was = held_by(self._db, user_id, by_hand=True)
            left = {h for h in was if not h[1]} if ("admin", "") in was else was & FLAG
            record(self._db, None, "team.change", f"account:{user_id}", before=told(was), after=told(left), level="danger",
                   reason="Rolurile într-un joc vin acum din joc.")
            try:
                entrust(nest, self._db, user_id, left)
            except AccountError:  # the owner's own account, a staff one, or a closed one: what is written alone goes
                with self._db.session() as s, s.begin():
                    s.execute(delete(Grant).where(Grant.user_id == user_id, Grant.source == ""))
                    s.execute(update(User).where(User.id == user_id).values(roles=",".join(sorted(r for r, _sc in left))))
                look_again(nest, user_id)
        for number, user_id, held in asked:
            left = parse(held) & FLAG
            record(self._db, None, "team.withdraw", f"account:{user_id}", before=held, after=told(left),
                   reason="Rolurile într-un joc vin acum din joc.")
            with self._db.session() as s, s.begin():
                mine = Invite.id == number
                s.execute(update(Invite).where(mine).values(held=told(left)) if left else delete(Invite).where(mine))
        if old or asked:
            self.changed()

    def from_a_game(self, user_id: int) -> bool:
        return bool(vouch.identities(self._db, user_id))


# --- the reports passed up ------------------------------------------------------------------------


def raised(db: Any) -> dict[tuple[str, int], Raised]:
    with db.session() as s:
        rows = list(s.scalars(select(Raised)))
        s.expunge_all()
        return {(r.kind, r.item): r for r in rows}


def raised_to(db: Any, kind: str, item: int) -> int:
    """The step one of them waits for; 0: for nobody above."""
    with db.session() as s:
        return s.scalar(select(Raised.level).where(Raised.kind == kind, Raised.item == item)) or 0


def lift(db: Any, kind: str, item: int, level: int, by: int, why: str) -> None:
    with db.session() as s, s.begin():
        s.merge(Raised(kind=kind, item=item, level=level, by=by, at=utcnow(), why=why[:500]))


def settled(db: Any, kind: str, items: list[int]) -> None:
    if items:
        with db.session() as s, s.begin():
            s.execute(delete(Raised).where(Raised.kind == kind, Raised.item.in_(items)))
