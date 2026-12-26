"""The games (games.yml), how their worlds are, and what every template knows of them (``playhub``)."""

from __future__ import annotations

import json
import logging
import socket
import threading
from contextlib import suppress
from datetime import datetime
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml
from nest_auth import current_user, known_as
from nest_forum import service as forum
from nest_hub.lines import face
from nest_vouch import identities

from nest import translator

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


def load(path: Path, moved: dict[str, str]) -> list[dict[str, Any]]:
    games = yaml.safe_load(path.read_text(encoding="utf-8"))["games"]
    for g in games:
        if (world := g.get("world")) and (base := moved.get(g["slug"])):
            for key in ("play", "status"):
                parts = urlsplit(base)
                world[key] = urlunsplit((parts.scheme, parts.netloc, urlsplit(world[key]).path, "", ""))
    return games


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


class Shown:
    """``playhub`` in every template."""

    def __init__(self, request: Any, host: Any, games: list[dict[str, Any]], worlds: Worlds) -> None:
        self._request, self._host, self._games, self._worlds = request, host, games, worlds
        self._db = host.bound("nest.db")

    @property
    def _locale(self) -> str:
        return translator(self._request).locale

    @property
    def games(self) -> list[dict[str, Any]]:
        return [self._game(g) for g in self._games]

    def game(self, slug: str) -> dict[str, Any] | None:
        return next((self._game(g) for g in self._games if g["slug"] == slug), None)

    def _game(self, g: dict[str, Any]) -> dict[str, Any]:
        world = g.get("world")
        return {
            **g,
            "short": words(g["short"], self._locale),
            "text": words(g["text"], self._locale),
            "world": world,
            "open": self._worlds.open.get(g["slug"]) if world else None,
        }

    def colour(self, *texts: Any) -> str:
        """The game something is about: named by its slug at the beginning of a word (a sign-in site's),
        or by its title in a topic's. "playhub" when none is."""
        said = " ".join(str(t or "") for t in texts).casefold()
        return next((g["slug"] for g in self._games if g["title"].casefold() in said), "playhub")

    def letter(self, name: str) -> str:
        """What stands for a person in place of a picture, as in the rooms."""
        return face(name, "")["letter"]

    def talk(self, n: int = 4) -> list[dict[str, Any]]:
        """The last words, of the rooms and of the forum, as far as the reader may read them."""
        out = [
            {
                "title": m["title"],
                "text": f"{m['name']}: {m['text']}",
                "href": m["href"],
                "colour": m["colour"],
                "at": _naive(m["at"]),
            }
            for m in self._host.lookup("hub.latest", self._request) or []
        ]
        base = self._request.app.state.nest.module_url("forum")
        out += [
            {
                "title": t.title,
                "text": b.title,
                "href": f"{base}/t/{t.id}/{t.slug}",
                "colour": self.colour(t.title),
                "at": t.last_post_at,
            }
            for t, b in self.topics(n)
        ]
        return sorted(out, key=lambda x: x["at"], reverse=True)[:n]

    def topics(self, n: int = 20) -> list[Any]:
        return forum.latest_topics(self._db, n)

    def boards(self) -> list[Any]:
        return [r.board for r in forum.boards(self._db) if not r.board.archived]

    def names(self, ids: list[int]) -> dict[int, str]:
        found = known_as(self._request.app.state.nest, self._db, [i for i in set(ids) if i])
        return {i: u.name or "?" for i, u in found.items()}  # never an email

    def linked(self) -> list[Any]:
        user = current_user(self._request)
        return identities(self._db, user.id) if user else []


def _naive(at: str) -> datetime:
    """A message's time as the databases keep theirs: UTC, without saying so."""
    return datetime.fromisoformat(at.replace("Z", "+00:00")).replace(tzinfo=None)
