"""A forum's page as its reader finds it: a game's (/jocuri/<game>/forum/), with the same five sections in every game, and the common
one (/forum/). Each section with how many topics it has, how many are new to one and the latest; those one may not read yet stand
in their place and say whose they are, never what is in them. The questions asked of the database are as many for a
thousand topics as for ten."""

from __future__ import annotations

from collections import Counter
from functools import cached_property
from typing import Any

from nest_auth import place_memo
from nest_forum import reading
from nest_forum.models import Board, Topic
from nest_forum.places import closed
from nest_forum.web import names_for
from nest_proposals import readable
from sqlalchemy import func, select

from nest import translator

from .folk import lasts
from .games import words
from .sections import COMMON, FIVE, sign

TALK, LATEST = 5, 5  # topics in "being discussed now"; how many of a section are looked at for its latest (some may be of one blocked)


class Forums:
    def __init__(self, shown: Any, request: Any, host: Any, levels: Any, db: Any) -> None:
        self._shown, self._request, self._host, self._levels, self._db = shown, request, host, levels, db
        self._user = shown._user

    # --- what there is ------------------------------------------------------------------------------

    @cached_property
    def _all(self) -> dict[int, Board]:
        with self._db.session() as s:
            return {b.id: b for b in s.scalars(select(Board).where(Board.scope.is_(None), Board.archived.is_(False)))}

    @cached_property
    def _by_slug(self) -> dict[str, Board]:
        """The outermost ones."""
        return {b.slug: b for b in self._all.values() if b.parent_id is None}

    @cached_property
    def _top(self) -> dict[int, int]:
        """The outermost board of each; one in a board put away is in none."""
        out = {}
        for i in self._all:
            at, seen = i, {i}
            while (up := self._all[at].parent_id) is not None and up in self._all and up not in seen:
                at = up
                seen.add(up)
            if self._all[at].parent_id is None:
                out[i] = at
        return out

    @cached_property
    def _shut(self) -> frozenset[int]:
        return closed(self._shown._site, self._db, self._user, place_memo(self._request))

    @cached_property
    def _counts(self) -> Counter[int]:
        """The topics of each outermost board, those in its boards too."""
        out: Counter[int] = Counter()
        with self._db.session() as s:
            there = select(Topic.board_id, func.count()).where(Topic.hidden.is_(False), Topic.archived.is_(False)).group_by(Topic.board_id)
            for i, n in s.execute(there):
                if i in self._top:
                    out[self._top[i]] += n
        return out

    @cached_property
    def _new(self) -> Counter[int]:
        if self._user is None or not (ids := reading.new_topics(self._db, self._user.id, without=self._shut)):
            return Counter()
        with self._db.session() as s:
            found = s.scalars(select(Topic.board_id).where(Topic.id.in_(ids)))
            return Counter(self._top[i] for i in found if i in self._top)

    # --- a section ------------------------------------------------------------------------------------

    def _says(self, text: str) -> str:
        """A board's words in the page's language, where the site has them so."""
        return translator(self._request).about("board", text, text)

    def _say(self, text: Any) -> str:
        return self._says(words(text, self._shown._locale))

    def name(self, slug: str) -> str:
        """As its game's menu and page call it: by the title it has now; one with pages of its own by the menu's word."""
        p, b = self._levels.places.get(f"forum:{slug}", {}), self._by_slug.get(slug)
        if b is None or p.get("page"):
            return words(p.get("name") or p.get("menu") or p.get("title", slug), self._shown._locale)
        return self._shown.short(self._says(b.title))

    def _section(self, slug: str, game: str) -> dict[str, Any] | None:
        """One of the table's, or one added; None: nothing of it is said to this reader."""
        at = f"forum:{slug}"
        p, b, may = self._levels.places.get(at, {}), self._by_slug.get(slug), self._shown.may(at)
        page = p.get("page")
        if not page and (b is None or b.owner):  # put away, deleted or not made yet
            return None
        about = self._levels.chosen.of(slug).get("about") or p.get("about", "") if page else b.description
        out = {"slug": slug, "name": self.name(slug), "about": self._say(about), "sign": sign(slug, game), "href": "", "n": 0, "kind": page or "", "fresh": 0,
               "ids": [], "last": None, "state": "open"}  # fmt: skip
        if not may.read and not (page == "propuneri" and readable(self._request, game or "playhub")):
            kind = self._levels.level(at).partition(":")[0]
            return {**out, "state": "players" if kind == "game" else "members"} if p and kind in ("members", "game") else None
        out["href"] = f"/jocuri/{game or 'playhub'}/{page}/" if page else f"{self._shown.base('forum')}/{slug}/"
        if page:
            asked = {"page": page, "game": game or "playhub", "whole": may.read}
            out["n"] = next((n for n in self._shown._site.gather("playhub.counted", asked) if n is not None), 0)
        elif b is not None:
            out["n"] = self._counts[b.id]
        if b is not None and may.read:
            out |= {"fresh": self._new[b.id], "ids": [i for i, top in self._top.items() if top == b.id]}
        return out

    def _later(self, name: str, game: dict[str, Any]) -> dict[str, Any]:
        p = game["later"][name]
        return {"slug": name, "name": words(p["menu"], self._shown._locale), "about": self._say(p.get("about", "")), "sign": FIVE[name], "href": "", "n": 0,
                "kind": p.get("page", ""), "fresh": 0, "ids": [], "last": None, "state": "later"}  # fmt: skip

    def sections(self, game: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Those of the table, in their order (a game's: the five), and those the owner added."""
        def placed(b: Board) -> tuple[int, str]:
            return b.position, b.title

        added = [b.slug for b in sorted(self._by_slug.values(), key=placed) if f"forum:{b.slug}" not in self._levels.places and self._levels.zone(f"forum:{b.slug}") == game]
        if game:
            g = self._levels.games[game]
            first = [self._later(name, g) if name in g["later"] else self._section(f"{game}-{name}", game) for name in FIVE]
            return [x for x in first if x], [x for slug in added if (x := self._section(slug, game))]
        there = [slug for slug in COMMON if f"forum:{slug}" in self._levels.places] + [slug for slug in added if self._levels.row(f"forum:{slug}")]
        there.sort(key=lambda slug: placed(b) if (b := self._by_slug.get(slug)) else (0, ""))
        return [x for slug in there if (x := self._section(slug, ""))], []

    # --- the page -------------------------------------------------------------------------------------------

    def page(self, game: str) -> dict[str, Any]:
        first, added = self.sections(game)
        talk = self._lately([*first, *added])
        return {"sections": first, "added": added, "talk": talk[:TALK], "start": self.start(game), "locked": {x["state"] for x in first} & {"members", "players"}}

    def told(self, game: str) -> tuple[int, str]:
        """How much is written in a game's forum, of what one may read: a number, and of what (its proposals alone, while it is not open)."""
        rows = [x for some in self.sections(game) for x in some]
        return sum(x["n"] for x in rows), "topics" if self._levels.games[game].get("playable") else "proposals"

    def start(self, game: str) -> list[dict[str, str]]:
        """Where one may begin something here: its sections, and its proposals."""
        out = []
        for x in [x for some in self.sections(game) for x in some if x["state"] == "open"]:
            b, may = self._by_slug.get(x["slug"]), self._shown.may(f"forum:{x['slug']}")
            begins = x["kind"] == "propuneri" if x["kind"] else b is not None and not b.locked and (may.judge or not b.staff_topics)
            if may.write and begins:
                out.append({"label": x["name"], "href": f"{x['href']}new"})
        return out

    def latest(self, rows: list[dict[str, Any]]) -> None:
        """The latest topic of each of these sections, put in it."""
        self._lately(rows)

    def shorter(self, title: str) -> str:
        return self._shown.short(title)

    def _lately(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The topics written in last, the newest first; and the latest of each section, put in it (``last``)."""
        folk, found = self._shown.folk(), {}
        with self._db.session() as s:
            for x in rows:
                if x["ids"]:
                    q = select(Topic).where(Topic.board_id.in_(x["ids"]), Topic.hidden.is_(False), Topic.archived.is_(False))
                    found |= {t.id: (t, x) for t in s.scalars(q.order_by(Topic.last_post_at.desc(), Topic.id.desc()).limit(LATEST))}
        by_topic = lasts(self._db, [t for t, _x in found.values()], folk._blocked if folk else set())
        people = folk._people(by for _t, by, _at in by_topic) if folk else self._named({by for _t, by, _at in by_topic if by})
        out = []
        for t, by, at in by_topic:
            x = found[t.id][1]
            one = {"title": t.title, "href": f"{self._shown.base('forum')}/t/{t.id}/{t.slug}", "by": people.get(by), "at": at, "answered": t.posts > 1, "section": x["name"]}
            out.append(one)
            x["last"] = x["last"] or one
        return out

    def _named(self, ids: set[int]) -> dict[int, dict[str, Any]]:
        """For a visitor: the names the posts show, nothing else of anybody."""
        return {i: {"name": u.label, "icon": None, "mine": False} for i, u in names_for(self._request, self._db, None, list(ids)).items()}
