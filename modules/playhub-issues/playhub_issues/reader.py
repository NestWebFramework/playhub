"""Each source read whole, page after page: only the games of games.yml, at the address the vouch module knows them by, signed
with the key shared with them; no redirect followed, no private network unless the operator says so, a bounded size and time
(nest_releases.net). A game that is away, slow, or answers with something else changes nothing here."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from nest_releases import net

from . import service
from .told import NotAnAnswer, One, page

log = logging.getLogger("playhub.issues")
MOST, SECONDS, PAGES, ALL = 4 * 2**20, 20.0, 50, 5000
FEED = "/_feed/v1"


@dataclass(frozen=True)
class Source:
    site: str  # its name in vouch_from
    path: str  # where the game has its issues module
    game: str


def sources(games: list[dict[str, Any]]) -> list[Source]:
    """games.yml: a game's ``issues``: {a world of its accounts: the address of its issues there}."""
    return [Source(site, str(path).rstrip("/"), g["slug"]) for g in games if g.get("playable") for site, path in (g.get("issues") or {}).items()
            if site in (g.get("accounts") or ())]  # fmt: skip


class Reader:
    def __init__(self, host: Any, listed: list[Source]) -> None:
        self.host, self.listed, self.stopping = host, listed, threading.Event()
        self.said: dict[str, str] = {}  # what was wrong at the last reading of each, said once in the log

    def round(self) -> None:
        service.keep_only(self.host, {s.site for s in self.listed})
        for source in self.listed:
            if self.stopping.is_set():
                return
            try:
                self.read(source)
                wrong = ""
            except (net.Refused, NotAnAnswer) as e:
                wrong = str(e)
            except Exception:  # one source never ends the rounds
                log.exception("%s could not be read", source.site)
                continue
            if wrong != self.said.get(source.site, ""):
                if wrong:
                    log.warning("the problems of %s were not read: %s What it told before stays.", source.site, wrong)
                else:
                    log.info("the problems of %s are read again", source.site)
                self.said[source.site] = wrong

    def read(self, source: Source) -> None:
        ones: dict[int, One] = {}  # each number once, whatever a game says
        broken: set[int] = set()
        after, end = 0, time.monotonic() + SECONDS * 10
        for _ in range(PAGES):
            got = page(self._get(source, after))
            ones |= {x.number: x for x in got.ones}
            broken |= got.broken
            if len(ones) + len(broken) > ALL:
                break
            if not got.following:
                service.take(self.host, source, list(ones.values()), broken, stop=self.stopping.is_set)
                return
            if got.following <= after or time.monotonic() > end or self.stopping.is_set():
                raise NotAnAnswer("it does not come to an end")
            after = got.following
        raise NotAnAnswer("it is too long")

    def _get(self, source: Source, after: int) -> bytes:
        ask = self.host.lookup("vouch.call", {"site": source.site, "path": source.path + FEED + (f"?after={after}" if after else "")})
        if ask is None:
            raise NotAnAnswer("it is not open in vouch_from, or has no key.")
        private = bool(self.host.settings.get("private_networks"))
        return net.get(ask["url"], most=MOST, seconds=SECONDS, private=private, accept="application/json", also=ask["headers"]).body
