"""The forum's sections as the owner keeps them ("Forum"), by game: the five every game has, which stay where they are, and those the
owner added, which move, are put away and are deleted; the common ones after them. Who sees a section is chosen here
and kept by the site (playhub_site/levels.py), which refuses to open one wider over what is already written in it. Each deed is in the log."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from nest_auth import act, changed, tidy_name
from nest_forum import service as forum
from sqlalchemy.exc import IntegrityError

from nest.text import slugify

from .roles import scope_of
from .rooms import HERE

TITLE, ABOUT = 80, 200


class Refused(ValueError):
    """Said to the owner: "title", "wide"."""


def _site(request: Any) -> Any:
    return request.app.state.nest.module_state["playhub-site"]


def zones(request: Any) -> list[str]:
    return [*_site(request)["levels"].games, ""]


def _ago(at: datetime | None) -> int | None:
    """How many days ago, by the day here."""
    return (datetime.now(HERE).date() - at.replace(tzinfo=UTC).astimezone(HERE).date()).days if at else None


def listed(request: Any) -> list[dict[str, Any]]:
    """The list, by zone: each section with how much is in it, when somebody wrote last, who sees it, and whether it moves."""
    db, levels = request.app.state.nest.bindings.get("nest.db"), _site(request)["levels"]
    forums = _site(request)["shown"](request).forums
    out = []
    for zone in zones(request):
        first, added = forums.sections(zone)
        forums.latest([*first, *added])
        rows = [x | {"who": levels.who(x["slug"]), "ago": _ago(x["last"]["at"] if x["last"] else None)} for x in first if x["state"] != "later"]
        more = [x | {"who": levels.who(x["slug"]), "ago": _ago(x["last"]["at"] if x["last"] else None)} for x in added]
        for some in [more] if zone else [rows]:
            for i, x in enumerate(some):
                x |= {"up": i > 0, "down": i < len(some) - 1}
        away = [{"slug": r.board.slug, "name": forums.shorter(r.board.title)} for r in forum.boards(db, scoped=True)
                if r.board.archived and r.board.scope is None and r.board.parent_id is None and _zone(levels, r.board) == zone]  # fmt: skip
        out.append({"slug": zone, "rows": rows, "added": more, "away": away, "later": sum(x["state"] == "later" for x in first)})
    return out


def _zone(levels: Any, b: Any) -> str:
    return levels.zone(f"forum:{b.slug}")


def one(request: Any, slug: str) -> tuple[Any, str]:
    """A section and its zone; 404 for one that is not there, or not of the forum's own first row."""
    b = forum.board(request.app.state.nest.bindings.get("nest.db"), slug)
    if b is None or b.scope is not None or b.parent_id is not None:
        raise HTTPException(404)
    return b, _zone(_site(request)["levels"], b)


def form(request: Any, b: Any, zone: str) -> dict[str, Any]:
    """What its page begins with."""
    levels = _site(request)["levels"]
    about = levels.chosen.of(b.slug).get("about") or levels.places.get(f"forum:{b.slug}", {}).get("about", "") if b.owner else b.description
    return {"title": _site(request)["shown"](request).forums.shorter(b.title), "about": about, "starts": "team" if b.staff_topics else "all"}


def _whole(request: Any, title: str, zone: str) -> str:
    """The title as every list says it: with its game's after it."""
    return f"{title} · {_site(request)['levels'].games[zone]['title']}" if zone else title


def change(request: Any, user: Any, b: Any, zone: str, said: dict[str, str]) -> None:
    """Its name and words, who sees it, who begins topics in it. One with pages of its own keeps its name and who writes in it."""
    levels, db = _site(request)["levels"], request.app.state.nest.bindings.get("nest.db")
    about, title = " ".join(said["about"].split())[:ABOUT], tidy_name(said["title"])[:TITLE]
    if not b.owner and not title:
        raise Refused("title")
    was = form(request, b, zone) | {"who": levels.who(b.slug)["who"]}
    choices = {c["who"]: c for c in levels.choices(b.slug, zone)}
    who = said["who"] if said["who"] in choices else was["who"]
    new = {"title": was["title"] if b.owner else title, "about": about, "starts": was["starts"] if b.owner or said["starts"] not in ("all", "team") else said["starts"], "who": who}
    before, after = changed(was, new)
    if not before and not after:
        return
    with act(request, user, "forum.board_save", f"forum.board:{b.id}", ask_why=False, before=before, after=after, scope=scope_of(zone)) as a:
        if not levels.choose(b.slug, zone, who if who != was["who"] else None, about if b.owner else None):
            a.refused()
            raise Refused("wide")
        if not b.owner:
            forum.update_board(db, b.id, title=_whole(request, title, zone) if title != was["title"] else b.title, description=about, staff_topics=new["starts"] == "team")
    if who != was["who"]:  # the pages open now: whoever may read it no more
        request.app.state.nest.gather("place.changed", None)


def make(request: Any, user: Any, zone: str, said: dict[str, str]) -> str:
    """A section of the owner's own, the last of its zone. Its address begins with its game's."""
    levels, db = _site(request)["levels"], request.app.state.nest.bindings.get("nest.db")
    title, about = tidy_name(said["title"])[:TITLE], " ".join(said["about"].split())[:ABOUT]
    if not title:
        raise Refused("title")
    who = said["who"] if said["who"] in WHOSE[bool(zone)] else "team"
    with act(request, user, "forum.board_add", ask_why=False, after=title, scope=scope_of(zone)) as a:
        base = slugify(f"{zone}-{title}" if zone else title)[:60].strip("-") or f"{zone or 'comun'}-sectiune"
        slug, n = base, 1
        while forum.board(db, slug) is not None or f"forum:{slug}" in levels.places or slug in TAKEN:
            n += 1
            slug = f"{base}-{n}"
        levels.forget(slug)  # (one deleted had this address: nothing of it is this one's)
        levels.choose(slug, zone, who)  # before it is there: it is never seen by others than those chosen
        last = max((r.board.position for r in forum.boards(db, scoped=True)), default=0)
        try:
            b = forum.ensure_board(db, _whole(request, title, zone), slug=slug, description=about, position=last + 1, group=zone or "playhub")
        except IntegrityError:
            raise HTTPException(409) from None
        if said["starts"] == "team":
            forum.update_board(db, b.id, title=b.title, description=b.description, staff_topics=True)
        a.done(title, target=f"forum.board:{b.id}")
    return b.slug


WHOSE = {True: ("public", "members", "players", "team"), False: ("public", "members", "team")}
TAKEN = {"recent", "search", "notices", "settings", "read", "push", "reports", "signs", "api", "t", "p", "u", "latest"}  # the forum's own addresses


def move(request: Any, user: Any, b: Any, zone: str, way: str) -> None:
    """One place up or down among those that move: a game's added ones, all the common ones."""
    db = request.app.state.nest.bindings.get("nest.db")
    first, added = _site(request)["shown"](request).forums.sections(zone)
    order = [x["slug"] for x in (added if zone else first)]
    if b.slug not in order or way not in ("up", "down"):
        raise HTTPException(404)
    i = order.index(b.slug)
    j = i - 1 if way == "up" else i + 1
    if not 0 <= j < len(order):
        return  # the page was old
    there = [forum.board(db, slug) for slug in order]
    places = sorted(x.position for x in there)
    for k in range(1, len(places)):  # each its own
        places[k] = max(places[k], places[k - 1] + 1)
    there[i], there[j] = there[j], there[i]
    with act(request, user, "forum.board_save", f"forum.board:{b.id}", ask_why=False, before=f"order: {i + 1}", after=f"order: {j + 1}", scope=scope_of(zone)):
        for x, at in zip(there, places, strict=True):
            if x.position != at:
                forum.update_board(db, x.id, title=x.title, description=x.description, position=at)
