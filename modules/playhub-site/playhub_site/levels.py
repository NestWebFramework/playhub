"""Who reads, writes and looks after each place: the one table (games.yml, ``places``) and the one function that
answers for it, whatever road one comes by (Nest's rooms and forum ask it: ``place.access``).

    public         anyone, without an account
    members        whoever has come in, from any game
    game:<game>    those with an account of that game linked (its team too)
    team:<game>    the game's own keepers and moderators
    team           PlayHub's keepers

A role is held everywhere (PlayHub's keeper) or in a game's zone (``game:<game>``: told by that game);
what each may do is the matrix's (module.yml, auth; the module playhub-team names the people). Whoever has any role in a
game's zone reads its players' places.

A room made in the panel (the module playhub-team, "Camere") is in no table: its level is of its zone, and of whom it was made
for, which nobody changes (the hub's word, ``hub.place``): ``game:<game>`` or ``team:<game>``, in the common zone ``members``
or ``team``.

A section of the forum may be made for others in the panel ("Forum"; sections.py): it then has the level chosen there, one the owner
added its zone too. Never a wider one over what is written, but for a change of mind: back to what it was while nobody wrote since.

A place in neither is the team's; a level not known stops the start. A game nobody can play yet has no
players: its players' places stand at ``members`` until it opens, and say so. A place's level is noted once it is
used, and is never made looser over what is written there: the stricter one stays (``Levels.settle``).

Private messages are in no place here: they are for the two who write them, whoever asks (talks.py)."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nest_auth import active_user
from nest_chat import service as chat
from nest_forum import moderation
from nest_forum import service as forum
from nest_forum.models import Post, Topic
from nest_meetings.models import Meeting
from nest_vouch import identities
from sqlalchemy import or_, select

from nest.host import HostError

from .sections import WHO, Chosen, level_of, who_of

log = logging.getLogger("playhub")
COMMON = "zone:common"  # the scope of the common places: nobody holds a role in it alone, PlayHub's keepers hold theirs everywhere
HOME = "playhub"  # the common rooms' space in the hub (module.yml); a game's has its slug
Text = dict[str, str]

PUBLIC: Text = {"ro": "Public", "en": "Public"}
MEMBERS: Text = {"ro": "Membri", "en": "Members"}
TEAM: Text = {"ro": "Echipa PlayHub", "en": "The PlayHub team"}
ANYONE: Text = {"ro": "Poate citi oricine, și fără cont.", "en": "Anyone can read it, without an account too."}


def spread(rows: Any, games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The table's rows, those written with {game} once for each game (``when: playable``: for those one can play), and those
    of one game (``game: <slug>``) in its zone."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("at") and r.get("level") for r in rows):
        raise HostError("games.yml: each place has at: and level:")
    if lost := {r["game"] for r in rows if r.get("game")} - {g["slug"] for g in games}:
        raise HostError(f"games.yml: places: there is no game {', '.join(sorted(map(repr, lost)))}")
    out: list[dict[str, Any]] = []
    for g in [None, *games]:
        for r in rows:
            whose = r.get("game")
            if (g is not None and g["slug"] != whose) if whose else ("{game}" in r["at"]) != (g is not None):
                continue
            if g is None:
                if not whose:
                    out.append({**r, "game": ""})
            elif r.get("when") != "playable" or g.get("playable"):
                out.append({**r, **{k: r[k].replace("{game}", g["slug"]) for k in ("at", "level")}, "game": g["slug"]})
    return out


def scope_of(zone: str) -> str:
    """The scope a role is held in for a zone: a game's slug, or "" for the common places."""
    return f"game:{zone}" if zone else COMMON


def holds(wide: str, narrow: str) -> bool:
    """Whether everyone who reads a place of the level ``narrow`` reads one of the level ``wide`` too."""
    if wide == narrow or wide == "public" or narrow == "team":
        return True
    if wide == "members":
        return narrow != "public"
    return wide.startswith("game:") and narrow == wide.replace("game:", "team:")


class Levels:
    def __init__(self, places: list[dict[str, Any]], games: list[dict[str, Any]], db: Any, note: Path,
                 room: Callable[[str], dict[str, Any] | None]) -> None:  # fmt: skip
        """``room``: what the hub knows of one of its rooms (``hub.place``)."""
        self.games = {g["slug"]: g for g in games}
        self.of_issuer = {iss: g["slug"] for g in games for iss in g.get("accounts") or ()}
        known = {"public", "members", "team", *(f"{kind}:{slug}" for slug in self.games for kind in ("game", "team"))}
        self.places: dict[str, dict[str, Any]] = {}
        for p in places:
            if p["level"] not in known:
                raise HostError(f"games.yml: {p['at']}: there is no level '{p['level']}'")
            if p["at"] in self.places:
                raise HostError(f"games.yml: {p['at']} is written twice")
            self.places[p["at"]] = p
        self._db, self._note, self._room, self._lock = db, note, room, threading.Lock()
        self._levels: dict[str, str] | None = None
        self.chosen = Chosen(note.with_name("playhub-sections.json"))
        self._by = self.chosen.stamp()  # what the levels were settled by

    # --- what is said of a place --------------------------------------------------------------

    def _hub(self, place: str) -> dict[str, Any] | None:
        return self._room(place) if place.startswith("hub:") else None

    def zone_of(self, space: str) -> str | None:
        """The zone of one of the hub's spaces, by its key; None: of nobody here."""
        return "" if space == HOME else space if space in self.games else None

    def row(self, place: str) -> dict[str, Any]:
        """The table's row, or what stands for it of a room or a section made in the panel; {}: nothing is said of it."""
        if place.startswith("forum:"):
            said, one = self.places.get(place), self.chosen.of(place.partition(":")[2])
            if said is None:
                return {"at": place, "level": level_of(one["who"], one["game"]), "game": one["game"]} if "game" in one else {}
            return {**said, "level": level_of(one["who"], said["game"])} if "who" in one else said
        room = self._hub(place)
        if room is None or not room["made"]:
            return self.places.get(place, {})
        zone = self.zone_of(room["space"])
        if zone is None:
            return {}
        if room["audience"] == "space":
            return {"at": place, "level": f"game:{zone}" if zone else "members", "game": zone}
        return {"at": place, "level": f"team:{zone}" if zone else "team", "game": zone}

    # --- the level of a place ---------------------------------------------------------------

    def level(self, place: str) -> str:
        """The level in force: the one said, or the stricter one the place keeps from before."""
        by, levels = self.chosen.stamp(), self._levels
        if levels is None or self._by != by:  # (another worker, or this one, changed who sees a section)
            with self._lock:
                if self._levels is None or self._by != by:
                    self._levels, self._by = self.settle(), by
                levels = self._levels
        if place not in levels and self.row(place):  # a room made since the start
            with self._lock:
                self._levels = levels = {**self._levels, **self.settle(place)}
        return levels.get(place, "team")

    def _asked(self, place: str) -> str:
        """The level said today: the players' places of a game nobody plays yet are the members'."""
        return self._open_now(self.row(place).get("level", "team"))

    def settle(self, *some: str) -> dict[str, str]:
        """Every place's level (or that of ``some``), noted; one with something written keeps the stricter one it had."""
        with self._alone():
            was = json.loads(self._note.read_text(encoding="utf-8")) if self._note.is_file() else {}
            now = {}
            for at in some or {*self.places, *was}:
                if at.startswith("hub:") and self._hub(at) is None:
                    continue  # no such room, or another worker made it a moment ago: what is noted of it stays
                new, old = self._asked(at), was.get(at)
                if old and not holds(old, new) and self._written(at):
                    log.error("%s stays at '%s': it cannot be opened to '%s' over what is already written there", at, old, new)
                    new = old
                now[at] = new
            self._write(now)
        return now

    # --- who sees a section of the forum, as the owner chooses ----------------------------------------------------

    def widest(self, slug: str) -> str:
        """The widest level a section may be given: one shown on pages of its own (the proposals, the problems, which the players
        let the players see) keeps to that of the table."""
        said = self.places.get(f"forum:{slug}", {})
        return said["level"] if said.get("page") else "public"

    def choices(self, slug: str, game: str) -> list[dict[str, Any]]:
        """Whom a section may be made for: {"who", "on", "may"} each; ``may``: whether it can be chosen now."""
        place, row = f"forum:{slug}", self.row(f"forum:{slug}")
        now, said = self.level(place), row.get("level", "team")
        on = said if self._asked(place) == now else now
        out = []
        for who in WHO:
            level = level_of(who, game)
            if (who != "players" or game) and holds(self.widest(slug), level):
                out.append({"who": who, "level": level, "on": level == on, "may": level == on or self.may_choose(slug, level)})
        return out

    def who(self, slug: str) -> dict[str, Any]:
        """Who really sees a section: {"who", "game", "until"}: ``until``: its game's players, once it opens; the members till then."""
        place = f"forum:{slug}"
        level, said = self.level(place), self.row(place).get("level", "team")
        kind, _, game = said.partition(":")
        until = kind == "game" and self._asked(place) == level != said
        return {"who": "players" if until else who_of(level), "game": self.zone(place), "until": until}

    def _open_now(self, level: str) -> str:
        kind, _, slug = level.partition(":")
        return "members" if kind == "game" and not self.games[slug].get("playable") else level

    def may_choose(self, slug: str, level: str) -> bool:
        place = f"forum:{slug}"
        new = self._open_now(level)
        if not holds(self.widest(slug), level):
            return False
        if holds(self.level(place), new) or not self._written(place):
            return True
        before = self.chosen.of(slug).get("before")  # made narrower by mistake: back, while nobody wrote for those alone
        return bool(before) and holds(before["level"], new) and not self._written_since(slug, datetime.fromisoformat(before["at"]))

    def choose(self, slug: str, game: str, who: str | None = None, about: str | None = None) -> bool:
        """What the owner says of a section; False: that is wider than what is written there allows. ``game``: the zone of one added."""
        place = f"forum:{slug}"
        level = level_of(who, game) if who is not None else None
        if level is not None and not self.may_choose(slug, level):
            return False
        old = self.level(place)
        with self._alone():
            one = dict(self.chosen.of(slug))
            if about is not None:
                one["about"] = about
            if place not in self.places:
                one["game"] = game
            if level is not None:
                new = self._open_now(level)
                if new != old and holds(old, new) and self._written(place):
                    if "before" not in one or self._written_since(slug, datetime.fromisoformat(one["before"]["at"])):
                        one["before"] = {"level": old, "at": datetime.now(UTC).replace(tzinfo=None).isoformat()}
                elif one.get("before", {}).get("level") == new:
                    del one["before"]
                one["who"] = who
                self._write({place: new})
            self.chosen.keep(slug, one)
        return True

    def kept(self, slug: str) -> bool:
        """Whether a section is one of a game's five, or has pages of its own: such a one stays."""
        said = self.places.get(f"forum:{slug}", {})
        return bool(said.get("game") or said.get("page"))

    def forget(self, slug: str) -> None:
        """A section that is no more: one that takes its address later is a new one."""
        with self._alone():
            if self.chosen.of(slug):
                self.chosen.keep(slug, None)
            self._write({f"forum:{slug}": None})

    def _written_since(self, slug: str, at: datetime) -> bool:
        b = forum.board(self._db, slug)
        if b is None:
            return False
        there = select(Post.id).join(Topic, Topic.id == Post.topic_id).where(Topic.board_id.in_(forum.subtree(self._db, b.id)))
        with self._db.session() as s:
            return s.scalar(there.where(or_(Post.created_at >= at, Post.edited_at >= at)).limit(1)) is not None

    def _write(self, some: dict[str, str | None]) -> None:
        """The note, with these levels changed (None: taken out); under ``_alone``."""
        was = json.loads(self._note.read_text(encoding="utf-8")) if self._note.is_file() else {}
        now = {at: level for at, level in {**was, **some}.items() if level is not None}
        if now != was:
            made = self._note.with_name(f"{self._note.name}.{os.getpid()}.{threading.get_ident()}")
            made.write_text(json.dumps(now, indent=1, sort_keys=True), encoding="utf-8")
            made.replace(self._note)

    @contextmanager
    def _alone(self) -> Iterator[None]:
        """No other worker writes the note meanwhile: what one adds is not lost by another's."""
        with self._note.with_suffix(".lock").open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            yield

    def _written(self, at: str) -> bool:
        kind, _, slug = at.partition(":")
        if kind == "meetings":
            with self._db.session() as s:
                return s.scalar(select(Meeting.id).where(Meeting.audience == slug).limit(1)) is not None
        if kind == "hub":
            return bool(chat.history(self._db, f"hub.{slug}", limit=1))
        b = forum.board(self._db, slug)
        return b is not None and forum.reach(self._db, b.id)["topics"] > 0

    def zone(self, place: str) -> str:
        """The game a place is of; "" for the common ones."""
        return self.row(place).get("game", "")

    def members_write(self, place: str) -> bool:
        """Whether whoever reads it writes there too, not the team alone."""
        return self.row(place).get("write") != "team"

    # --- the one function -------------------------------------------------------------------

    def played(self, user_id: int) -> list[str]:
        """The games with an account linked to this one, in their order."""
        found = {self.of_issuer.get(i.iss) for i in identities(self._db, user_id)}
        return [slug for slug in self.games if slug in found]

    def shares(self, host: Any, one: int, other: int) -> bool:
        """Whether two members have a game in common: an account of it each, or the care of it. PlayHub's team has all."""
        return bool(self._games(host, one) & self._games(host, other))

    def _games(self, host: Any, user_id: int) -> set[str]:
        user = active_user(self._db, user_id)
        if user is None:
            return set()
        user = host.lookup("auth.rights", user) or user
        if user.can("hub.team"):
            return set(self.games)
        return {*self.played(user_id), *(slug for slug in self.games if user.can_in(f"game:{slug}", "hub.team"))}

    def reads(self, user: Any, place: str, memo: dict[Any, Any]) -> bool:
        return self.sees(user, self.level(place), memo)

    def sees(self, user: Any, level: str, memo: dict[Any, Any]) -> bool:
        """Whether this member (None: a visitor) reads the places of a level."""
        kind, _, slug = level.partition(":")
        if kind == "public":
            return True
        if user is None:
            return False
        if kind == "members" or user.can("hub.team"):
            return True
        if user.can_in(scope_of(slug), "hub.team"):
            return True
        if kind != "game":
            return False
        if user.can_in(scope_of(slug), "hub.announce"):  # its editors
            return True
        key = ("playhub.played", user.id)
        if key not in memo:
            memo[key] = self.played(user.id)
        return slug in memo[key]

    def access(self, ask: dict[str, Any]) -> dict[str, Any] | None:
        """place.access: all one may do in a place, and what the page says of it."""
        user, place, memo = ask["user"], ask["place"], ask["memo"]
        if ((room := self._hub(place)) is not None and room["gone"]) or not self.reads(user, place, memo):
            return None
        level, zone = self.level(place), self.zone(place)
        right = "forum.moderate" if place.startswith("forum:") else "chat.moderate"
        everywhere = user is not None and user.can(right)
        judge = everywhere or (user is not None and user.can_in(scope_of(zone), right))
        team_writes = not self.members_write(place)
        kind = level.partition(":")[0]
        return {
            "read": True,
            "write": user is not None and (not team_writes or user.can_in(scope_of(zone), "hub.announce")),
            "judge": judge,
            # a word given in a game's zone holds there alone, whoever gives it; in the common one, everywhere if they may
            "scope": "" if everywhere and not zone else scope_of(zone),
            "held": self.held(user.id, zone, memo) if user is not None else None,
            "kind": kind,
            "open": kind == "public",
            "label": self.label(level),
            "note": ANYONE if kind == "public" else "",
            "notice": self.soon(place),
        }

    def label(self, level: str) -> Text:
        kind, _, slug = level.partition(":")
        if not slug:
            return {"public": PUBLIC, "members": MEMBERS}.get(kind, TEAM)
        title = self.games[slug]["title"]
        if kind == "game":
            return {"ro": f"Jucători {title}", "en": f"{title} players"}
        return {"ro": f"Echipa {title}", "en": f"The {title} team"}

    def audiences(self, _ask: Any = None) -> list[dict[str, Any]]:
        """meetings.audiences: whom an evening may be made for, and in which zone one holds the right to make it: the members, and
        each game's players (until it opens, the members too, as in its rooms)."""
        out = [{"key": "members", "label": {"ro": "Toți membrii", "en": "All the members"}, "scope": COMMON}]
        for slug, g in self.games.items():
            label = self.label(f"game:{slug}") if g.get("playable") else {"ro": f"Zona {g['title']}, deocamdată toți membrii", "en": f"The {g['title']} zone, for now all the members"}
            out.append({"key": slug, "label": label, "scope": scope_of(slug)})
        return out

    def soon(self, place: str) -> Text | str:
        """What a room of a game not opened yet says beforehand."""
        kind, _, slug = self.row(place).get("level", "").partition(":")
        if kind != "game" or self.level(place) != "members":
            return ""
        title = self.games[slug]["title"]
        return {
            "ro": f"Când se deschide {title}, aici vor citi doar jucătorii lui, și ce s-a scris până atunci.",
            "en": f"When {title} opens, only its players will read here, what was written before too.",
        }

    def held(self, user_id: int, zone: str, memo: dict[Any, Any]) -> Any:
        """Until when a moderator keeps one from writing in a game's zone ("": in the common places), whether the word
        was given in the rooms or in the forum."""
        key = ("playhub.held", user_id, zone)
        if key not in memo:
            asked = (chat.muted_until, moderation.muted_until)
            ends = [f(self._db, user_id, scope=scope) for scope in ("", scope_of(zone)) for f in asked]
            memo[key] = max((x for x in ends if x is not None), default=None)
        return memo[key]

    def wider(self, ask: dict[str, Any]) -> bool:
        """place.wider: whether some who may not read "from" read "to"."""
        return not holds(self.level(ask["from"]), self.level(ask["to"]))
