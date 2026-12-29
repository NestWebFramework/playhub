"""The first texts, put in place at the first start: the pages and the news of site/ro (their English in site/en) and the
forum's boards (games.yml, places). Each once: what the team then changes, or takes away, in the admin panel is never
written over. (To have one put in again, take its name out of the workspace's playhub-site.json.) A game that opens gets
the boards it lacks at the next start.

A page nobody has touched in the admin panel follows its file, so an upgrade brings its new words; and a workspace of before the games' zones (three boards for all the
games) has its topics moved to their game's boards, once."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from nest_content import EntryData
from nest_content import service as content
from nest_forum import finding, moderation
from nest_forum import service as forum
from nest_forum.models import Topic
from nest_translations import service
from sqlalchemy import select

KINDS = {"pagina": "/{}/", "noutate": "/noutati/{}/"}
OLD_BOARDS = {"propuneri": "propuneri", "ghiduri-si-povesti": "ghiduri", "caut-jucatori": "caut-jucatori"}
WAITS = "asteapta:"  # noted of a page changed in the panel that a version brought new words for
ENGLISH = {"confidentialitate": "71e563af2134d279"}  # the print of the English put in place before those were noted (0.1.3)
OLD_NEWS = "/noutati/voievodate-0-232-11/"  # the game tells its releases itself


def read(path: Path) -> tuple[dict[str, Any], str]:
    _, front, body = path.read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(front) or {}, body.strip()


def run(host: Any, root: Path, levels: Any) -> None:
    note = Path(host.workspace) / "playhub-site.json"
    done = json.loads(note.read_text(encoding="utf-8")) if note.is_file() else []

    def noted(name: str) -> None:
        done.append(name)
        note.write_text(json.dumps(done), encoding="utf-8")
        host.log.info("put in place: %s", name)

    for kind in KINDS:
        if kind not in done:
            _entries(host, root, kind)
            noted(kind)
    _follow(host, root, done, noted)
    for n, (at, p) in enumerate(levels.places.items()):
        if at.startswith("forum:") and at not in done and not p.get("page"):  # (one with pages of its own is made by the module that keeps it)
            _board(host, levels, n, at.partition(":")[2], p)
            noted(at)
    if "boards" in done and "zones" not in done:
        _old(host, levels)
    if "zones" not in done:
        noted("zones")
    if "questions-first" not in done:
        _questions_first(host, levels)
        noted("questions-first")


# --- the boards ---------------------------------------------------------------------------------


def _board(host: Any, levels: Any, position: int, slug: str, p: dict[str, Any]) -> None:
    db = host.bound("nest.db")
    if forum.board(db, slug) is not None:
        return
    game = levels.games.get(p["game"])
    forum.ensure_board(
        db,
        p["title"].replace("{title}", game["title"] if game else ""),
        slug=slug,
        description=p.get("about", ""),
        position=position,
        group=p["game"] or "playhub",
        statuses=p.get("statuses"),
        notice=p.get("notice"),
        support=p.get("support"),
    )


def _questions_first(host: Any, levels: Any) -> None:
    """The questions' board came after the guides' (0.2.2) and stood behind it where that was there already: before it, once."""
    db = host.bound("nest.db")
    for game in levels.games:
        ask, way = forum.board(db, f"{game}-intrebari"), forum.board(db, f"{game}-ghiduri")
        if ask is not None and way is not None and ask.position >= way.position:
            forum.update_board(db, ask.id, title=ask.title, description=ask.description, position=way.position - 1)


def _old(host: Any, levels: Any) -> None:
    """The three boards all the games had: each topic goes to the same board of the game its title names (else of the first
    game), and a board left empty goes."""
    db, first = host.bound("nest.db"), next(iter(levels.games))
    for old, new in OLD_BOARDS.items():
        if (b := forum.board(db, old)) is None:
            continue
        with db.session() as s:
            topics = s.execute(select(Topic.id, Topic.title).where(Topic.board_id == b.id)).all()
        for number, title in topics:
            named = next((slug for slug, g in levels.games.items() if g["title"].casefold() in title.casefold()), first)
            if (p := levels.places.get(f"forum:{named}-propuneri")) is not None:
                _board(host, levels, 0, f"{named}-propuneri", p)  # (its topics are proposals from then on: Nest's proposals takes the board over)
            to = forum.board(db, f"{named}-{new}") or forum.board(db, f"{named}-propuneri")
            if to is not None:
                moderation.move(db, number, to.id)
        if forum.reach(db, b.id) == {"boards": 1, "topics": 0, "posts": 0}:
            forum.delete_board(db, b.id)
    finding.reindex(host.bound("nest.search"), db, "/forum")
    e = content.entry_by_path(db, OLD_NEWS, include_unpublished=True)
    if e is not None and not content.revisions(db, e.id):
        content.delete_entry(db, host.bound("nest.search"), e.id)


# --- the pages and the news ---------------------------------------------------------------------


def _data(path: Path, kind: str) -> EntryData:
    meta, body = read(path)
    when = meta.get("date")
    return EntryData(
        type=kind, title=meta["title"], body=body, slug=path.stem, status="published",
        excerpt=meta.get("excerpt", ""), fields=meta.get("fields") or {}, keep_slug=True,
        published_at=datetime(when.year, when.month, when.day, 5) if when else datetime.now(UTC).replace(tzinfo=None))  # fmt: skip


def _english(host: Any, root: Path, kind: str, name: str, number: int) -> None:
    path = root / "site" / "en" / kind / name
    if path.is_file():
        meta, body = read(path)
        text = {"title": meta["title"], "slug": path.stem, "excerpt": meta.get("excerpt", ""), "body": body}
        host.lookup("translations.save", {
            "subject": "content.entry", "id": number,
            "form": {f"tr_en_{k}": v for k, v in text.items()} | {"tr_en_present": "1", "tr_en_current": "1"}})  # fmt: skip


def _entries(host: Any, root: Path, kind: str) -> None:
    db, registry = host.bound("nest.db"), host.host_of("content").state["types"]
    for path in sorted((root / "site" / "ro" / kind).glob("*.html")):
        if content.entry_by_path(db, KINDS[kind].format(path.stem), include_unpublished=True):
            continue  # a start cut short put it there
        entry = content.save_entry(db, host.bound("nest.search"), registry, _data(path, kind))
        _english(host, root, kind, path.name, entry.id)


def _follow(host: Any, root: Path, done: list[str], noted: Any) -> None:
    """A page nobody has changed in the admin panel is as its file has it now, its English too. What was last put in place is
    noted by its print: a page that no longer has it was changed by somebody, even one whose account is gone since. Such a
    page keeps its words; that it lacks new ones is noted, for the panel to say (``waiting``)."""
    db, registry = host.bound("nest.db"), host.host_of("content").state["types"]

    def known(mark: str) -> str | None:
        return next((d.removeprefix(mark) for d in reversed(done) if d.startswith(mark)), None)

    def waits(stem: str, new: str) -> None:
        if not any(d.startswith(f"{WAITS}{stem}:{new}:") for d in done):
            noted(f"{WAITS}{stem}:{new}:{datetime.now(UTC).replace(tzinfo=None).isoformat(timespec='seconds')}")

    for path in sorted((root / "site" / "ro" / "pagina").glob("*.html")):
        e = content.entry_by_path(db, KINDS["pagina"].format(path.stem), include_unpublished=True)
        if e is None or e.status != "published":
            continue
        data, mark = _data(path, "pagina"), f"pagina:{path.stem}:"
        new, last = content.sanitize(data.body), known(mark)
        if e.body != new and (e.author_id or any(r.author_id for r in content.revisions(db, e.id)) or last not in (None, _print(e.body))):
            if last != _print(new):
                waits(path.stem, _print(new))
            continue
        if new != e.body:
            content.save_entry(db, host.bound("nest.search"), registry, data, existing_id=e.id)
        if last != _print(new):
            noted(mark + _print(new))
        there = root / "site" / "en" / "pagina" / path.name
        if not there.is_file():
            continue
        mark, new = f"pagina-en:{path.stem}:", content.sanitize(read(there)[1])
        now, last = _in_english(host, e.id), known(mark) or ENGLISH.get(path.stem)
        if now not in ("", new) and last != _print(now):
            if last != _print(new):
                waits(path.stem, _print(new))
            continue
        if now != new:
            _english(host, root, "pagina", path.name, e.id)
        if known(mark) != _print(new):
            noted(mark + _print(new))


def _in_english(host: Any, number: int) -> str:
    """A page's English as it is now; "" when it has none."""
    translations = host.host_of("translations")
    row = service.texts(host.bound("nest.db"), translations.state["kinds"]["content.entry"], number).get("en")
    return content.sanitize(row.body or "") if row is not None else ""


def waiting(host: Any) -> list[tuple[str, str]]:
    """The pages changed in the panel that a version brought new words for, until each is saved again there: its title, and the
    file that has them."""
    note, out = Path(host.workspace) / "playhub-site.json", {}
    for d in json.loads(note.read_text(encoding="utf-8")) if note.is_file() else []:
        if d.startswith(WAITS):
            stem, _new, at = d.removeprefix(WAITS).split(":", 2)
            e = content.entry_by_path(host.bound("nest.db"), KINDS["pagina"].format(stem))
            out.pop(stem, None)
            if e is not None and e.updated_at < datetime.fromisoformat(at):
                out[stem] = (e.title, f"site/ro/pagina/{stem}.html")
    return list(out.values())


def _print(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16]
