"""PlayHub's own pages (see module.yml): the games' zones, the state of their worlds, one's own page; and the site's one
word on who reads what (levels.py)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool

from nest import ModuleHost

from . import games, marks, seed, talks
from .levels import Levels
from .shown import Shown, poll_card
from .web import day_of, held, judged_by, router

ASKED_EVERY = 60  # seconds between two questions to a world


def setup(host: ModuleHost) -> None:
    root, db = host.app_root, host.bound("nest.db")
    listed, places = games.load(root / "games.yml", games.elsewhere(str(host.settings.get("world_urls") or "")))
    levels = Levels(places, listed, db, Path(host.workspace) / "playhub-levels.json")
    guide = games.guide(root / "guide.json", listed)
    worlds = games.Worlds(listed)
    address = str(host.settings.get("address") or "").rstrip("/")
    host.state.update(games=listed, worlds=worlds, levels=levels, address=address, first_start=lambda: seed.run(host, root, levels))

    # who reads, writes and looks after each room and board, by whatever road (levels.py)
    host.answer("place.access", levels.access)
    host.answer("place.wider", levels.wider)
    talks.setup(host, db, levels)  # the private messages
    # the games one chose to show beside one's name
    host.answer("people.marks", lambda ids: marks.beside(db, levels, ids))
    host.answer("account.forget", lambda user_id: marks.forget(db, int(user_id)))
    host.answer("account.join", lambda ask: marks.join(ask["s"], ask["old"]))

    @host.background
    async def _ask_the_worlds() -> None:
        """Apart from any page: none waits for a world, whatever it answers."""
        while True:
            if host.settings.get("ask_worlds"):
                await run_in_threadpool(worlds.ask)
            await asyncio.sleep(ASKED_EVERY)

    @host.background(single=True)
    async def _first_start() -> None:
        """The first texts and boards, put in place by one worker."""
        try:
            await run_in_threadpool(host.state["first_start"])
        except Exception:  # noqa: BLE001 - the site runs without them
            host.log.exception("the first pages were not put in place")
        await asyncio.Event().wait()  # (it holds its place: no other worker does it again)

    def card(ask: dict[str, Any]) -> dict[str, str] | None:
        """hub.card: a page of a game's guide, or a poll of the forum's, linked in a message."""
        parts = urlsplit(str(ask["url"]))
        if "/ghid/" in parts.path:
            return guide.get((parts.hostname or "", parts.path.rstrip("/").rsplit("/", 1)[-1]))
        return poll_card(db, levels, address, ask)

    def told_of(ask: dict[str, Any]) -> str:
        """proposals.news: where the version that brought a proposal is told of (the news have pages)."""
        return Shown(ask["request"], host, listed, worlds, levels).release(ask["shelf"], ask["version"])

    host.answer("proposals.news", told_of)
    host.answer("hub.card", card)
    # one kept from writing does not take a game off to come back by it as a new account
    # (nor one about whom a report waits to be judged)
    host.answer("vouch.stays", lambda user_id: bool(held(db, levels, int(user_id)) or judged_by(host, int(user_id))) or None)
    # ... nor takes another icon, to be seen as somebody else
    host.answer("avatars.stays", lambda user_id: bool(held(db, levels, int(user_id))) or None)
    host.template_filter("day", day_of)

    @host.context
    def _playhub(request: Any) -> dict[str, Any]:
        return {"playhub": Shown(request, host, listed, worlds, levels)}

    host.mount(router)
