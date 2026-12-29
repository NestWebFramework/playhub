"""The games (games.yml), how their worlds are, and their guides' pages."""

from __future__ import annotations

import json
import logging
import socket
import threading
from contextlib import suppress
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml

from .levels import spread

log = logging.getLogger("playhub")
WAIT = 3  # seconds a world has to answer
WHOLE = 8  # and to finish: one that dribbles its answer is hung up on
MOST = 65536  # bytes of its answer read


def words(text: Any, locale: str) -> Any:
    """A text of games.yml in the page's language."""
    return (text.get(locale) or text.get("ro")) if isinstance(text, dict) else text


def elsewhere(text: str) -> dict[str, str]:
    """The setting world_urls: "voievodate = http://127.0.0.1:8541" → {game: address}."""
    pairs = (part.partition("=") for part in text.replace(";", "\n").splitlines())
    return {slug.strip(): url.strip().rstrip("/") for slug, eq, url in pairs if eq and url.strip()}


def load(path: Path, moved: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The games, and the places of the site (levels.spread)."""
    said = yaml.safe_load(path.read_text(encoding="utf-8"))
    games = said["games"]
    for g in games:
        if (world := g.get("world")) and (base := moved.get(g["slug"])):
            for key in ("play", "status"):
                parts = urlsplit(base)
                world[key] = urlunsplit((parts.scheme, parts.netloc, urlsplit(world[key]).path, "", ""))
    for g in games:  # those of its places that open with the game: its forum says so beforehand
        g["later"] = {} if g.get("playable") else {p["at"].partition("}-")[2]: p for p in said.get("places") or () if p.get("when") == "playable"}
    return games, spread(said.get("places"), games)


def guide(path: Path, games: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, str]]:
    """The guides' pages by (host, the last word of the address), as cards for the rooms."""
    titles = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {
        (urlsplit(g["guide"]).hostname or "", page): {
            "title": title, "note": f"din ghidul jocului {g['title']}", "colour": g["slug"]}
        for g in games if g.get("guide") for page, title in titles.get(g["slug"], {}).items()
    }  # fmt: skip


def _get(url: str) -> bytes:
    """What an address of games.yml answers: that address alone (sent elsewhere, it is not followed), within WHOLE."""
    parts = urlsplit(url)
    world = (HTTPSConnection if parts.scheme == "https" else HTTPConnection)(parts.netloc, timeout=WAIT)
    try:
        world.connect()
        line = world.sock

        def hang_up() -> None:
            with suppress(OSError):
                socket.socket.shutdown(line, socket.SHUT_RDWR)

        late = threading.Timer(WHOLE, hang_up)
        late.daemon = True
        late.start()
        try:
            world.request("GET", parts.path or "/", headers={"User-Agent": "playhub", "Accept": "application/json"})
            answer = world.getresponse()
            if answer.status != 200:
                raise ValueError(answer.status)
            return answer.read(MOST)
        finally:
            late.cancel()
    finally:
        world.close()


class Worlds:
    """Whether each game's world is open, as it said last. Its answer is only read for that."""

    def __init__(self, games: list[dict[str, Any]]) -> None:
        self.asked = {g["slug"]: g["world"]["status"] for g in games if g.get("world")}
        self.open: dict[str, bool | None] = {}  # none: it does not answer

    def ask(self) -> None:
        for slug, url in self.asked.items():
            self.open[slug] = self._one(url)

    @staticmethod
    def _one(url: str) -> bool | None:
        try:
            worlds = json.loads(_get(url))["worlds"]
            live = [w for w in worlds if w.get("mode", "live") == "live"]
            return any(w.get("open") is True for w in live)
        except Exception as e:  # noqa: BLE001 - away, or an answer that is none: the site goes on
            log.info("a world did not say how it is: %s", type(e).__name__)
            return None
