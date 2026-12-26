"""The pages: / · /jocuri/ · /jocuri/<game>/ · /noutati/ · /eu (one's own), with its two deletions.

What one wrote goes from the rooms, the forum and the words the audit log kept; the account with all of it. An
account kept from writing for a while may delete its words, but itself only once that has passed: a new sign-in
would begin afresh."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from nest_auth import CurrentUser, erase_words, remove_account, require_user
from nest_chat import service as chat
from nest_db import Database
from nest_forum import erase as erase_posts
from nest_forum import moderation
from nest_hub import erase as erase_messages
from starlette.concurrency import run_in_threadpool

from nest import bound, render, toast, translator
from nest.host import module_state

router = APIRouter()
HERE = ZoneInfo("Europe/Bucharest")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # (translated by the page)


def day_of(at: datetime | None) -> dict[str, Any]:
    """A day as it is said: {"near": today|yesterday|"", "day": 3, "month": "Dec", "year": "" for this one}."""
    if at is None:
        return {}
    day = at.replace(tzinfo=UTC).astimezone(HERE).date()
    today = datetime.now(HERE).date()
    near = {today: "today", today - timedelta(days=1): "yesterday"}.get(day, "")
    return {"near": near, "day": day.day, "month": MONTHS[day.month - 1], "year": day.year if day.year != today.year else ""}


@router.get("/")
def home(request: Request):
    return render(request, "playhub-site/home.html")


@router.get("/jocuri/")
def games(request: Request):
    return render(request, "playhub-site/games.html")


@router.get("/jocuri/{slug}/")
def game(request: Request, slug: str):
    if slug not in {g["slug"] for g in module_state(request, "playhub-site")["games"]}:
        raise HTTPException(404)
    return render(request, "playhub-site/game.html", slug=slug)


@router.get("/noutati/")
def news(request: Request):
    return render(request, "playhub-site/news.html")


# --- one's own page ---------------------------------------------------------------------------


def _held(db: Any, user_id: int) -> datetime | None:
    """Until when a moderator keeps the account from writing, in the rooms or in the forum."""
    return max(filter(None, (chat.muted_until(db, user_id), moderation.muted_until(db, user_id))), default=None)


def _still(db: Any, user_id: int) -> str:
    """Where one kept from writing may still write (the rooms and the forum are held apart)."""
    rooms, posts = chat.muted_until(db, user_id), moderation.muted_until(db, user_id)
    return "" if bool(rooms) == bool(posts) else "forum" if rooms else "rooms"


def _own(user: CurrentUser) -> bool:
    """Whether the account is a player's: the team's are looked after in the admin panel."""
    return not user.staff and not user.roles


def _me(request: Request, db: Any, user: CurrentUser, status: int = 200, error: str = "") -> Response:
    until = _held(db, user.id)
    held = until.replace(tzinfo=UTC).astimezone(HERE).strftime("%d.%m, %H:%M") if until else ""
    page = render(request, "playhub-site/me.html", status_code=status, own=_own(user), held=held, still=_still(db, user.id), error=error)
    page.headers["Cache-Control"] = "no-store"
    return page


@router.get("/eu")
def me(request: Request, user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    return _me(request, db, user)


def _erase(request: Request, db: Any, user_id: int) -> None:
    erase_messages(request, user_id)
    erase_posts(request, user_id)
    erase_words(db, user_id)


@router.post("/eu/scrise")
async def delete_words(
    request: Request, sure: str = Form(""), user: CurrentUser = Depends(require_user), db: Database = bound(Database)
):
    if sure != "da":
        return await run_in_threadpool(_me, request, db, user, 400, "sure")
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
    if await run_in_threadpool(_held, db, user.id):
        return await run_in_threadpool(_me, request, db, user, 409)
    await run_in_threadpool(_remove, request, db, user.id)
    toast(request, translator(request).scoped("playhub-site")[0]("Your account here is deleted, with everything you wrote."))
    return RedirectResponse("/", status_code=303)


def _remove(request: Request, db: Any, user_id: int) -> None:
    _erase(request, db, user_id)
    request.app.state.nest.gather("account.forget", user_id)  # its marks, blocks and links to the games
    remove_account(db, user_id)
    erase_words(db, user_id)  # the name the log keeps of one who changed something
