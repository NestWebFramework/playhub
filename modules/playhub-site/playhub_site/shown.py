"""What every template knows of PlayHub (``playhub``): the games, the zone one is in and its menu, the news, the latest
talk, the poll under way. All of it only as far as the reader may read (levels.py)."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any
from urllib.parse import urlsplit

from nest_auth import current_user, icons_of, known_as, place_access, place_memo, place_shown
from nest_content import service as content
from nest_content import translated
from nest_forum import community, judging
from nest_forum import service as forum
from nest_forum.models import Board
from nest_forum.places import closed
from nest_hub import keeping
from nest_hub.lines import face
from nest_messages import pairs
from nest_proposals import of_release, readable
from nest_vouch import identities
from sqlalchemy import select

from nest import translator
from nest.host import module_state

from . import bell, marks, promised, seen
from .folk import Folk
from .forums import Forums
from .games import Worlds, words
from .levels import Levels, holds

NEWS_PAGE = 10  # on a page of the news
TEAM_NEWS = 200  # the most of the team's own news looked through


def responsible(host: Any) -> str:
    """Who answers for the site, by the server's settings; "" while they do not say."""
    return " ".join(str(host.settings.get("responsible") or "").split())[:200]


class Shown:
    def __init__(self, request: Any, host: Any, games: list[dict[str, Any]], worlds: Worlds, levels: Levels) -> None:
        self._request, self._host, self._games, self._worlds, self._levels = request, host, games, worlds, levels
        self._db, self._site = host.bound("nest.db"), request.app.state.nest

    @property
    def _locale(self) -> str:
        return translator(self._request).locale

    @property
    def _user(self) -> Any:
        return current_user(self._request)

    def base(self, module: str) -> str:
        return self._site.module_url(module).rstrip("/")

    def unread(self) -> int:
        """How many private messages wait for the one signed in."""
        return pairs.unread(self._db, self._user.id) if self._user else 0

    def bell(self) -> int:
        """How many things are new at the bell for the one signed in."""
        return bell.count(self._request, self._user) if self._user else 0

    def mute_hours(self) -> list[int]:
        """For how long the one who asks may keep somebody from writing everywhere, as the forum offers it."""
        return judging.choices(self._request, self._user) if self._user else []

    # --- the games ---------------------------------------------------------------------------

    @property
    def games(self) -> list[dict[str, Any]]:
        return [self._game(g) for g in self._games]

    def game(self, slug: str) -> dict[str, Any] | None:
        return next((self._game(g) for g in self._games if g["slug"] == slug), None)

    def _game(self, g: dict[str, Any]) -> dict[str, Any]:
        world = g.get("world")
        return {
            **g,
            "short": words(g["short"], self._locale),
            "text": words(g["text"], self._locale),
            "world": world,
            "open": self._worlds.open.get(g["slug"]) if world else None,
        }

    def colour(self, *texts: Any) -> str:
        """The game something is about, by its title in a text's words. "playhub" when none is."""
        said = " ".join(str(t or "") for t in texts).casefold()
        return next((g["slug"] for g in self._games if g["title"].casefold() in said), "playhub")

    # --- the places --------------------------------------------------------------------------

    def may(self, place: str) -> Any:
        """What the reader may do there, asked once a request."""
        return place_access(self._site, self._user, place, place_memo(self._request))

    def readers(self, place: str) -> Any:
        """Who reads it, for auth/place.html."""
        return place_shown(self._request, self.may(place))

    def _open_boards(self) -> dict[str, Board]:
        """The forum's own boards the reader may read, by slug (those of games.yml and any the team made)."""
        memo, key = place_memo(self._request), ("playhub.boards", getattr(self._user, "id", None))
        if key not in memo:
            with self._db.session() as s:
                rows = s.scalars(
                    select(Board)
                    .where(Board.scope.is_(None), Board.parent_id.is_(None), Board.archived.is_(False))
                    .order_by(Board.position, Board.title)
                ).all()
            memo[key] = {b.slug: b for b in rows if self.may(f"forum:{b.slug}").read}
        return memo[key]

    def _of(self, b: Board) -> str:
        """The game an outermost board is of; "" for a common one."""
        return self._levels.zone(f"forum:{b.slug}")

    @property
    def forums(self) -> Forums:
        """The forum's pages: each game's and the common one (forums.py)."""
        memo, key = place_memo(self._request), ("playhub.forums", getattr(self._user, "id", None))
        if key not in memo:
            memo[key] = Forums(self, self._request, self._host, self._levels, self._db)
        return memo[key]

    def short(self, title: str) -> str:
        """A board's name where its game is said already: without it at its end."""
        head, sep, tail = str(title).rpartition(" · ")
        return head if sep and tail in {g["title"] for g in self._games} else title

    def zone(self, game: Any = None, room: Any = None, board: Any = None, trail: Any = None, entry: Any = None, shelf: Any = None) -> Any:
        """The game's zone a page is in, with its menu; none on the common pages. Only what the page was given is looked at,
        never its address: a page that is not there has no zone, and so tells nothing."""
        slug = ""
        if isinstance(game, str):
            slug = game
        elif isinstance(room, dict):
            slug = self._levels.zone(f"hub:{room.get('slug')}")
        elif board is not None and not getattr(board, "scope", None):
            slug = self._levels.zone(f"forum:{(list(trail or ()) or [board])[0].slug}")
        elif shelf is not None:  # its proposals
            slug = str(getattr(shelf, "key", ""))
        elif entry is not None:
            slug = str((getattr(entry, "fields", None) or {}).get("joc") or "")
        g = self.game(slug)
        if g is None:
            return None
        here = self._request.url.path
        inside = (list(trail or ()) or [board])[0].slug if board is not None else ""
        whole = {"label": translator(self._request).scoped("playhub-site")[0]("Forum"), "href": f"/jocuri/{slug}/forum/", "here": here.endswith(f"/jocuri/{slug}/forum/")}
        menu = [{"label": "", "href": f"/jocuri/{slug}/noutati/", "here": here.endswith("/noutati/") or entry is not None}]
        for at, p in self._levels.places.items():
            if p["game"] != slug or not p.get("menu"):
                continue
            kind, _, name = at.partition(":")
            if p.get("page"):
                found, now = self.may(at).read, f"/jocuri/{slug}/{p['page']}/" in f"{here}/"
                found = found or (p["page"] == "propuneri" and readable(self._request, slug))  # a document anyone may read
            elif p.get("covers") == "rooms":
                there = [r.slug for r in self.rooms(slug) if self.may(f"hub:{r.slug}").read]
                found, name = bool(there), there[0] if there else name
                now = isinstance(room, dict) and self._levels.row(f"hub:{room.get('slug')}").get("menu", p["menu"]) == p["menu"]
            elif kind == "hub":
                found, now = self.may(at).read, isinstance(room, dict) and room.get("slug") == name
            else:
                found, now = name in self._open_boards(), inside == name
            if found:
                href = f"/jocuri/{slug}/{p['page']}/" if p.get("page") else f"{self.base('hub')}/{name}" if kind == "hub" else f"{self.base('forum')}/{name}/"
                label = words(p["menu"], self._locale) if kind == "hub" else self.forums.name(name)
                menu.append({"label": label, "href": href, "here": now})
            if p.get("covers") == "rooms":  # after its rooms, before its sections
                menu.append(whole)
        whole["here"] = whole["here"] or (bool(inside) and not any(m["here"] for m in menu))  # one the owner added
        return {**g, "menu": menu, "home": here.endswith(f"/jocuri/{slug}/")}

    def rooms(self, slug: str) -> list[Any]:
        """The open rooms of a game ("": the common ones), in their order, whoever reads them."""
        return [r for s in keeping.spaces(self._site) if self._levels.zone_of(s.key) == slug for r in s.rooms if r.closed_at is None]

    def pages(self, slug: str) -> list[dict[str, Any]]:
        """The boards of a game that are shown on pages of their own (its proposals, its problems), those the reader may open;
        "playhub": the common ones, which are in no game's menu."""
        if slug == "playhub":
            own = [(at, p["page"], p["menu"]) for at, p in self._levels.places.items() if not p["game"] and p.get("page")]
            return [{"label": words(menu, self._locale), "href": f"/jocuri/{slug}/{page}/", "here": False} for at, page, menu in own
                    if self.may(at).read or (page == "propuneri" and readable(self._request, slug))]  # fmt: skip
        paged = {f"/jocuri/{slug}/{p['page']}/" for p in self._levels.places.values() if p["game"] == slug and p.get("page")}
        zone = self.zone(slug)
        return [m for m in zone["menu"] if m["href"] in paged] if zone else []

    def lacks(self, slug: str = "") -> list[str]:
        """The games one can play whose players' places this member does not see (one of them, or all): their titles."""
        user = self._user
        if user is None or user.can("hub.team"):
            return []
        return [
            g["title"] for g in self._games
            if g.get("playable") and slug in ("", g["slug"]) and not self._levels.sees(user, f"game:{g['slug']}", place_memo(self._request))
        ]  # fmt: skip

    def answers(self, entry: Any) -> str:
        """Who answers for the site, for the end of the privacy page; "" on any other."""
        return responsible(self._host) if getattr(entry, "path", "").endswith("/confidentialitate/") else ""

    def reported(self, post_id: int) -> bool:
        """Whether the team may read what a post of the forum was before it was corrected (forum/history.html of the look)."""
        return promised.reported(self._db, post_id)

    # --- the news ----------------------------------------------------------------------------

    def _releases(self) -> Any:
        return self._host.lookup("releases.of", self._locale)

    def _entries(self) -> list[Any]:
        registry = self._host.host_of("content").state["types"]
        rows, _total = content.listing(self._db, types=["noutate"], per_page=TEAM_NEWS)
        return translated.show_entries(self._db, registry, rows, self._locale)

    def news(self, slug: str | None = None, start: int = 0, most: int = 4) -> tuple[list[dict[str, Any]], int]:
        """The releases and the team's own news in one list, the newest first: of a game, or of all the site; how many."""
        titles = {g["title"].casefold(): g["slug"] for g in self._games}
        out = []
        found = self._releases()
        for r in found.all() if found else ():
            game = titles.get(r.name.casefold(), "playhub")
            here = f"/jocuri/{game}/noutati/#{r.anchor}" if game != "playhub" else f"/noutati/#{r.anchor}"
            out.append(
                {
                    "game": game, "title": r.title, "version": f"{r.name} {r.version}", "number": r.version, "day": r.date, "text": r.paragraphs,
                    "url": r.url, "href": here, "anchor": r.anchor, "pictures": r.pictures, "at": (r.date, time.max),
                }
            )  # fmt: skip
        for e in self._entries():
            game = (e.fields or {}).get("joc") or "playhub"
            when = e.published_at or datetime.min
            url = (e.fields or {}).get("adresa") or e.path
            out.append(
                {
                    "game": game, "title": e.title, "version": "", "day": when, "text": [e.excerpt] if e.excerpt else [],
                    "url": url, "href": url, "anchor": f"n-{e.id}", "pictures": (), "at": (when.date(), when.time()),
                }
            )  # fmt: skip
        if slug is not None:
            out = [x for x in out if x["game"] == slug]
        out.sort(key=lambda x: x["at"], reverse=True)
        return out[start : start + most], len(out)

    def release(self, slug: str, version: str) -> str:
        """Where the news of a version of a game stands; "" when it is not told of."""
        rows, _total = self.news(None if slug == "playhub" else slug, 0, 10**6)
        at = next((i for i, x in enumerate(rows) if x["game"] == slug and x.get("number") == version), None)
        if at is None:
            return ""
        page = at // NEWS_PAGE + 1
        return ("/noutati/" if slug == "playhub" else f"/jocuri/{slug}/noutati/") + (f"?page={page}" if page > 1 else "") + f"#{rows[at]['anchor']}"

    def brought(self, rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        """The proposals the versions among these news brought, as far as the reader may open them, by the news' anchor:
        {"title", "href", "name", "icon"} each (the icon and the name are of the one who proposed it, if it was a member)."""
        found = {n["anchor"]: of_release(self._request, n["game"], n["number"]) for n in rows if n.get("number")}
        icons = icons_of(self._request, {p["by"] for asked in found.values() for p in asked if p["by"]})
        return {at: [{**p, "icon": icons.get(p["by"])} for p in asked] for at, asked in found.items() if asked}

    # --- the talk ----------------------------------------------------------------------------

    def talk(self, n: int = 4, slug: str | None = None) -> list[dict[str, Any]]:
        """The last words, of the open rooms and of the forum, as far as the reader may read them; of a game, or of all (then a
        room's name comes after its game's)."""
        out = [
            {"title": m["title"] if slug else m["called"], "text": f"{m['name']}: {m['text']}", "href": m["href"], "colour": m["colour"], "at": _naive(m["at"])}
            for m in self._host.lookup("hub.latest", self._request) or []
            if not m["closed"] and (slug is None or self._levels.zone(f"hub:{m['slug']}") == slug)
        ]
        base, shut = self.base("forum"), closed(self._site, self._db, self._user, place_memo(self._request))
        for t, b in forum.latest_topics(self._db, n, group=slug, without=shut):
            game = self.game_of(b)
            out.append(
                {
                    "title": t.title,
                    "text": self.short(b.title) if slug or not game else b.title,
                    "href": f"{base}/t/{t.id}/{t.slug}?last=1",
                    "colour": game or "playhub",
                    "at": t.last_post_at,
                }
            )
        return sorted(out, key=lambda x: x["at"], reverse=True)[:n]

    def game_of(self, b: Board) -> str:
        trail = forum.trail(self._db, b) if b.parent_id is not None else []
        return self._of(trail[0] if trail else b)

    def poll(self, slug: str = "") -> dict[str, Any] | None:
        """The newest poll one may still vote in, of a game's boards ("": of the common ones), as the forum gives it, with
        ``may_vote`` and its ``colour``."""
        user = self._user
        boards = {b.id: b for b in self._open_boards().values() if self._of(b) == slug}
        found = community.open_polls(self._db, list(boards), 1, user.id if user else None)
        if not found:
            return None
        may = self.may(f"forum:{boards[found[0]['board'].id].slug}")
        return {**found[0], "colour": slug or "playhub", "may_vote": user is not None and may.write and may.held is None}

    def share(self, board: Any, trail: Any, topic: Any) -> str:
        """Where a poll is sent to be talked about: the first room its game's players write in (the common ones': the members),
        with its address in the writing box; "" when there is none, one may not write there, or some who read there could not
        open it."""
        place = f"forum:{(list(trail or ()) or [board])[0].slug}"
        theirs = [r for r in self.rooms(self._levels.zone(place)) if r.audience == "space" and self._levels.members_write(f"hub:{r.slug}")]
        if not theirs:
            return ""
        room = f"hub:{theirs[0].slug}"
        may = self.may(room)
        if self._user is None or not may.write or may.held is not None or not holds(self._levels.level(place), self._levels.level(room)):
            return ""
        site = module_state(self._request, "playhub-site")["address"]
        return f"{self.base('hub')}/{room.partition(':')[2]}?say={site}{self.base('forum')}/t/{topic.id}/"

    # --- people ------------------------------------------------------------------------------

    def letter(self, name: str) -> str:
        """What stands for a person without an icon, as in the rooms."""
        return face(name, "")["letter"]

    def icon(self) -> dict[str, str] | None:
        """The reader's own icon."""
        user = self._user
        return icons_of(self._request, [user.id]).get(user.id) if user else None

    def names(self, ids: list[int]) -> dict[int, str]:
        found = known_as(self._site, self._db, [i for i in set(ids) if i])
        return {i: u.name or "?" for i, u in found.items()}  # never an email

    def folk(self) -> Folk | None:
        """The people here, as the one signed in finds them (folk.py); None: a visitor."""
        user = self._user
        return Folk(self, self._request, self._host, self._levels, self._db, user) if user else None

    def welcome(self, room: Any) -> dict[str, Any] | None:
        """The first words offered to a newcomer, in the first room alone (playhub-site/_welcome.html)."""
        folk = self.folk()
        return folk.welcome(room) if folk else None

    def first_room(self) -> Any:
        """The room one comes into first: the first common one the members write in."""
        return next((r for r in self.rooms("") if r.audience == "space" and self._levels.members_write(f"hub:{r.slug}")), None)

    @property
    def start(self) -> str:
        """Where a newcomer goes once they have a name."""
        room = self.first_room()
        return f"{self.base('hub')}/{room.slug if room else ''}"

    @property
    def may_hide(self) -> bool:
        """Whether the rooms ask who does not want to be shown there (the hub that answers ``hub.here`` does): else the choice would
        promise what is not so, and one's own page does not offer it."""
        return self._site.answered("hub.here")

    def shown_here(self) -> bool:
        """Whether the others see that the reader is here."""
        user = self._user
        return user is not None and not seen.hidden(self._db, [user.id])

    def linked(self) -> list[Any]:
        user = self._user
        return identities(self._db, user.id) if user else []

    def own_marks(self) -> list[dict[str, Any]]:
        """The games one plays, and whether each shows beside one's name."""
        user = self._user
        if user is None:
            return []
        chosen = marks.chosen(self._db, [user.id]).get(user.id, set())
        return [{**self.game(slug), "on": slug in chosen} for slug in self._levels.played(user.id)]


def poll_card(db: Any, levels: Levels, address: str, ask: dict[str, Any]) -> dict[str, str] | None:
    """hub.card: a poll of the forum's, its address written in a room, when all who read the room may open it."""
    parts = urlsplit(str(ask.get("url") or ""))
    words_ = [w for w in parts.path.split("/") if w]
    words_ = words_[1:] if words_[:1] == ["en"] else words_
    if f"{parts.scheme}://{parts.netloc}" != address or words_[:2] != ["forum", "t"] or len(words_) < 3 or not words_[2].isdecimal():
        return None
    number = int(words_[2]) if len(words_[2]) < 10 else 0
    t = forum.topic(db, number)
    b = forum.board_by_id(db, t.board_id) if t is not None and not t.hidden else None
    said = community.poll(db, number, None) if b is not None and b.scope is None else None
    if said is None:
        return None
    top = (forum.trail(db, b) or [b])[0] if b.parent_id is not None else b
    if not holds(levels.level(f"forum:{top.slug}"), levels.level(f"hub:{ask.get('room')}")):
        return None
    note = "Sondaj încheiat" if said["closed"] else "Sondaj · Votează"
    return {"title": said["question"], "note": note, "colour": levels.zone(f"forum:{top.slug}") or "playhub"}


def _naive(at: str) -> datetime:
    """A message's time as the databases keep theirs: UTC, without saying so."""
    return datetime.fromisoformat(at.replace("Z", "+00:00")).replace(tzinfo=None)
