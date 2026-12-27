"""The rooms as whoever looks after a zone keeps them ("Camere"): PlayHub's keeper and the owner in all, a game's keeper in
that game's. The hub does the work (nest_hub.keeping) and asks nobody's rights: they are asked here, by the zone a room is in,
and each deed is in the log. Who reads a room is said by its zone (levels.py), never by the form."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from nest_auth import act, tidy_name
from nest_chat import service as chat
from nest_hub import RoomError, day_said, keeping

from nest import translator

from .roles import scope_of

HERE = ZoneInfo("Europe/Bucharest")
LANGUAGES = {"ro": "", "en": "_en"}  # what its field's name ends with


def zones(user: Any, games: list[str]) -> list[str]:
    """Where they look after the rooms: the games' slugs, and "" for the common ones."""
    return [z for z in (*games, "") if user.can_in(scope_of(z), "team.rooms")]


def _levels(nest: Any) -> Any:
    return nest.module_state["playhub-site"]["levels"]


def _in(nest: Any, zone: str) -> list[Any]:
    """The rooms of a zone: the open ones in their order, the team's last of them, then the closed that may still be read."""
    levels = _levels(nest)
    return [r for s in keeping.spaces(nest) if levels.zone_of(s.key) == zone for r in s.rooms]


def one(nest: Any, mine: list[str], slug: str) -> tuple[Any, str]:
    """A room and its zone; 404 for any that is not theirs, as for one that is not there."""
    for zone in mine:
        for room in _in(nest, zone):
            if room.slug == slug:
                return room, zone
    raise HTTPException(404)


def stays(nest: Any, room: Any) -> RoomError | None:
    """What keeps an open room from being closed: it is the team's, or one always open, or the last its zone's members write in
    (the hub's own rule for the last, asked again as it closes it)."""
    return RoomError("keep") if room.audience == "team" else keeping.may(nest, room.slug).why


def listed(request: Any, mine: list[str]) -> list[dict[str, Any]]:
    """The list, by zone: each room with who reads it, how many days ago somebody wrote there last (None: nobody yet) and what may
    be done with it."""
    nest, today = request.app.state.nest, datetime.now(HERE).date()
    db, levels, locale, out = nest.bindings.get("nest.db"), _levels(nest), translator(request).locale, []
    words = lambda text: text.get(locale) or next(iter(text.values()), "") if isinstance(text, dict) else text  # noqa: E731
    for zone in mine:
        there, shut = [], []
        for r in _in(nest, zone):
            row = {"slug": r.slug, "name": words(r.title), "about": words(r.about)}
            if r.closed_at is not None:
                shut.append({**row, "at": r.closed_at, "day": day_said(request, r.closed_at), "until": day_said(request, keeping.gone_at(nest, r))})
                continue
            last, may = chat.history(db, r.key, limit=1), keeping.may(nest, r.slug)
            ago = (today - datetime.fromisoformat(last[0]["at"]).replace(tzinfo=UTC).astimezone(HERE).date()).days if last else None
            who = levels.label(levels.level(f"hub:{r.slug}"))
            line = keeping.pinned(nest, r)
            there.append({**row, "pinned": words(line.words) if line else "", "who": words(who), "ago": ago, "up": may.up, "down": may.down})
        out.append({"slug": zone, "rooms": there, "closed": shut})
    return out


def form(nest: Any, room: Any) -> dict[str, str]:
    """What the form to change it begins with."""
    title, about = keeping.texts(nest, room.title), keeping.texts(nest, room.about)
    return {f"{k}{end}": text.get(lang, "") for lang, end in LANGUAGES.items() for k, text in (("title", title), ("about", about))}


def _name(nest: Any, room: Any) -> str:
    """As the log keeps it: in the site's own language."""
    return next(iter(keeping.texts(nest, room.title).values()), room.slug)


def _texts(nest: Any, said: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """The name and the few words by language; what is plainly wrong with them is said before anything is noted in the log."""
    title, about = ({lang: said[f"{k}{end}"] for lang, end in LANGUAGES.items()} for k in ("title", "about"))
    if not title["ro"]:
        raise RoomError("title")
    for name, texts in (("title", title), ("about", about)):
        if any(len(x) > (most := nest.module_state["hub"][f"{name}_most"]) for x in texts.values()):
            raise RoomError(f"{name}_long", n=most)
    return title, about


def _done(request: Any, user: Any, code: str, zone: str, slug: str, work: Callable[[], Any], before: str = "", after: str = "") -> Any:
    """``work``, with its row in the log; one the hub refuses is noted as not done."""
    target = f"hub.room:{slug}" if slug else "hub.room"
    with act(request, user, code, target, reason="", before=before, after=after, scope=scope_of(zone), ask_why=False) as a:
        try:
            made = work()
        except RoomError as e:
            a.refused()
            if e.code == "no_room":  # gone since the page was opened
                raise HTTPException(404) from None
            raise
        if code in ("team.room_make", "team.room_change"):  # its name as it was kept
            a.done(after=_name(request.app.state.nest, made), target=f"hub.room:{made.slug}")
        return made


def make(request: Any, user: Any, zone: str, said: dict[str, str]) -> Any:
    """Its address begins with its zone's: a number after it tells nothing of another zone's rooms."""
    nest = request.app.state.nest
    title, about = _texts(nest, said)
    if said["who"] not in keeping.AUDIENCES:
        raise RoomError("audience")
    space = next(s.key for s in keeping.spaces(nest) if _levels(nest).zone_of(s.key) == zone)
    return _done(request, user, "team.room_make", zone, "", lambda: keeping.make(nest, space, title, about, said["who"], under=space), after=tidy_name(title["ro"]))


def change(request: Any, user: Any, room: Any, zone: str, said: dict[str, str]) -> None:
    nest = request.app.state.nest
    title, about = _texts(nest, said)
    _done(request, user, "team.room_change", zone, room.slug, lambda: keeping.change(nest, room.slug, title=title, about=about), _name(nest, room), tidy_name(title["ro"]))


def pin(request: Any, user: Any, room: Any, zone: str, form: Any) -> None:
    """The line at the head of the room, written or changed (``form``: keeping.pin_fields')."""
    nest = request.app.state.nest
    typed = keeping.pin_typed(request, form)
    was, words = keeping.pinned(nest, room), next(iter(" ".join(x.split()) for x in typed["line"].values()), "")
    before = next(iter(keeping.texts(nest, was.words).values()), "") if was else ""
    _done(request, user, "team.room_pin", zone, room.slug, lambda: keeping.pin(nest, room.slug, **typed), before, words)


def unpin(request: Any, user: Any, room: Any, zone: str) -> None:
    nest = request.app.state.nest
    if (was := keeping.pinned(nest, room)) is not None:  # else its time has passed: the page was old
        _done(request, user, "team.room_unpin", zone, room.slug, lambda: keeping.unpin(nest, room.slug), next(iter(keeping.texts(nest, was.words).values()), ""))


def move(request: Any, user: Any, room: Any, zone: str, way: str) -> None:
    nest = request.app.state.nest
    if way not in ("up", "down"):
        raise HTTPException(400)
    if getattr(keeping.may(nest, room.slug), way):  # else it is at the end already: the page was old
        _done(request, user, "team.room_move", zone, room.slug, lambda: keeping.move(nest, room.slug, way), after=_name(nest, room))


def close(request: Any, user: Any, room: Any, zone: str) -> None:
    nest = request.app.state.nest
    if (why := stays(nest, room)) is not None:
        raise why
    _done(request, user, "team.room_close", zone, room.slug, lambda: keeping.close(nest, room.slug), after=_name(nest, room))


def reopen(request: Any, user: Any, room: Any, zone: str) -> None:
    nest = request.app.state.nest
    if room.closed_at is None:
        raise RoomError("open")
    _done(request, user, "team.room_open", zone, room.slug, lambda: keeping.reopen(nest, room.slug), after=_name(nest, room))
