"""One page for what members reported in the rooms and on the forum, each helper with their own places: what waits, one
with the messages around it, what is decided, and passing it to somebody above.

A place is judged as levels.py says (place.access). What concerns the helper themselves, or somebody above them, is not
shown to them: it waits for those above. The acts are the rooms' and the forum's own, with their log and auth's rules
(judge_by_rank, stop_most_days)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import Any

from fastapi import HTTPException
from nest_auth import act, check_anothers, known_as, may_judge, place_access, place_memo, stop_choices, users_by_ids
from nest_auth.audit import ActRefused
from nest_chat import judge_message, lift_mute, mute_author
from nest_chat import service as chat
from nest_forum import community, finding, judging, moderation, talk
from nest_forum import service as forum
from nest_forum.places import name_of

from nest import admin_url, translator

from . import people, roles
from .roles import COMMON, scope_of, zone_of

ROOM, BOARD = "room", "forum"
HUB = "hub."


@dataclass
class Report:
    kind: str
    id: int
    place: str  # hub:<slug> | forum:<slug>
    where: str  # its name
    zone: str  # the game's slug; "" for a common place
    scope: str  # where the word of the one who asks holds
    author: int | None
    said: Any  # the chat's message, or the forum's post
    count: int
    first: datetime
    reasons: list[str] = field(default_factory=list)
    passed: Any = None  # people.Raised
    # a message of the rooms corrected or deleted since (nest_chat.service.reports): the words that were reported, where they are others
    # than now, the first wording, whether its writer deleted it, and which wording this is
    words: list[str] = field(default_factory=list)
    first_words: str = ""
    gone: bool = False
    wording: str = ""

    @property
    def whole(self) -> bool:
        """Whether it is what a proposal opens with: hidden, the proposal goes with it."""
        return getattr(self.said, "part", "") == talk.OPENING


def _nest(request: Any) -> tuple[Any, Any]:
    nest = request.app.state.nest
    return nest, nest.bindings.get("nest.db")


def _levels(nest: Any) -> Any:
    return nest.module_state["playhub-site"]["levels"]


def rooms(nest: Any) -> dict[str, Any]:
    """The rooms by slug (the hub's), for their names."""
    return {r.slug: r for s in nest.module_state["hub"]["spaces"] for r in s.rooms}


def _title(room: Any, locale: str) -> str:
    return room.title.get(locale) or next(iter(room.title.values())) if isinstance(room.title, dict) else room.title


def judges(user: Any) -> bool:
    """Whether they answer reports anywhere."""
    return user is not None and user.can_anywhere("chat.moderate", "forum.moderate")


def waiting(request: Any, user: Any) -> list[Report]:
    """What waits for this helper, the oldest first."""
    if not judges(user):
        return []
    kept = getattr(request.state, "team_reports", None)
    if kept is not None and kept[0] == user.id:
        return kept[1]
    nest, db = _nest(request)
    memo, levels, locale = place_memo(request), _levels(nest), translator(request).locale
    named, passed = rooms(nest), people.raised(db)
    found: list[Report] = []
    for r in chat.reports(db):
        room = str(r["message"]["room"])
        if room.startswith(HUB):
            slug = room.removeprefix(HUB)
            title = _title(named[slug], locale) if slug in named else slug
            first = r["first_words"] if r["first_words"] not in (r["message"]["body"], *r["words"]) else ""
            found.append(Report(ROOM, r["message"]["id"], f"hub:{slug}", title, "", "", r["user_id"], None, r["count"], r["first"], r["reasons"][::-1],  # as they came
                                words=r["words"], first_words=first, gone=r["gone"], wording=r["wording"]))  # fmt: skip
    for r in moderation.open_reports(db):
        if r["board"].scope is None:
            found.append(Report(BOARD, r["post"].id, name_of(db, r["board"]), r["board"].title, "", "", r["post"].author_id,
                                r["post"], r["count"], r["first"], r["reasons"]))  # fmt: skip
    for kind in (ROOM, BOARD):  # what was decided on another road needs nobody above any more
        now = {r.id for r in found if r.kind == kind}
        people.settled(db, kind, [item for k, item in passed if k == kind and item not in now])
    out = []
    for r in found:
        may = place_access(nest, user, r.place, memo)
        if may is None or not may.judge or r.author == user.id and not user.has("admin"):
            continue
        r.zone, r.scope, r.passed = levels.zone(r.place), may.scope, passed.get((r.kind, r.id))
        if r.passed is not None and roles.rank(user, scope_of(r.zone)) < r.passed.level:
            continue
        if may_judge(request, user, r.author, r.scope):
            out.append(r)
    out.sort(key=lambda r: r.first)
    request.state.team_reports = (user.id, out)
    return out


def private(request: Any, user: Any) -> dict[str, Any] | None:
    """The private messages somebody reported, judged on the messages' own page: where, and how many wait there. None for whoever does
    not judge them (they are no game's: a role held in one does not open them)."""
    if user is None or not user.can("messages.judge"):
        return None
    told = request.app.state.nest.gather("admin.waiting", request)
    return {"href": admin_url(request, "messages") + "/", "count": sum((x or {}).get("messages") or 0 for x in told)}


def one(request: Any, user: Any, kind: str, item: int) -> Report:
    """One of them; 404 for any other, whatever the reason."""
    found = next((r for r in waiting(request, user) if (r.kind, r.id) == (kind, item)), None)
    if found is None:
        raise HTTPException(404)
    if found.said is None:
        found.said = chat.reported(_nest(request)[1], item)
        if found.said is None:
            raise HTTPException(404)
    return found


def looks_after(request: Any, user: Any, kind: str, item: int) -> bool:
    """Whether a message is written where this helper answers reports, reported or not."""
    nest, db = _nest(request)
    if not 0 < item < 2**31:
        return False
    if kind == ROOM:
        place = (chat.room_of(db, item) or "").replace(HUB, "hub:", 1)
    else:
        post = forum.post(db, item) if kind == BOARD else None
        topic = forum.topic(db, post.topic_id) if post is not None else None
        board = forum.board_by_id(db, topic.board_id) if topic is not None else None
        place = name_of(db, board) if board is not None else ""
    may = place_access(nest, user, place, place_memo(request)) if place else None
    return may is not None and may.judge


def around(request: Any, r: Report) -> list[dict[str, Any]]:
    """The message with those before and after it, as the page shows them."""
    nest, db = _nest(request)
    if r.kind == ROOM:
        before, after = chat.around(db, r.said, 2)
        rows = [(m.id, m.user_id, m.name, m.body, m.created_at, m.hidden) for m in [*before, r.said, *after]]
    else:
        before, after = judging.around(db, r.said, 1)
        rows = [(p.id, p.author_id, "", finding.plain(p.body), p.created_at, p.hidden) for p in [*before, r.said, *after]]
    called = known_as(nest, db, [uid for _i, uid, *_ in rows if uid])
    return [
        {"id": uid, "name": (called[uid].name if uid in called else name) or "?", "text": text, "at": at, "hidden": hidden, "bad": number == r.id}
        for number, uid, name, text, at, hidden in rows
    ]


def first_words(request: Any, user: Any) -> list[dict[str, Any]]:
    """The first messages of these seven days that nobody answered yet, in the open rooms this helper looks after, the oldest first:
    a newcomer is not left to talk alone. Reckoned each time from the rooms, kept nowhere."""
    nest, db = _nest(request)
    memo, levels = place_memo(request), _levels(nest)
    theirs = {}
    for slug, room in rooms(nest).items():
        may = place_access(nest, user, f"hub:{slug}", memo) if room.closed_at is None else None
        if may is not None and may.judge and levels.members_write(f"hub:{slug}"):
            theirs[room.key] = room
    said = [(int(m["speaker"][1:]), m) for m in chat.first_unanswered(db, list(theirs), days=7, most=20) if m["speaker"][:1] == "u" and m["speaker"][1:].isdigit()]
    called, base, out = known_as(nest, db, [uid for uid, _m in said]), nest.module_url("hub").rstrip("/"), []
    for uid, m in said:
        room = theirs[m["room"]]
        if uid == user.id:
            continue
        out.append({
            "id": uid, "name": (called[uid].name if uid in called else m["name"]) or "?", "text": m["body"], "at": datetime.fromisoformat(m["at"].removesuffix("Z")),
            "where": _title(room, translator(request).locale), "zone": levels.zone(f"hub:{room.slug}"), "href": f"{base}/{room.slug}?around={m['id']}#m-{m['id']}",
        })  # fmt: skip
    return out


def hours(request: Any, user: Any, scope: str) -> list[int]:
    """For how long this helper may stop somebody there."""
    offered = request.app.state.nest.lookup("chat.mute_hours", None) or []
    return [h for h in stop_choices(request, user, offered, scope) if h in judging.choices(request, user, scope)]


def decide(request: Any, user: Any, r: Report, what: str, for_hours: int, why: str) -> None:
    """``what``: nothing | hide | stop (hide, and keep them from writing). The stop comes first: refused, nothing is done."""
    db, hide = _nest(request)[1], what != "nothing"
    if what == "stop":
        if r.kind == ROOM:
            mute_author(request, db, r.id, for_hours, user, why, scope=r.scope)
        else:
            judging.stop_member(request, db, user, r.author, for_hours, why, scope=r.scope, written=r.said.created_at)
    if r.kind == ROOM:
        judge_message(request, db, r.said, hide, user, reason=why, scope=r.scope)
    elif hide and r.whole:  # (its page shows it again: the same act, undone)
        with act(request, user, "forum.topic_hide", f"forum.topic:{r.said.topic_id}", account=r.author, judges=True, reason=why, scope=r.scope):
            talk.hide(request.app.state.nest, r.said.topic_id)
            moderation.resolve(db, r.id)
    else:
        judging.judge_post(request, db, r.said, user, True if hide else None, {"why": why}, scope=r.scope)
    people.settled(db, r.kind, [r.id])
    request.state.team_reports = None


def pass_up(request: Any, user: Any, r: Report, why: str) -> None:
    """It waits for somebody above from now on, and no longer for those on this step."""
    nest_scope = scope_of(r.zone)
    level = roles.above(roles.rank(user, nest_scope), nest_scope)
    target = f"{'chat.message' if r.kind == ROOM else 'forum.post'}:{r.id}"
    with act(request, user, "team.pass_up", target, account=r.author, reason=why, ask_why=False, scope=r.scope):
        people.lift(_nest(request)[1], r.kind, r.id, level, user.id, why)
    request.state.team_reports = None


def above_them(request: Any, user: Any, target: str, scope: str) -> str | None:
    """audit.may_not: what was passed up is decided by nobody below, in the rooms and on the forum either."""
    kind, _sep, number = target.partition(":")
    if kind not in ("chat.message", "forum.post", "forum.topic") or not number.isdecimal():
        return None
    db, item = _nest(request)[1], int(number)
    if kind == "forum.topic":  # by the message it opens with
        item = community.opening_of(db, item)
    level = people.raised_to(db, ROOM if kind == "chat.message" else BOARD, item)
    return "This one was passed to somebody above you: it waits for them." if roles.rank(user, scope) < level else None


# --- those kept from writing -----------------------------------------------------------------------


def scopes(user: Any) -> set[str] | None:
    """The scopes whose stops they see; None: all."""
    if user.can("chat.moderate"):
        return None
    return user.scopes_with("chat.moderate") | user.scopes_with("forum.moderate")


def stopped(request: Any, user: Any) -> list[dict[str, Any]]:
    """Who may not write now, where, until when, why, by whom, and whether this helper may let them. A stop given in the
    rooms and one given on the forum hold alike in both, so they are one here."""
    nest, db = _nest(request)
    mine = scopes(user)
    if mine is not None and not mine:
        return []
    rows = [(m["user_id"], m["scope"], m["until"], m["reason"], m["by"]) for m in chat.mutes(db, scopes=mine)]
    rows += [(m.user_id, getattr(m, "scope", ""), m.until, m.reason, m.by_id) for m in moderation.mutes(db, mine)]
    kept: dict[tuple[int, str], dict[str, Any]] = {}
    for uid, scope, until, why, by in sorted(rows, key=lambda x: x[2]):
        kept[uid, scope] = {"id": uid, "scope": scope, "until": until, "why": why or kept.get((uid, scope), {}).get("why", ""), "by": by}
    called = users_by_ids(db, [x for r in kept.values() for x in (r["id"], r["by"]) if x])
    out = []
    for r in sorted(kept.values(), key=lambda r: r["until"]):
        r["name"] = called[r["id"]].name if r["id"] in called else "?"
        r["given"] = called[r["by"]].name if r["by"] in called else ""
        r["zone"], r["common"] = zone_of(r["scope"]), r["scope"] == COMMON
        r["may"] = _may_let(nest, db, request, user, r["id"], r["scope"])
        out.append(r)
    return out


def _may_let(nest: Any, db: Any, request: Any, user: Any, uid: int, scope: str) -> bool:
    if not may_judge(request, user, uid, scope):
        return False
    try:
        for by in (chat.muted_by(db, uid, scope), moderation.muted_by(db, uid, scope)):
            check_anothers(nest, db, user, by, scope)
    except ActRefused:
        return False
    return True


def let(request: Any, user: Any, uid: int, scope: str, why: str) -> None:
    """They may write again there: in the rooms and on the forum."""
    db = _nest(request)[1]
    mine = scopes(user)
    if not 0 < uid < people.MOST or mine is not None and scope not in mine:
        raise HTTPException(404)
    lifts = []
    if chat.muted_until(db, uid, scope=scope):
        lifts.append(partial(lift_mute, request, db, uid, user, why, scope=scope))
    if moderation.muted_until(db, uid, scope):
        lifts.append(partial(judging.lift_stop, request, db, user, uid, scope=scope))
    if not lifts:
        raise HTTPException(404)
    for lift in lifts:
        lift()

