"""The team's own news, written by those who may in each zone: a title, a line, the text, and their English beside them. They
are the site's news (the content module, ``noutate``): the owner finds the same ones there."""

from __future__ import annotations

import html
import re
from typing import Any

from fastapi import HTTPException
from nest_auth import act
from nest_content import EntryData
from nest_content import service as content
from nest_content.models import EntryText

from .roles import scope_of

KIND, SUBJECT = "noutate", "content.entry"
TITLE, SHORT, BODY = 160, 400, 20_000  # characters
_PARAGRAPH = re.compile(r"<p>(.*?)</p>", re.S)


def zones(user: Any, games: list[str]) -> list[str]:
    """Where they write news: "" for all of PlayHub, and the games' slugs."""
    return [z for z in ("", *games) if user.can_in(scope_of(z), "team.news")]


def markup(text: str) -> str:
    """Plain words as the page's paragraphs: an empty line begins another."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")) if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in parts)


def plain(body: str) -> str | None:
    """The words of such paragraphs; None for a text with more in it (made in the panel's Content): it is changed there."""
    if not body.strip():
        return ""
    rest = _PARAGRAPH.sub("", body)
    parts = [re.sub(r"<br\s*/?>\s*", "\n", p) for p in _PARAGRAPH.findall(body)]
    if rest.strip() or any(re.search(r"<[a-zA-Z/!]", p) for p in parts):
        return None
    return "\n\n".join(html.unescape(p) for p in parts)


class News:
    def __init__(self, host: Any) -> None:
        self._host = host

    @property
    def _db(self) -> Any:
        return self._host.bound("nest.db")

    def zone(self, e: Any) -> str:
        return str((e.fields or {}).get("joc") or "")

    def all(self, mine: list[str], most: int = 100) -> list[Any]:
        rows, _total = content.listing(self._db, types=[KIND], per_page=500)
        return [e for e in rows if self.zone(e) in mine][:most]

    def one(self, number: int, mine: list[str]) -> Any:
        e = content.entry(self._db, number) if number < 2**31 else None
        if e is None or e.type != KIND or e.status != "published" or self.zone(e) not in mine:
            raise HTTPException(404)
        return e

    def english(self, e: Any) -> dict[str, str]:
        """What is written of it in English."""
        with self._db.session() as s:
            t = s.get(EntryText, (e.id, "en"))
            return {k: getattr(t, k) or "" for k in ("title", "excerpt", "body", "slug")} if t is not None else {}

    def form(self, e: Any) -> dict[str, str] | None:
        """What its form begins with; None when it, or its English, has more in it than words."""
        en = self.english(e)
        body, body_en = plain(e.body or ""), plain(en.get("body", ""))
        if body is None or body_en is None:
            return None
        return {"title": e.title, "excerpt": e.excerpt or "", "body": body, "title_en": en.get("title", ""),
                "excerpt_en": en.get("excerpt", ""), "body_en": body_en}  # fmt: skip

    def save(self, request: Any, user: Any, e: Any, zone: str, said: dict[str, str]) -> Any:
        """Written, or written again (``e``); in the log. The address stays as it was first made."""
        registry, search = self._host.host_of("content").state["types"], self._host.bound("nest.search")
        fields = {**(e.fields or {}), "joc": zone} if e is not None else {"joc": zone}
        data = EntryData(type=KIND, title=said["title"], body=markup(said["body"]), excerpt=said["excerpt"], status="published",
                         slug=e.slug if e is not None else "", fields={k: v for k, v in fields.items() if v}, author_id=user.id,
                         published_at=e.published_at if e is not None else None)  # fmt: skip
        target = f"content.entry:{e.id}" if e is not None else KIND
        with act(request, user, "team.news", target, scope=scope_of(zone), before=e.title if e else "", after=said["title"], ask_why=False) as a:
            kept = content.save_entry(self._db, search, registry, data, existing_id=e.id if e is not None else None)
            a.done(after=said["title"], target=f"content.entry:{kept.id}")
        there, was = bool(said["title_en"]), self.english(kept)
        form = {"tr_en_title": said["title_en"], "tr_en_excerpt": said["excerpt_en"] if there else "", "tr_en_body": markup(said["body_en"]) if there else "",
                "tr_en_slug": was.get("slug", "") if there else "", "tr_en_present": "1", "tr_en_current": "1"}  # fmt: skip
        self._host.lookup("translations.save", {"subject": SUBJECT, "id": kept.id, "form": form})
        return kept

    def remove(self, request: Any, user: Any, e: Any) -> None:
        with act(request, user, "team.news", f"content.entry:{e.id}", scope=scope_of(self.zone(e)), before=e.title, ask_why=False):
            content.trash_entry(self._db, self._host.bound("nest.search"), e.id)
