"""/jocuri/<game>/probleme/ and a problem's page, for those who read that game's places (games.yml; asked of the forum's board of
that name, as any road to it asks). For anybody else they are not there, as a game that has none."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from nest_auth import CurrentUser, act, asks_why, current_user, numbered, require_user
from nest_db import Database
from nest_forum import talk
from nest_track import service as track

from nest import bound, render, toast, translator
from nest.host import module_state

from . import service
from .models import Problem

router = APIRouter()


def _state(request: Request) -> dict[str, Any]:
    return module_state(request, "playhub-issues")


def _language(request: Any) -> str:
    return translator(request).locale


def _open(request: Request, db: Any, game: str) -> tuple[dict[str, Any], Any, talk.May]:
    """The game, its board and what the reader may do there; 404 when they may not read it."""
    g = _state(request)["games"].get(game)
    if g is None:
        raise HTTPException(404)
    board = service.board(db, game)
    may = talk.may(request, board) if board is not None else _before(request, game)
    if not may.read:
        raise HTTPException(404)
    return g, board, may


def _before(request: Request, game: str) -> talk.May:
    """Who will read there, in the moments of a first start when its board is not made yet."""
    from nest_auth import place_access, place_memo, place_shown  # noqa: PLC0415

    can = place_access(request.app.state.nest, current_user(request), f"forum:{service.slug(game)}", place_memo(request))
    return talk.May(can.read, False, False, place_shown(request, can)) if can is not None and can.read else talk.May()


def _one(request: Request, db: Any, game: str, number: int) -> tuple[Problem, Any, talk.May]:
    _g, board, may = _open(request, db, game)
    p = service.one(db, game, number) if number < 2**31 else None
    if p is None or board is None or p.topic_id is None or (not may.judge and talk.is_hidden(db, p.topic_id)):
        raise HTTPException(404)
    return p, board, may


def _seen(request: Request, p: Problem) -> dict[str, Any]:
    """A problem in the reader's language, its answers with it."""
    language = _language(request)
    answers = [{"day": date.fromisoformat(a["day"]), "text": a["text"]} for a in json.loads(p.answers or "[]")]
    return {"p": p, "title": service.words(p.title, language), "category": service.words(p.category_title, language), "answers": answers}


class Shown:
    """``problems`` in every template: what a version of a game mended, for a reader who may know of it."""

    def __init__(self, request: Any) -> None:
        self._request = request

    def fixed(self, game: str, version: str) -> list[dict[str, str]]:
        db = self._request.app.state.nest.bindings.get("nest.db")
        if game not in _state(self._request)["games"] or not talk.may(self._request, service.board(db, game)).read:
            return []
        language = _language(self._request)
        return [{"title": service.words(p.title, language), "href": f"/jocuri/{game}/probleme/{p.id}/"} for p in service.fixed_in(db, game, version)]


@router.get("/jocuri/{game}/probleme/")
def listed(
    request: Request, game: str, pas: str = "", unde: str = Query("", max_length=40), ordine: str = "",
    page: int = Query(1, ge=1, le=9999), db: Database = bound(Database),
):  # fmt: skip
    g, _board, may = _open(request, db, game)
    steps = ["open", "working", "fixed", *(["again"] if may.judge else [])]
    pas = pas if pas in steps else ""
    newest = ordine == "noi"
    rows, total = service.listing(db, game, step=pas, category=unde, newest=newest, start=(page - 1) * service.PAGE)
    user = current_user(request)
    n, mine = track.supporters(db, service.KIND, [p.id for p in rows], user.id if user else None)
    answers = talk.replies(db, [p.topic_id for p in rows if p.topic_id])
    items = [{**_seen(request, p), "n": n.get(p.id, 0), "mine": p.id in mine, "said": answers.get(p.topic_id, 0)} for p in rows]
    for x in items:
        x["said"] += len(x["answers"])
    return render(
        request, "playhub-issues/list.html", game=game, play=g["world"]["play"] if g.get("world") else "", items=items, total=total, page=page,
        most=service.PAGE, steps=steps, step=pas, categories=service.categories(db, game, _language(request)), category=unde, newest=newest,
        place=may.place,
    )  # fmt: skip


@router.get("/jocuri/{game}/probleme/{number:int}/")
def shown(request: Request, game: str, number: int, db: Database = bound(Database)):
    p, board, may = _one(request, db, game, number)
    said = talk.show(request, p.topic_id)
    if said is None:
        raise HTTPException(404)
    user = current_user(request)
    into = track.joined(db, service.KIND, [p.id]).get(p.id)
    same = service.one(db, game, into) if into else None
    if same is not None and not may.judge and talk.is_hidden(db, same.topic_id):  # a moderator hid it: nor its title here
        same = None
    whole = into or p.id
    n, mine = track.supporters(db, service.KIND, [whole], user.id if user else None)
    came_back, i_said = service.again_said(db, p, user.id if user else None)
    writes = may.write and user is not None and not _held(request, board, user)
    return render(
        request, "playhub-issues/problem.html", game=game, x=_seen(request, p), talk=said, life=service.life(db, p), place=may.place,
        support={"n": n.get(whole, 0), "mine": whole in mine, "may": writes}, same=_seen(request, same) if same else None,
        came_back=came_back, i_said=i_said, writes=writes, judge=may.judge, hidden=said.topic.hidden,
        asks_why=may.judge and asks_why(request.app.state.nest),
    )  # fmt: skip


def _held(request: Request, board: Any, user: Any) -> bool:
    try:
        talk.held(request, board, user)
    except talk.ForumError:
        return True
    return False


def _pressed(request: Request, db: Any, game: str, number: int, user: CurrentUser) -> tuple[Problem, talk.May]:
    """Before a member's word on it: whether they may give one now."""
    p, board, may = _one(request, db, game, number)
    if not may.write or _held(request, board, user):
        raise HTTPException(403)
    counter = _state(request)["presses"]
    if counter.blocked(f"problems|{user.id}"):
        raise HTTPException(429)
    counter.fail(f"problems|{user.id}")
    return p, may


def _back(p: Problem) -> RedirectResponse:
    return RedirectResponse(f"/jocuri/{p.game}/probleme/{p.id}/", status_code=303)


@router.post("/jocuri/{game}/probleme/{number:int}/si-eu")
def me_too(
    request: Request, game: str, number: int, on: str = Form("1"), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    p, _may = _pressed(request, db, game, number, user)
    track.support(db, service.KIND, p.id, user.id, on == "1")
    return _back(p)


@router.post("/jocuri/{game}/probleme/{number:int}/din-nou")
def it_came_back(
    request: Request, game: str, number: int, on: str = Form("1"), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    """One mended happens again to a member: the team sees it, and nothing moves by itself."""
    p, _may = _pressed(request, db, game, number, user)
    if p.step == "fixed":
        service.again(db, p, user.id, on == "1")
        if on == "1":
            toast(request, translator(request).scoped("playhub-issues")[0]("The team sees that it happens to you again."))
    return _back(p)


@router.post("/jocuri/{game}/probleme/{number:int}/ascunde")
def hide(
    request: Request, game: str, number: int, on: str = Form("1"), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    """Hidden from here, whatever the game says of it later, by those who moderate its board."""
    p, _board, may = _one(request, db, game, number)
    if not may.judge:
        raise HTTPException(404)
    code = "hide" if on == "1" else "show"
    with act(request, user, f"playhub-issues.{code}", f"playhub-issues.problem:{p.id}", scope=f"game:{game}"):
        service.hide(module_host(request), p, on == "1")
    return _back(p)


def module_host(request: Request) -> Any:
    return _state(request)["reader"].host


def names(host: Any) -> Any:
    def opens(request: Any, _kind: str, number: str) -> str | None:
        db = host.bound("nest.db")
        with db.session() as s:
            p = s.get(Problem, int(number)) if number.isdecimal() else None
            return f"/jocuri/{p.game}/probleme/{p.id}/" if p is not None and not p.gone else None

    return numbered("playhub-issues", {"playhub-issues.problem": "Problem {n}"}, opens)
