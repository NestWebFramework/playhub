"""The pages: / (a visitor's, a member's) · /jocuri/ · /jocuri/<game>/ · /jocuri/<game>/noutati/ · /jocuri/<game>/forum/ · /noutati/ · /membri/<number>/
(a person's, for members alone; the forum's own
page of one leads there) · /clopotel/ (what is new for one) · /eu (one's own), with its marks, whether one is shown as being here, and its two deletions.

What one wrote goes from the rooms, the forum, the messages sent to us with one's name and the words the audit log
kept; the account with all of it. An account kept from writing for a while may delete its words, but itself only once
that has passed: a new sign-in would begin afresh."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from nest_auth import CurrentUser, current_user, erase_words, remove_account, require_user
from nest_chat import service as chat
from nest_contact import erase as erase_letters
from nest_db import Database
from nest_forum import erase as erase_posts
from nest_hub import erase as erase_messages
from nest_messages import pairs
from nest_proposals import erase as erase_proposals
from starlette.concurrency import run_in_threadpool

from nest import bound, render, toast, translator
from nest.host import module_state
from nest.templating import EMBED_HEADER

from . import bell, marks, seen
from .folk import WORDS
from .shown import NEWS_PAGE as NEWS
from .talks import HERE

router = APIRouter()
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # (translated by the page)


def day_of(at: date | datetime | None) -> dict[str, Any]:
    """A day as it is said: {"near": today|yesterday|"", "day": 3, "month": "Dec", "year": "" for this one}. A moment (in UTC),
    or a day already."""
    if at is None:
        return {}
    day = at.replace(tzinfo=UTC).astimezone(HERE).date() if isinstance(at, datetime) else at
    today = datetime.now(HERE).date()
    near = {today: "today", today - timedelta(days=1): "yesterday"}.get(day, "")
    return {"near": near, "day": day.day, "month": MONTHS[day.month - 1], "year": day.year if day.year != today.year else ""}


@router.get("/")
def home(request: Request):
    folk = _shown(request).folk()
    if folk is None:
        return render(request, "playhub-site/home.html")
    return _alone(render(request, "playhub-site/member.html", home=folk.home()))


def _shown(request: Request) -> Any:
    return module_state(request, "playhub-site")["shown"](request)


def _alone(page: Response) -> Response:
    """A page made for one reader: no browser or server between keeps it."""
    page.headers["Cache-Control"] = "no-store"
    return page


@router.get("/jocuri/")
def games(request: Request):
    return render(request, "playhub-site/games.html")


def _known(request: Request, slug: str) -> str:
    if slug not in {g["slug"] for g in module_state(request, "playhub-site")["games"]}:
        raise HTTPException(404)
    return slug


@router.get("/jocuri/{slug}/")
def game(request: Request, slug: str):
    return render(request, "playhub-site/game.html", game=_known(request, slug))


@router.get("/jocuri/{slug}/forum/")
def game_forum(request: Request, slug: str):
    return render(request, "playhub-site/forum.html", game=_known(request, slug))


def _news(request: Request, page: int, slug: str | None = None) -> Any:
    return render(request, "playhub-site/news.html", game=slug, page=page, start=(page - 1) * NEWS, most=NEWS)


@router.get("/jocuri/{slug}/noutati/")
def game_news(request: Request, slug: str, page: int = Query(1, ge=1, le=999)):
    return _news(request, page, _known(request, slug))


@router.get("/noutati/")
def news(request: Request, page: int = Query(1, ge=1, le=999)):
    return _news(request, page)


# --- a person ----------------------------------------------------------------------------------


@router.get("/membri/{number:int}/")
def person(request: Request, number: int):
    """What a member wrote on this site and chose to show, and only that. Asked with ``X-Nest-Embed: card``, the small card a room
    opens when a name is touched."""
    card = request.headers.get(EMBED_HEADER, "").strip() == "card"
    folk = _shown(request).folk()
    found = folk.person(number, WORDS - 1 if card else WORDS) if folk else None
    if found is None:
        raise HTTPException(404)
    return _alone(render(request, "playhub-site/person.html", p=found))


@router.get("/membri/{number:int}/forum")
def person_of_the_forum(request: Request, number: int):
    """The forum's page of a member: PlayHub has one page for each, with all they wrote (asked as /forum/u/<number>: roads.py)."""
    folk = _shown(request).folk()
    if folk is None or folk.person(number, 1) is None:
        raise HTTPException(404)
    return RedirectResponse(f"/membri/{number}/", status_code=302)


@router.post("/membri/{number:int}/blocheaza")
def block(request: Request, number: int, db: Database = bound(Database)):
    """Neither the rooms, the bell nor the private messages bring anything of theirs from now on; they are not told."""
    folk, user = _shown(request).folk(), current_user(request)
    found = folk.person(number, 1) if folk else None
    if found is None or found["mine"]:
        raise HTTPException(404)
    chat.block(db, user.id, f"u{number}", True)
    request.app.state.nest.gather("chat.blocked", {"user_id": user.id, "speaker": f"u{number}", "on": True})
    toast(request, translator(request).scoped("playhub-site")[0]("You no longer see what {name} writes.", name=found["name"]))
    return RedirectResponse(f"{request.app.state.nest.module_url('hub').rstrip('/')}/blocked", status_code=303)


# --- the bell ----------------------------------------------------------------------------------


@router.get("/clopotel/")
def the_bell(request: Request, user: CurrentUser = Depends(require_user)):
    rows = bell.opened(request, user, module_state(request, "playhub-site")["levels"])
    return _alone(render(request, "playhub-site/bell.html", rows=rows))


@router.get("/clopotel/unread")
def waits(request: Request, user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    """What the open pages ask once a minute: the private messages not read, and what is new at the bell (asked as
    /mesaje/unread: roads.py)."""
    return JSONResponse({"unread": pairs.unread(db, user.id), "bell": bell.count(request, user)}, headers={"Cache-Control": "no-store"})


# --- one's own page ---------------------------------------------------------------------------


def held(db: Any, levels: Any, user_id: int) -> list[tuple[str, datetime]]:
    """Where a moderator keeps the account from writing (a game's slug; "": everywhere), and until when."""
    memo: dict[Any, Any] = {}
    found = [(zone, levels.held(user_id, zone, memo)) for zone in ("", *levels.games)]
    everywhere = found[0][1]
    return [(zone, until) for zone, until in found if until is not None and (not zone or everywhere is None or until > everywhere)]


WAITS_MOST = timedelta(days=30)  # a report not judged by then holds no one's deletion back: it is asked for by law within a month


def judged_by(nest: Any, user_id: int) -> datetime | None:
    """Until when, at the latest, what the member wrote and their account wait for the team to judge a report about them."""
    made = [at for some in nest.gather("reports.waiting", user_id) for at in some or ()]
    ends = [at + WAITS_MOST for at in made if at + WAITS_MOST > datetime.now(UTC).replace(tzinfo=None)]
    return max(ends, default=None)


def _own(user: CurrentUser) -> bool:
    """Whether the account is a player's (a helper's too): the owner's is looked after in the admin panel."""
    return not user.staff and "admin" not in user.roles


def _helps(user: CurrentUser) -> bool:
    """Whether they are PlayHub's keeper: that is laid down first, before the account goes. (A role from a game goes with it.)"""
    return bool(user.roles)


def _me(request: Request, db: Any, user: CurrentUser, status: int = 200, error: str = "") -> Response:
    levels = module_state(request, "playhub-site")["levels"]
    stops = [
        {"game": levels.games[zone]["title"] if zone else "", "until": until.replace(tzinfo=UTC).astimezone(HERE).strftime("%d.%m, %H:%M")}
        for zone, until in sorted(held(db, levels, user.id), key=lambda x: x[1])
    ]
    waits = judged_by(request.app.state.nest, user.id)
    return _alone(render(request, "playhub-site/me.html", status_code=status, own=_own(user), helps=_helps(user), stops=stops, error=error,
                         waits=waits.replace(tzinfo=UTC).astimezone(HERE).strftime("%d.%m") if waits else ""))


@router.get("/eu")
def me(request: Request, user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    return _me(request, db, user)


@router.post("/eu/semne")
def show_marks(
    request: Request, joc: list[str] = Form([]), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    """The games shown beside one's name: those ticked, of those linked."""
    played = module_state(request, "playhub-site")["levels"].played(user.id)
    marks.choose(db, user.id, [g for g in played if g in joc])
    toast(request, translator(request).scoped("playhub-site")[0]("Saved."))
    return RedirectResponse("/eu", status_code=303)


@router.post("/eu/vazut")
def show_here(request: Request, arata: str = Form(""), user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    """Whether the others see that one is here; who says it is told at once (``people.unseen_changed``)."""
    seen.choose(db, user.id, arata == "da")
    request.app.state.nest.gather("people.unseen_changed", {"user_id": user.id, "unseen": arata != "da"})
    toast(request, translator(request).scoped("playhub-site")[0]("Saved."))
    return RedirectResponse("/eu#vazut", status_code=303)


def _erase(request: Request, db: Any, user_id: int) -> None:
    erase_messages(request, user_id)
    erase_posts(request, user_id)
    erase_proposals(request, user_id)  # (after the forum: what is left of their topics)
    request.app.state.nest.gather("playhub.erase", user_id, strict=True)  # (the problems they have too)
    erase_letters(request, user_id)
    erase_words(db, user_id)


@router.post("/eu/scrise")
async def delete_words(
    request: Request, sure: str = Form(""), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    if sure != "da":
        return await run_in_threadpool(_me, request, db, user, 400, "sure")
    if await run_in_threadpool(judged_by, request.app.state.nest, user.id):
        return await run_in_threadpool(_me, request, db, user, 409)
    await run_in_threadpool(_erase, request, db, user.id)
    toast(request, translator(request).scoped("playhub-site")[0]("Everything you wrote is deleted."))
    return RedirectResponse("/eu", status_code=303)


@router.post("/eu/cont")
async def delete_account(
    request: Request, sure: str = Form(""), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    if not _own(user):
        raise HTTPException(403)
    if sure != "da":
        return await run_in_threadpool(_me, request, db, user, 400, "sure")
    if _helps(user):
        return await run_in_threadpool(_me, request, db, user, 409)
    if await run_in_threadpool(held, db, module_state(request, "playhub-site")["levels"], user.id) or (
        await run_in_threadpool(judged_by, request.app.state.nest, user.id)
    ):
        return await run_in_threadpool(_me, request, db, user, 409)
    await run_in_threadpool(_remove, request, db, user.id)
    toast(request, translator(request).scoped("playhub-site")[0]("Your account here is deleted, with everything you wrote."))
    return RedirectResponse("/", status_code=303)


def _remove(request: Request, db: Any, user_id: int) -> None:
    _erase(request, db, user_id)
    # its votes, marks, blocks and links to the games; if a module fails the account stays, to be deleted again: nothing of it
    # is left behind unseen
    request.app.state.nest.gather("account.forget", user_id, strict=True)
    remove_account(db, user_id)
    erase_words(db, user_id)  # the name the log keeps of one who changed something
