"""What does not work in a game, told by its players from the game itself (see module.yml)."""

from __future__ import annotations

import asyncio
from typing import Any

import yaml
from starlette.concurrency import run_in_threadpool

from nest import ModuleHost

from . import service, web
from .reader import Reader, sources


def setup(host: ModuleHost) -> None:
    from nest_auth import make_throttle  # noqa: PLC0415

    games = yaml.safe_load((host.app_root / "games.yml").read_text(encoding="utf-8"))["games"]
    listed, db = sources(games), host.bound("nest.db")
    reader = Reader(host, listed)
    host.state.update(games={g["slug"]: g for g in games if g.get("playable")}, reader=reader,
                      presses=make_throttle(db, host.bound_if("nest.cache", shared=True), 30, 60))  # fmt: skip
    host.on_shutdown(reader.stopping.set)

    def first_start() -> None:
        for g in host.state["games"].values():
            service.make_board(db, g)

    host.state["first_start"] = first_start

    @host.background(single=True)
    async def _read_the_games() -> None:
        reader.stopping.clear()
        made = False
        while True:
            if not made or host.settings.get("read"):
                try:
                    if not made:
                        await run_in_threadpool(first_start)
                        made = True
                    if host.settings.get("read"):
                        await run_in_threadpool(reader.round)
                except Exception:  # a full disk, say: what is here is shown, and the next round tries again
                    host.log.exception("the games' problems could not be read")
            await asyncio.sleep(60 * max(1, int(host.settings.get("every_minutes") or 5)))

    def home(ask: dict[str, Any]) -> str | None:
        """forum.home: the page of the problem a topic is about; the game's list for one taken back."""
        if ask.get("owner") != service.OWNER:
            return None
        p = service.of_topic(db, ask["topic"]) if ask.get("topic") else None
        if p is None:
            game = str(ask.get("board") or "").removesuffix("-probleme")
            return f"/jocuri/{game}/probleme/" if game in host.state["games"] and not ask.get("topic") else None
        return f"/jocuri/{p.game}/probleme/" + ("" if p.gone else f"{p.id}/")

    host.answer("forum.home", home)
    host.answer("account.forget", lambda user_id: service.forget(db, int(user_id)))
    host.answer("account.export", lambda user_id: service.export(db, int(user_id)))
    host.answer("account.join", lambda ask: service.join_members(ask["s"], ask["old"], ask["new"]))
    host.answer("audit.acts", lambda _key=None: {"playhub-issues.hide": "Problem hidden", "playhub-issues.show": "Problem shown again"})
    host.answer("audit.names", web.names(host))

    @host.context
    def _problems(request: Any) -> dict[str, Any]:
        return {"problems": web.Shown(request)}

    host.answer("playhub.counted", lambda ask: service.listing(db, ask["game"])[1] if ask["page"] == "probleme" else None)
    host.answer("playhub.erase", lambda user_id: service.erase(db, int(user_id)))
    host.mount(web.router)
