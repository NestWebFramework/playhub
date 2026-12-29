"""The addresses of the modules under PlayHub's that PlayHub answers itself. The modules come before this one, for it needs
them, so their own answer would be given first: what is asked there is led here, inside the server (the address stays). And the
forum's own list in the panel leads to the one by game (playhub-team, "Forum")."""

from __future__ import annotations

import re
from typing import Any

from starlette.responses import RedirectResponse

UNREAD = ("/mesaje/unread", "/clopotel/unread")  # the messages know of their own alone; the bell is asked in the same question
PERSON = re.compile(r"/forum/u/(\d+)/?")  # one page for each member, with what they wrote everywhere


LIST, SECTIONS = "/admin/forum", "/admin/playhub-team/forum"


class Roads:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD") and scope["path"].rstrip("/") == LIST:
            await self.sections(scope, receive, send)
            return
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD") and (there := led(scope["path"])):
            scope = {**scope, "path": there, "raw_path": there.encode()}
        await self.app(scope, receive, send)

    async def sections(self, scope: Any, receive: Any, send: Any) -> None:
        """The forum's own list of boards, where one may open it: the sections' page instead. To anybody else, what they are answered anyway."""
        opens = False

        async def told(message: Any) -> None:
            nonlocal opens
            if message["type"] == "http.response.start" and message["status"] == 200:
                opens = True
            if not opens:
                await send(message)

        await self.app(scope, receive, told)
        if opens:
            await RedirectResponse(SECTIONS, status_code=303)(scope, receive, send)


def led(path: str) -> str:
    if path == UNREAD[0]:
        return UNREAD[1]
    found = PERSON.fullmatch(path) if path.startswith("/forum/u/") else None
    return f"/membri/{found[1]}/forum" if found else ""
