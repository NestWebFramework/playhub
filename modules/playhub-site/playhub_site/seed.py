"""The first texts, put in place at the first start: the pages and the news of site/ro (their English in
site/en) and the forum's boards. Each kind once: what the team then changes, or takes away, in the admin panel
is never written over. (To have a new text put in, name its kind no longer in the workspace's playhub-site.json.)"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from nest_content import EntryData
from nest_content import service as content
from nest_forum import service as forum

KINDS = {"pagina": "/{}/", "noutate": "/noutati/{}/"}


def read(path: Path) -> tuple[dict[str, Any], str]:
    _, front, body = path.read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(front) or {}, body.strip()


def run(host: Any, root: Path) -> None:
    note = Path(host.workspace) / "playhub-site.json"
    done = json.loads(note.read_text(encoding="utf-8")) if note.is_file() else []
    for kind in (*KINDS, "boards"):
        if kind in done:
            continue
        _boards(host, root) if kind == "boards" else _entries(host, root, kind)
        done.append(kind)
        note.write_text(json.dumps(done), encoding="utf-8")
        host.log.info("put in place at the first start: %s", kind)


def _boards(host: Any, root: Path) -> None:
    for n, b in enumerate(yaml.safe_load((root / "games.yml").read_text(encoding="utf-8"))["boards"]):
        forum.ensure_board(host.bound("nest.db"), b["title"], slug=b["slug"], description=b["about"], position=n)


def _entries(host: Any, root: Path, kind: str) -> None:
    db, registry = host.bound("nest.db"), host.host_of("content").state["types"]
    for path in sorted((root / "site" / "ro" / kind).glob("*.html")):
        if content.entry_by_path(db, KINDS[kind].format(path.stem), include_unpublished=True):
            continue  # a start cut short put it there
        meta, body = read(path)
        when = meta.get("date")
        entry = content.save_entry(db, host.bound("nest.search"), registry, EntryData(
            type=kind, title=meta["title"], body=body, slug=path.stem, status="published",
            excerpt=meta.get("excerpt", ""), fields=meta.get("fields") or {}, keep_slug=True,
            published_at=datetime(when.year, when.month, when.day, 5) if when else datetime.now(UTC).replace(tzinfo=None)))  # fmt: skip
        english = root / "site" / "en" / kind / path.name
        if english.is_file():
            meta, body = read(english)
            text = {"title": meta["title"], "slug": path.stem, "excerpt": meta.get("excerpt", ""), "body": body}
            host.lookup("translations.save", {
                "subject": "content.entry", "id": entry.id,
                "form": {f"tr_en_{k}": v for k, v in text.items()} | {"tr_en_present": "1", "tr_en_current": "1"}})  # fmt: skip
