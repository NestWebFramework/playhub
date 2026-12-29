"""PlayHub's own pages (see module.yml): the games' zones, the state of their worlds, one's own page; and the site's one
word on who reads what (levels.py)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from nest_proposals import service as proposals
from starlette.concurrency import run_in_threadpool

from nest import ModuleHost, translator

from . import bell, games, marks, promised, seed, seen, talks
from .levels import Levels
from .roads import Roads
from .shown import Shown, poll_card, responsible
from .web import day_of, held, judged_by, router

ASKED_EVERY = 60  # seconds between two questions to a world


def setup(host: ModuleHost) -> None:
    root, db = host.app_root, host.bound("nest.db")
    listed, places = games.load(root / "games.yml", games.elsewhere(str(host.settings.get("world_urls") or "")))
    levels = Levels(places, listed, db, Path(host.workspace) / "playhub-levels.json", lambda at: host.lookup("hub.place", at))
    guide = games.guide(root / "guide.json", listed)
    worlds = games.Worlds(listed)
    address = str(host.settings.get("address") or "").rstrip("/")
    host.state.update(games=listed, worlds=worlds, levels=levels, address=address, first_start=lambda: seed.run(host, root, levels),
                      tidy=lambda: promised.tidy(db), shown=lambda request: Shown(request, host, listed, worlds, levels))  # fmt: skip

    # who reads, writes and looks after each room and board, by whatever road (levels.py)
    host.answer("place.access", levels.access)
    host.answer("place.wider", levels.wider)
    host.answer("meetings.audiences", levels.audiences)
    talks.setup(host, db, levels)  # the private messages
    # the games one chose to show beside one's name
    host.answer("people.marks", lambda ids: marks.beside(db, levels, ids))
    # where a member's page is; whether they do not want it said that they are here (whoever says who is here asks)
    host.answer("people.page", lambda user_id: f"/membri/{int(user_id)}/")
    host.answer("people.unseen", lambda user_id: bool(seen.hidden(db, [int(user_id)])) or None)

    def forget(user_id: Any) -> None:
        marks.forget(db, int(user_id))
        seen.choose(db, int(user_id), True)

    def export(user_id: Any) -> dict[str, Any]:
        """account.export"""
        shown = sorted(marks.chosen(db, [int(user_id)]).get(int(user_id), ()))
        return {"games_shown": shown, "shown_when_here": not seen.hidden(db, [int(user_id)])}

    def join(ask: dict[str, Any]) -> None:
        marks.join(ask["s"], ask["old"])
        seen.join(ask["s"], ask["old"], ask["new"])

    host.answer("account.forget", forget)
    host.answer("account.export", export)
    host.answer("account.join", join)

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

    @host.background(single=True)
    async def _promised() -> None:
        """Once a day: what the privacy page says is kept 30 days at most."""
        while True:
            await asyncio.sleep(90)
            try:
                await run_in_threadpool(host.state["tidy"])
            except Exception:  # noqa: BLE001 - tried again tomorrow
                host.log.exception("the old notices were not deleted")
            await asyncio.sleep(24 * 3600)

    def card(ask: dict[str, Any]) -> dict[str, str] | None:
        """hub.card: a page of a game's guide, or a poll of the forum's, linked in a message."""
        parts = urlsplit(str(ask["url"]))
        if "/ghid/" in parts.path:
            return guide.get((parts.hostname or "", parts.path.rstrip("/").rsplit("/", 1)[-1]))
        return poll_card(db, levels, address, ask)

    def told_of(ask: dict[str, Any]) -> str:
        """proposals.news: where the version that brought a proposal is told of (the news have pages)."""
        return host.state["shown"](ask["request"]).release(ask["shelf"], ask["version"])

    def counted(ask: dict[str, Any]) -> int | None:
        """playhub.counted: how many are on a page of a game's; of the proposals, those a reader may open."""
        shelf = host.host_of("proposals").state["shelves"].get(ask["game"]) if ask["page"] == "propuneri" else None
        return proposals.listing(db, shelf, everybody=not ask["whole"], per_page=1)[1] if shelf is not None else None

    host.answer("playhub.counted", counted)
    # the sections a game's forum always has, and those shown on pages of their own: not archived, not deleted (nest_forum)
    host.answer("forum.kept", levels.kept)
    host.answer("proposals.news", told_of)
    host.answer("hub.card", card)
    # one kept from writing does not take a game off to come back by it as a new account
    # (nor one about whom a report waits to be judged)
    host.answer("vouch.stays", lambda user_id: bool(held(db, levels, int(user_id)) or judged_by(host, int(user_id))) or None)
    # ... nor takes another icon, to be seen as somebody else
    host.answer("avatars.stays", lambda user_id: bool(held(db, levels, int(user_id))) or None)
    host.answer("vouch.waits", lambda user_id: bell.waiting(host, int(user_id)))
    host.template_filter("day", day_of)

    def missing(request: Any) -> dict[str, Any] | None:
        """admin.dashboard: what the pages promise and the server's settings do not say yet, and the pages new
        words did not reach; nothing once all is there."""
        _ = translator(request).scoped("playhub-site")[0]
        rows = []
        if not responsible(host):
            rows.append(_("The privacy page does not say who answers for PlayHub: the setting \"Who answers for PlayHub\" is empty."))
        if unmailed := host.lookup("contact.unmailed", request):
            names = ", ".join(translator(request).scoped("contact")[0](x["label"]) for x in unmailed)
            rows.append(_("What is written to us is only in this panel, mailed to nobody: {names}.", names=names))
        rows += [
            _("The page {title} was changed in the panel, so its new words from this version did not reach it. Read them in {file} and put them in by hand; "
              "once the page is saved, this line goes.", title=title, file=file)
            for title, file in seed.waiting(host)
        ]  # fmt: skip
        if not rows:
            return None
        return {"title": _("Still to be set"), "role": "admin", "first": True, "wide": True, "rows": [{"cells": [r]} for r in rows]}

    host.answer("admin.dashboard", missing)
    if not responsible(host):
        host.log.warning("the privacy page does not say who answers for PlayHub: set NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE")

    @host.context
    def _playhub(request: Any) -> dict[str, Any]:
        return {"playhub": host.state["shown"](request)}

    host.add_middleware(Roads)
    host.mount(router)
