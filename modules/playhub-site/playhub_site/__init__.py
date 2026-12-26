"""PlayHub's own pages (see module.yml): the games, the state of their worlds, one's own page."""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool

from nest import ModuleHost

from . import games, seed
from .web import day_of, held, router

ASKED_EVERY = 60  # seconds between two questions to a world


def setup(host: ModuleHost) -> None:
    root = host.app_root
    listed = games.load(root / "games.yml", games.elsewhere(str(host.settings.get("world_urls") or "")))
    guide = games.guide(root / "guide.json", listed)
    worlds = games.Worlds(listed)
    host.state.update(games=listed, worlds=worlds, first_start=lambda: seed.run(host, root))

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

    def card(url: Any) -> dict[str, str] | None:
        """hub.card: a page of a game's guide, linked in a message."""
        parts = urlsplit(str(url))
        return guide.get((parts.hostname or "", parts.path.rstrip("/").rsplit("/", 1)[-1])) if "/ghid/" in parts.path else None

    host.answer("hub.card", card)
    # one kept from writing does not take a game off to come back by it as a new account
    host.answer("vouch.stays", lambda user_id: held(host.bound("nest.db"), int(user_id)) is not None or None)
    host.template_filter("day", day_of)

    @host.context
    def _playhub(request: Any) -> dict[str, Any]:
        return {"playhub": games.Shown(request, host, listed, worlds)}

    host.mount(router)
