"""The problems kept (models.Problem), each with its topic in the forum for what is said under it (nest_forum.talk), its steps, its
supporters and the ones that are the same (nest_track, kind ``issues``)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
from collections.abc import Callable, Collection
from dataclasses import asdict, replace
from datetime import date, datetime, time
from types import SimpleNamespace
from typing import Any

from nest_auth import move_rows
from nest_forum import service as forum
from nest_forum import talk
from nest_forum.models import Topic
from nest_track import service as track
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from .models import Again, Problem, utcnow
from .told import One

log = logging.getLogger("playhub.issues")
KIND, OWNER = "issues", "playhub-issues"
STEPS = ("sent", "seen", "working", "fixed")
OPEN = STEPS[:3]
IDEA_STEPS = {"sent": "proposed", "seen": "seen", "working": "progress", "fixed": "released", "no_fault": "not_now"}
WORDS = {"seen": "Seen", "working": "Being worked on", "fixed": "Mended", "no_fault": "It is not a fault", "duplicate": "Known already"}
PAGE = 20


def slug(game: str) -> str:
    return f"{game}-probleme"


def words(raw: str, language: str) -> str:
    """A text kept by language, in this one, else in the first it has."""
    said = json.loads(raw or "{}")
    return said.get(language) or next(iter(said.values()), "")


def noon(day: str | date) -> datetime:
    """A day as the moment it is kept as: at noon it is that day wherever it is read."""
    return datetime.combine(date.fromisoformat(day) if isinstance(day, str) else day, time(12))


# --- what a game told ----------------------------------------------------------------------------


def take(host: Any, source: Any, ones: list[One], broken: Collection[int] = (), *, stop: Callable[[], bool] = lambda: False) -> None:
    """All a source tells of, read well to its end: each as it is now, and those it tells of no more gone."""
    db = host.bound("nest.db")
    problems, ideas = [x for x in ones if x.kind != "idea"], [x for x in ones if x.kind == "idea"]
    withdraw(host, source.site, keep={x.number for x in problems} | set(broken))  # first: what is taken back does not wait
    _ideas(host, source, ideas, broken)
    with db.session() as s:
        rows = s.execute(select(Problem.number, Problem.id, Problem.digest, Problem.gone).where(Problem.source == source.site)).all()
    had, ids = {n: (d, gone) for n, _i, d, gone in rows}, {n: i for n, i, _d, _gone in rows}
    board, mended = None, _mended(host, source.game)
    for x in problems:
        if stop():
            return
        if (by := mended.get(ids.get(x.number, 0))) and x.step in OPEN:
            x = replace(x, step="fixed", fixed_in=by[0], days={**x.days, "fixed": by[1]})  # noqa: PLW2901
        digest = hashlib.sha256(json.dumps(asdict(x), sort_keys=True).encode()).hexdigest()
        if had.get(x.number) == (digest, False):
            continue
        if board is None:
            board = make_board(db, host.state["games"][source.game])
        _one(host, source, board, x, digest)
    _join(db, source.site)


def _mended(host: Any, game: str) -> dict[int, tuple[str, str]]:
    """What the game's releases say they mend (``issues: [12, 40]`` in their file: the numbers the problems have here): the
    version and its day. It counts while the game itself has not said more of a problem than that it is open."""
    told = host.lookup("releases.of", host.default_language)
    said = {n: (r.version, r.date.isoformat()) for r in told.all(host.state["games"][game]["title"]) for n in r.issues} if told is not None else {}
    into = track.joined(host.bound("nest.db"), KIND, said)
    return {into.get(n, n): by for n, by in said.items()}


def _one(host: Any, source: Any, board: Any, x: One, digest: str) -> None:
    db, nest = host.bound("nest.db"), host._nest
    title = next(iter(x.title.values()))
    body = x.text or title
    with db.session() as s, s.begin():
        row = s.scalar(select(Problem).where(Problem.source == source.site, Problem.number == x.number))
        if row is None:
            row = Problem(source=source.site, number=x.number, sent=date.fromisoformat(x.sent), digest="")
            s.add(row)
        was, back = (row.step if row.topic_id else ""), row.gone or row.title == "{}"  # (without words: its withdrawal was cut short)
        row.game, row.title, row.text = source.game, json.dumps(x.title, ensure_ascii=False), x.text
        row.category, row.category_title = x.category, json.dumps(x.category_title, ensure_ascii=False)
        row.step, row.found_in, row.fixed_in, row.reason, row.same_as = x.step, x.found_in, x.fixed_in, x.reason, x.same_as
        row.answers, row.gone = json.dumps(list(x.answers), ensure_ascii=False), False
        s.flush()
        number, topic, hidden = row.id, row.topic_id, row.hidden
    if topic is None:
        topic = talk.open_one(nest, board, title, body).id
        with db.session() as s, s.begin():
            s.execute(update(Problem).where(Problem.id == number).values(topic_id=topic))
            # as old as it is, not new today: many come at once, at the first reading
            then = min(noon(x.sent), utcnow())
            s.execute(update(Topic).where(Topic.id == topic).values(created_at=then, last_post_at=then))
    else:
        talk.retitle(nest, topic, title, body)
        if back and not hidden:
            talk.hide(nest, topic, False)
    _steps(db, number, x)
    if was and was != x.step and x.step in WORDS:  # (nobody is told of a hidden one)
        talk.told_of_step(nest, topic, f"{OWNER}:{WORDS[x.step]}")
    with db.session() as s, s.begin():  # last: one cut short is taken again
        s.execute(update(Problem).where(Problem.id == number).values(digest=digest))


def _steps(db: Any, number: int, x: One) -> None:
    """Its way so far, each step with the day the game says."""
    past = track.history(db, KIND, number)
    order = [*STEPS, "no_fault", "duplicate"]
    last = order.index(past[-1].step) if past else -1
    days = {"sent": x.sent, **x.days}
    for step in order:
        if last < order.index(step) < order.index(x.step) and step in days:
            track.move(db, KIND, number, step, at=noon(days[step]))
    track.move(db, KIND, number, x.step, at=noon(days.get(x.step) or date.today()), note=x.reason, version=x.fixed_in)


def _join(db: Any, source: str) -> None:
    """The ones that are the same as another, joined to it (when that one is here too)."""
    with db.session() as s:
        rows = s.execute(select(Problem.id, Problem.number, Problem.same_as).where(Problem.source == source, Problem.gone.is_(False))).all()
    ids = {number: i for i, number, _ in rows}
    now = track.joined(db, KIND, list(ids.values()))
    for i, _number, same in rows:
        if (into := ids.get(same)) and into != i:
            if now.get(i) != into:
                try:
                    track.join(db, KIND, i, into)
                except track.TrackError:  # two that say so of each other
                    log.info("problem %s is the same as itself", i)
        elif i in now:
            track.part(db, KIND, i)


def withdraw(host: Any, source: str, keep: Collection[int] = ()) -> None:
    """Those the source tells of no more: hidden with all that was said under them, and none of their words kept."""
    db, nest = host.bound("nest.db"), host._nest
    with db.session() as s:
        rows = s.execute(select(Problem.id, Problem.number, Problem.topic_id, Problem.title).where(Problem.source == source, Problem.gone.is_(False))).all()
    for number, there, topic, title in rows:
        if there in keep:
            continue
        # one a moderator had hidden, by whatever road, stays hidden if it is told of again
        hidden = {"hidden": topic is not None and talk.is_hidden(db, topic)} if title != "{}" else {}
        with db.session() as s, s.begin():
            s.execute(update(Problem).where(Problem.id == number).values(
                title="{}", text="", reason="", answers="[]", category="", category_title="{}", digest="", same_as=None, **hidden))
        if topic is not None:
            talk.hide(nest, topic, True)
            talk.retitle(nest, topic, "—", "—")
        track.part(db, KIND, number)
        track.hush(db, KIND, number)
        with db.session() as s, s.begin():  # last: one cut short is taken back again
            s.execute(update(Problem).where(Problem.id == number).values(gone=True))


def _ideas(host: Any, source: Any, ideas: list[One], broken: Collection[int]) -> None:
    """The proposals sent from the game go to the module that keeps proposals; without one they are nowhere."""
    if not host.answered("proposals.take"):
        return
    prefix = f"issues:{source.site}:"
    there = {x.number for x in ideas}
    host.lookup("proposals.withdraw", {"prefix": prefix, "keep": [f"{prefix}{n}" for n in there | set(broken)]})
    for x in sorted(ideas, key=lambda x: x.same_as is not None):  # (one the same as another after that one)
        host.lookup("proposals.take", {
            "key": f"{prefix}{x.number}", "place": source.game, "title": x.title, "text": x.text, "day": x.sent, "step": IDEA_STEPS.get(x.step, "seen"), "since": x.days.get(x.step, ""),
            "version": x.fixed_in, "reason": x.reason, "answers": list(x.answers), "same_as": f"{prefix}{x.same_as}" if x.same_as in there else ""})  # fmt: skip


def keep_only(host: Any, listed: Collection[str]) -> None:
    """A source taken out of games.yml: what it told goes."""
    host.lookup("proposals.withdraw", {"prefix": "issues:", "keep_under": [f"issues:{site}:" for site in listed]})
    with host.bound("nest.db").session() as s:
        there = set(s.scalars(select(Problem.source).where(Problem.gone.is_(False)).distinct()))
    for source in there - set(listed):
        withdraw(host, source)


# --- shown -----------------------------------------------------------------------------------------


def one(db: Any, game: str, number: int) -> Problem | None:
    with db.session() as s:
        row = s.get(Problem, number)
        if row is None or row.gone or row.game != game:
            return None
        s.expunge(row)
        return row


def of_topic(db: Any, topic_id: int) -> Problem | None:
    with db.session() as s:
        row = s.scalar(select(Problem).where(Problem.topic_id == topic_id))
        if row is not None:
            s.expunge(row)
        return row


def _again_n() -> Any:
    return (
        select(func.count(Again.user_id)).where(Again.problem_id == Problem.id, Again.version == Problem.fixed_in, Problem.step == "fixed")
        .correlate(Problem).scalar_subquery()
    )  # fmt: skip


def listing(db: Any, game: str, *, step: str = "", category: str = "", newest: bool = False, start: int = 0) -> tuple[list[Problem], int]:
    """A game's problems, those that are the same as another left out: how many there are, and a page of them."""
    q = select(Problem).where(Problem.game == game, Problem.gone.is_(False), Problem.topic_id.is_not(None),
                              talk.shown_topics(Problem.topic_id), track.not_joined(KIND, Problem.id))  # fmt: skip
    if step == "open":
        q = q.where(Problem.step.in_(OPEN))
    elif step == "again":
        q = q.where(_again_n() > 0)
    elif step in ("working", "fixed"):
        q = q.where(Problem.step == step)
    if category:
        q = q.where(Problem.category == category)
    by = [] if newest else [track.support_count(KIND, Problem.id).desc()]
    with db.session() as s:
        total = s.scalar(select(func.count()).select_from(q.with_only_columns(Problem.id).subquery())) or 0
        rows = list(s.scalars(q.order_by(*by, Problem.sent.desc(), Problem.id.desc()).offset(start).limit(PAGE)))
        s.expunge_all()
    return rows, total


def categories(db: Any, game: str, language: str) -> list[tuple[str, str]]:
    """Those the game's problems are in, by name."""
    q = select(Problem.category, func.max(Problem.category_title)).where(Problem.game == game, Problem.gone.is_(False), Problem.category != "")
    with db.session() as s:
        return sorted(((k, words(t, language)) for k, t in s.execute(q.group_by(Problem.category))), key=lambda x: x[1].casefold())


def fixed_in(db: Any, game: str, version: str) -> list[Problem]:
    """What a version mended."""
    q = select(Problem).where(Problem.game == game, Problem.gone.is_(False), Problem.step == "fixed", Problem.fixed_in == version,
                              talk.shown_topics(Problem.topic_id))  # fmt: skip
    with db.session() as s:
        rows = list(s.scalars(q.order_by(Problem.id).limit(100)))
        s.expunge_all()
    return rows


def life(db: Any, p: Problem) -> list[dict[str, Any]]:
    rows = track.history(db, KIND, p.id) or [SimpleNamespace(step=p.step, at=noon(p.sent), note="", version="")]
    return track.life(STEPS, rows, last=("fixed",))


# --- it came back -----------------------------------------------------------------------------------


def again(db: Any, p: Problem, user_id: int, on: bool) -> None:
    with contextlib.suppress(IntegrityError), db.session() as s, s.begin():  # (pressed twice at once: it is there)
        s.execute(delete(Again).where(Again.problem_id == p.id, Again.user_id == user_id, Again.version == p.fixed_in))
        if on:
            s.add(Again(problem_id=p.id, user_id=user_id, version=p.fixed_in))


def again_said(db: Any, p: Problem, user_id: int | None = None) -> tuple[int, bool]:
    """How many say that it came back after this mending, and whether this member does."""
    if p.step != "fixed":
        return 0, False
    with db.session() as s:
        ids = set(s.scalars(select(Again.user_id).where(Again.problem_id == p.id, Again.version == p.fixed_in)))
    return len(ids), user_id in ids


def erase(db: Any, user_id: int) -> None:
    """All a member left is deleted: who has a problem too, and to whom one came back (what they said under it: the forum)."""
    track.erase_support(db, KIND, user_id)
    forget(db, user_id)


def export(db: Any, user_id: int) -> dict[str, Any]:
    """account.export: the problems they said came back (those they have too: track)."""
    with db.session() as s:
        rows = s.scalars(select(Again).where(Again.user_id == user_id).order_by(Again.at))
        return {"came_back": [{"number": r.problem_id, "version": r.version, "at": f"{r.at:%Y-%m-%d}"} for r in rows]}


def forget(db: Any, user_id: int) -> None:
    with db.session() as s, s.begin():
        s.execute(delete(Again).where(Again.user_id == user_id))


def join_members(s: Any, old: int, new: int) -> None:
    """account.join, in its session: that one mended came back is said once by the account that stays (who has a problem too: track)."""
    move_rows(s, Again.user_id, old, new, (Again.problem_id, Again.version))


def hide(host: Any, p: Problem, on: bool) -> None:
    """Hidden here by a moderator, whatever the game says of it later; or seen again."""
    with host.bound("nest.db").session() as s, s.begin():
        s.execute(update(Problem).where(Problem.id == p.id).values(hidden=on))
    talk.hide(host._nest, p.topic_id, on)


def make_board(db: Any, game: dict[str, Any]) -> Any:
    """The board that holds what is said under a game's problems (one the forum had before is taken over)."""
    return talk.board(db, slug(game["slug"]), f"Probleme · {game['title']}", owner=OWNER, group=game["slug"], description="Ce nu merge în joc.")


def board(db: Any, game: str) -> Any:
    b = forum.board(db, slug(game))
    return b if b is not None and b.owner == OWNER else None
