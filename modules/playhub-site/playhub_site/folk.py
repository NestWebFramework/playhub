"""The people of PlayHub as one member finds them: who wrote of late, what is said by the fire, a person's page, the first
words offered to a newcomer. Only what this reader may read, without whom they blocked; no totals, no hour of anybody's
last visit. The questions asked of the database are as many for a thousand messages as for ten."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from functools import cached_property
from typing import Any
from urllib.parse import quote

from nest_auth import icons_of, marks_beside, place_memo, place_team, place_words
from nest_auth.models import User
from nest_chat import service as chat
from nest_chat import view
from nest_chat.models import ChatMessage
from nest_forum import quoting
from nest_forum import service as forum
from nest_forum.models import Board, Post, Topic
from nest_forum.places import closed
from nest_hub import keeping
from nest_hub.rooms import PREFIX
from nest_hub.rooms import words as said_in
from sqlalchemy import func, select

from nest import translator
from nest.host import module_state
from nest.text import clip, smileys, unmarked

from . import seen
from .talks import HERE

FACES, LATE = 6, 3  # who wrote today and yesterday; when nobody did, the last ones
BACK = timedelta(days=14)  # how far those are looked for
LINES, LINE = 4, 300  # of the talk by the fire, on the home page
JOINED = timedelta(minutes=5)  # what one says within them stands under one name
NEW = timedelta(days=7)  # a newcomer
WORDS, TOPICS = 3, 5  # on a person's page
SHORT = 120  # characters of each
MOST = 2**31 - 1  # an account's number, as the databases keep it


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else clip(text, most - 1).rstrip() + "…"


def _line(body: str) -> str:
    """What was said, in one short line."""
    return _cut(unmarked(smileys(" ".join(body.split()))), SHORT)


def _hour(at: datetime) -> str:
    return at.replace(tzinfo=UTC).astimezone(HERE).strftime("%H:%M")


def _utc(day: Any) -> datetime:
    """When a day began here, as the databases keep their times."""
    return datetime.combine(day, time(), HERE).astimezone(UTC).replace(tzinfo=None)


def lasts(db: Any, topics: list[Any], blocked: Any = ()) -> list[tuple[Any, int | None, datetime]]:
    """Each of these topics with who wrote its last post and when, the newest first; none begun or last answered by somebody blocked. The
    last is the last one shown: a topic's own row may still name the writer of one that was hidden."""
    with db.session() as s:
        back = func.row_number().over(partition_by=Post.topic_id, order_by=(Post.created_at.desc(), Post.id.desc())).label("back")
        shown = select(Post.topic_id, Post.author_id, Post.created_at, back).where(Post.topic_id.in_([t.id for t in topics]), Post.hidden.is_(False)).subquery()
        last = {n: (by, at) for n, by, at, _back in s.execute(select(shown).where(shown.c.back == 1))}
    rows = [(t, *last[t.id]) for t in topics if t.id in last and not {t.author_id, last[t.id][0]} & set(blocked)]
    return sorted(rows, key=lambda x: x[2], reverse=True)


class Folk:
    def __init__(self, shown: Any, request: Any, host: Any, levels: Any, db: Any, me: Any) -> None:
        """``shown``: the page's Shown; ``me``: the account that reads it."""
        self._shown, self._request, self._host, self._levels, self._db, self._me = shown, request, host, levels, db, me
        self._site = request.app.state.nest

    # --- what the reader may read --------------------------------------------------------------

    @cached_property
    def _blocked(self) -> set[int]:
        return chat.accounts_blocked(self._db, self._me.id)

    @cached_property
    def _rooms(self) -> dict[str, Any]:
        """The open rooms, by their keys in the chat."""
        rooms = [r for s in keeping.spaces(self._site) for r in s.rooms if r.closed_at is None]
        return {r.key: r for r in rooms if self._shown.may(f"hub:{r.slug}").read}

    @cached_property
    def _shut(self) -> frozenset[int]:
        return closed(self._site, self._db, self._me, place_memo(self._request))

    def _posts(self) -> list[Any]:
        """The conditions of a topic of the forum's own boards, those the reader may read (not the talk under a proposal or a
        problem, which is on its page)."""
        out = [Board.scope.is_(None), Board.archived.is_(False), Board.owner == "", Topic.hidden.is_(False)]
        return [*out, Board.id.not_in(list(self._shut))] if self._shut else out

    @cached_property
    def start(self) -> Any:
        """The first room (Shown.first_room), if the reader may write in it."""
        room = self._shown.first_room()
        return room if room is not None and self._shown.may(f"hub:{room.slug}").write else None

    def _called(self, room: Any) -> str:
        """A room's name where many are named together: its own, or its game's."""
        game = self._levels.zone(f"hub:{room.slug}")
        t = translator(self._request)
        return self._levels.games[game]["title"] if game else said_in(room.title, t.scoped("hub")[0], t.locale)

    def _at(self, room: Any, number: int) -> str:
        """A message where it stands: its room, opened around it."""
        return f"{self._shown.base('hub')}/{room.slug}?around={number}#m-{number}"

    def _people(self, ids: Any) -> dict[int, dict[str, Any]]:
        """These members, by number: those whose account is open and has a name."""
        ids = {i for i in ids if i}
        if not ids:
            return {}
        with self._db.session() as s:
            named = dict(s.execute(select(User.id, User.name).where(User.id.in_(ids), User.active, User.name != "")).all())
        icons = icons_of(self._request, named)
        return {i: {"id": i, "name": n, "icon": icons.get(i), "href": f"/membri/{i}/", "mine": i == self._me.id} for i, n in named.items()}

    # --- a member's home -------------------------------------------------------------------------

    def _wrote(self, since: datetime, most: int) -> list[dict[str, Any]]:
        """Who wrote since then, the last first, each with their last word: where it is, not what it says."""
        left, last = [self._me.id, *self._blocked], func.max(ChatMessage.id)
        told = [ChatMessage.room.in_(list(self._rooms)), ChatMessage.created_at >= since, ChatMessage.user_id.not_in(left), *chat.SHOWN]
        posted = [Post.created_at >= since, Post.author_id.not_in(left), Post.hidden.is_(False), *self._posts()]
        with self._db.session() as s:
            ids = select(last).where(*told).group_by(ChatMessage.user_id).order_by(last.desc()).limit(most)
            said = s.execute(select(ChatMessage.user_id, ChatMessage.id, ChatMessage.room, ChatMessage.created_at).where(ChatMessage.id.in_(ids))).all()
            ids = (select(func.max(Post.id)).join(Topic, Topic.id == Post.topic_id).join(Board, Board.id == Topic.board_id).where(*posted)
                   .group_by(Post.author_id).order_by(func.max(Post.id).desc()).limit(most))  # fmt: skip
            posts = s.execute(select(Post.author_id, Post.id, Post.created_at).where(Post.id.in_(ids))).all()
        out = [{"by": by, "at": at, "where": self._called(self._rooms[key]), "href": self._at(self._rooms[key], i)} for by, i, key, at in said]
        out += [{"by": by, "at": at, "where": "", "href": f"{self._shown.base('forum')}/p/{i}"} for by, i, at in posts]  # ("": the forum)
        out.sort(key=lambda x: x["at"], reverse=True)
        first: dict[int, dict[str, Any]] = {}
        for x in out:
            first.setdefault(x["by"], x)
        return list(first.values())

    def home(self) -> dict[str, Any]:
        now = datetime.now(HERE)
        today, yesterday = _utc(now.date()), _utc(now.date() - timedelta(days=1))
        wrote = self._wrote(yesterday - BACK, FACES + LATE)
        people = self._people(x["by"] for x in wrote)
        wrote = [people[x["by"]] | {**x, "person": x["by"]} for x in wrote if x["by"] in people]
        near = [x for x in wrote if x["at"] >= yesterday][:FACES]
        days = {"today" if x["at"] >= today else "yesterday" for x in near}
        poll = self._shown.poll()
        return {
            "hour": self._part(now),
            "folk": near or wrote[:LATE],
            "days": "both" if len(days) == 2 else next(iter(days), "before"),
            "fire": self._fire(),
            "topics": self._topics(),
            "poll": poll if poll and poll["topic"].author_id not in self._blocked else None,
            "meeting": self._host.lookup("meetings.next", self._request),
        }

    def _part(self, now: datetime) -> str:
        return "morning" if 5 <= now.hour < 11 else "day" if 11 <= now.hour < 18 else "evening"

    def _here(self, room: Any) -> set[int]:
        """Who is in a room now, as the hub says (``hub.here``), or else those whose page of it this worker holds; never one
        who does not want it said."""
        found = self._host.lookup("hub.here", room.slug)
        if found is None:
            found = {p.user_id for p in list(module_state(self._request, "hub")["live"].pages) if p.room == room.slug}
        found = {i for i in found if i} - {self._me.id} - self._blocked
        return found - seen.hidden(self._db, found)

    def _fire(self) -> dict[str, Any] | None:
        """The first common room: who is in it, its last lines, whether somebody waits for an answer."""
        room = self.start
        if room is None:
            return None
        said = view.lines(self._db, chat.history(self._db, room.key, limit=LINES, user_id=self._me.id), user_id=self._me.id,
                          limits=self._host.lookup("chat.limits", None) or chat.Limits(), write=False)  # fmt: skip
        number = lambda speaker: int(speaker[1:]) if speaker[:1] == "u" and speaker[1:].isdigit() else 0  # noqa: E731
        here = self._here(room)
        spoke = {number(m["speaker"]) for m in said} | {number((m["quote"] or {}).get("speaker") or "") for m in said}
        people = self._people(here | spoke)
        # an account closed since: named as the rooms name it, not by a name it gave up, and without a page
        gone = self._shown.names([i for i in spoke if i and i not in people])
        icons = icons_of(self._request, gone) if gone else {}
        known = lambda i, name: people.get(i) or {"name": gone.get(i, name), "icon": icons.get(i), "href": "", "mine": False}  # noqa: E731
        fresh, groups = datetime.now(UTC).replace(tzinfo=None) - NEW, []
        for m in said:
            at, who, quote_ = datetime.fromisoformat(m["at"].removesuffix("Z")), number(m["speaker"]), m["quote"]
            if quote_ and quote_["state"] == view.THERE:
                quote_ = {**quote_, **known(number(quote_["speaker"]), quote_["name"]), "text": unmarked(smileys(quote_["text"]))}
            line = {"href": self._at(room, m["id"]), "text": _cut(unmarked(smileys(m["body"])), LINE), "quote": quote_, "signs": m["signs"]}
            if groups and groups[-1]["speaker"] == m["speaker"] and at - groups[-1]["last"] <= JOINED and not m["first"]:
                groups[-1] |= {"last": at, "lines": [*groups[-1]["lines"], line]}
                continue
            groups.append({**known(who, m["name"]), "speaker": m["speaker"], "hour": _hour(at), "at": at, "last": at, "first": m["first"] and at > fresh, "lines": [line]})
        last = groups[-1] if groups else None
        there = sorted((people[i] for i in here if i in people), key=lambda x: x["name"].casefold())
        asks = last is not None and not there and not last["mine"] and last["lines"][-1]["text"].rstrip(" !").endswith("?")
        return {
            "title": self._called(room), "href": f"{self._shown.base('hub')}/{room.slug}", "here": there, "groups": groups,
            "last": last["last"] if last else None, "last_hour": _hour(last["last"]) if last else "", "asks": last if asks else None,
        }  # fmt: skip

    def _topics(self, most: int = 3) -> list[dict[str, Any]]:
        """The topics with the newest answers, none begun or last answered by somebody the reader blocked."""
        found = forum.latest_topics(self._db, 20, without=self._shut)
        boards = {t.id: b for t, b in found}
        rows = lasts(self._db, [t for t, _b in found], self._blocked)[:most]
        people = self._people(by for _t, by, _at in rows)
        return [self._topic(t, boards[t.id]) | {"by": people.get(by), "at": at} for t, by, at in rows]

    def _topic(self, t: Any, b: Any) -> dict[str, Any]:
        return {"title": t.title, "href": f"{self._shown.base('forum')}/t/{t.id}/{t.slug}", "board": self._shown.short(b.title), "answers": max(0, t.posts - 1),
                "colour": self._shown.game_of(b) or "playhub", "at": t.created_at}  # fmt: skip

    # --- a person's page ---------------------------------------------------------------------------

    def person(self, number: int, most: int = WORDS) -> dict[str, Any] | None:
        """What a member's page says of them to this reader; None: no such page (nobody has the number, the account is closed or has
        no name, or the reader blocked them: which of these is not said). One who was blocked sees the other's as before."""
        if number > MOST or number in self._blocked or not (found := self._people([number])):
            return None
        with self._db.session() as s:
            since = s.scalar(select(User.created_at).where(User.id == number))
        mine = number == self._me.id
        return {
            **found[number], "since": since.replace(tzinfo=UTC).astimezone(HERE).date(), "roles": self._roles(number),
            "games": marks_beside(self._site, [number]).get(number, []), "words": self._words(number, most), "topics": self._begun(number),
            "write": None if mine else self._host.lookup("people.write", number),
        }  # fmt: skip

    def _roles(self, number: int) -> list[dict[str, str]]:
        """The teams one is of: PlayHub's, or some games'."""
        locale, out = translator(self._request).locale, []
        for zone in ("", *self._levels.games):
            place = next((at for at, p in self._levels.places.items() if p["game"] == zone), None)
            if place is not None and number in (place_team(self._site, place) or ()):
                out.append({"colour": zone or "playhub", "label": place_words(self._levels.label(f"team:{zone}" if zone else "team"), locale)})
                if not zone:
                    break
        return out

    def _words(self, number: int, most: int) -> list[dict[str, Any]]:
        """Their last words where this reader may read them, with their day."""
        said = select(ChatMessage).where(ChatMessage.user_id == number, ChatMessage.room.in_(list(self._rooms)), *chat.SHOWN)
        posts = (select(Post, Board).join(Topic, Topic.id == Post.topic_id).join(Board, Board.id == Topic.board_id)
                 .where(Post.author_id == number, Post.hidden.is_(False), *self._posts()))  # fmt: skip
        with self._db.session() as s:
            said = s.scalars(said.order_by(ChatMessage.id.desc()).limit(most)).all()
            posts = s.execute(posts.order_by(Post.id.desc()).limit(most)).all()
        out = [{"text": _line(m.body), "where": self._called(self._rooms[m.room]), "board": "", "href": self._at(self._rooms[m.room], m.id), "at": m.created_at}
               for m in said]  # fmt: skip
        out += [{"text": smileys(quoting.first_words(p, SHORT, marks=True)), "where": "", "board": self._shown.short(b.title), "href": f"{self._shown.base('forum')}/p/{p.id}",
                 "at": p.created_at} for p, b in posts]  # fmt: skip
        return sorted((x for x in out if x["text"]), key=lambda x: x["at"], reverse=True)[:most]

    def _begun(self, number: int) -> list[dict[str, Any]]:
        begun = select(Topic, Board).join(Board, Board.id == Topic.board_id).where(Topic.author_id == number, *self._posts())
        with self._db.session() as s:
            rows = s.execute(begun.order_by(Topic.created_at.desc(), Topic.id.desc()).limit(TOPICS)).all()
        return [self._topic(t, b) for t, b in rows]

    # --- a newcomer --------------------------------------------------------------------------------

    def welcome(self, room: Any) -> dict[str, Any] | None:
        """Beside the writing box of the first room, for one who came in these days and has said nothing yet: a few beginnings, each a
        link that puts its words in the box (``?say=``). Nothing is sent by it."""
        start = self.start
        if start is None or not isinstance(room, dict) or room.get("slug") != start.slug or self._shown.may(f"hub:{start.slug}").held is not None:
            return None
        with self._db.session() as s:
            since = s.scalar(select(User.created_at).where(User.id == self._me.id))
            if since is None or since < datetime.now(UTC).replace(tzinfo=None) - NEW:
                return None
            if s.scalar(select(ChatMessage.id).where(ChatMessage.user_id == self._me.id, ChatMessage.room.startswith(PREFIX)).limit(1)):
                return None
        _ = translator(self._request).scoped("playhub-site")[0]
        hello = _({"morning": "Good morning", "day": "Good day", "evening": "Good evening"}[self._part(datetime.now(HERE))])
        words = [_("{hello}! Where do I begin?", hello=hello), _("{hello}, I am {name}", hello=hello, name=self._me.name), _("I have a question")]
        base = f"{self._shown.base('hub')}/{start.slug}?say="
        return {"name": self._me.name, "hello": hello, "words": [{"text": w, "href": base + quote(w, safe="")} for w in words]}
