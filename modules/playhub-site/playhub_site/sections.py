"""The forum's sections, by zone: in each game the same five, in the same order, and under them whatever the owner added; in the
common zone, those of games.yml and the added. And what the owner chose of each in the panel (the module playhub-team, "Forum"):
who sees it, and the few words of one that has pages of its own. Kept in the workspace, beside the levels' note; every
worker reads it again once it changed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIVE = {"intrebari": "ask", "ghiduri": "way", "propuneri": "idea", "probleme": "hammer", "caut-jucatori": "folk"}  # each with its sign
COMMON = {"istoria-noastra": "book", "firul-povestii": "way", "playhub-propuneri": "idea", "despre-playhub": "ask"}
ADDED = "forum"  # the sign of one the owner added
WHO = ("public", "members", "players", "team")


def sign(slug: str, game: str) -> str:
    return FIVE.get(slug.removeprefix(f"{game}-"), ADDED) if game else COMMON.get(slug, ADDED)


def level_of(who: str, game: str) -> str:
    """The level of the ones chosen, in a zone ("": the common one, that has no players of its own)."""
    if who in ("public", "members"):
        return who
    return (f"game:{game}" if game else "members") if who == "players" else (f"team:{game}" if game else "team")


def who_of(level: str) -> str:
    return {"game": "players"}.get(kind := level.partition(":")[0], kind)


class Chosen:
    """What was chosen: {section: {"who", "game" (of one added), "about", "before": {"level", "at"}}}."""

    def __init__(self, path: Path) -> None:
        self._path, self._read, self._said = path, (0, 0), {}

    def stamp(self) -> tuple[int, int]:
        """Another once the file is another."""
        try:
            found = self._path.stat()
        except FileNotFoundError:
            return (0, 0)
        return found.st_mtime_ns, found.st_ino

    def all(self) -> dict[str, dict[str, Any]]:
        now = self.stamp()
        if now != self._read:
            self._said = json.loads(self._path.read_text(encoding="utf-8")) if now != (0, 0) else {}
            self._read = now
        return self._said

    def of(self, slug: str) -> dict[str, Any]:
        return self.all().get(slug, {})

    def keep(self, slug: str, one: dict[str, Any] | None) -> None:
        """(``Levels`` holds the lock.) None: the section is no more."""
        said = {**self.all(), slug: one}
        if one is None:
            del said[slug]
        made = self._path.with_name(f"{self._path.name}.new")
        made.write_text(json.dumps(said, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        made.replace(self._path)
