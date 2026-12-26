"""What a game's answer says, made safe to keep: every text plain text of a bounded length, every version, day and step of the
shape it should have. Only the fields named here are looked at: anything else a source may ever send is not even read.

A kind not known is left out: a report about somebody (``abuse``) would not be taken even if a game sent it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from nest_releases.form import line, paragraphs

FORMAT = 1
STEPS = {"new": "sent", "seen": "seen", "planned": "working", "fixed": "fixed", "wontfix": "no_fault", "duplicate": "duplicate"}
PROBLEMS, IDEAS = {"bug", "other"}, {"idea"}
TITLE, TEXT, REASON, ANSWERS = 200, 6000, 500, 50
_KEY = re.compile(r"[a-z0-9_-]{1,40}")
_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}")
_LANGUAGE = re.compile(r"[a-z]{2,3}")


class NotAnAnswer(ValueError):
    pass


@dataclass(frozen=True)
class One:
    number: int
    kind: str
    title: dict[str, str]
    text: str
    category: str
    category_title: dict[str, str]
    step: str
    days: dict[str, str]
    sent: str
    found_in: str = ""
    fixed_in: str = ""
    reason: str = ""
    same_as: int | None = None
    answers: tuple[dict[str, str], ...] = ()


@dataclass
class Page:
    ones: list[One] = field(default_factory=list)
    broken: set[int] = field(default_factory=set)  # there, but not to be used: what was told of them before stays
    following: int = 0


def _said(value: Any, most: int) -> dict[str, str]:
    """A text by language."""
    if not isinstance(value, dict):
        return {}
    found = {k: line(v, most) for k, v in list(value.items())[:12] if isinstance(k, str) and _LANGUAGE.fullmatch(k)}
    return {k: v for k, v in found.items() if v}


def _day(value: Any) -> str:
    """A day that has come (tomorrow's too: the two clocks may differ): one to come would keep it first in every list."""
    try:
        d = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return ""
    return d.isoformat() if d and d.year >= 2000 and d <= date.today() + timedelta(days=1) else ""


def _version(value: Any) -> str:
    return value if isinstance(value, str) and _VERSION.fullmatch(value) else ""


def _number(value: Any) -> int:
    return value if type(value) is int and 0 < value < 2**31 else 0


def one(raw: dict[str, Any], number: int, categories: dict[str, dict[str, str]]) -> One | None:
    kind, status, title, sent = raw.get("kind"), raw.get("status"), _said(raw.get("title"), TITLE), _day(raw.get("sent"))
    if not isinstance(kind, str) or kind not in PROBLEMS | IDEAS or not isinstance(status, str) or status not in STEPS or not title or not sent:
        return None
    days = raw.get("steps") if isinstance(raw.get("steps"), dict) else {}
    category = raw.get("category") if isinstance(raw.get("category"), str) and raw["category"] in categories else ""
    answers = raw.get("answers") if isinstance(raw.get("answers"), list) else []
    said = [{"day": _day(a.get("day")), "text": paragraphs(a.get("text"), TEXT)} for a in answers[-ANSWERS:] if isinstance(a, dict)]
    return One(
        number=number, kind=kind, title=title, text=paragraphs(raw.get("text"), TEXT), category=category,
        category_title=categories.get(category, {}), step=STEPS[status], sent=sent,
        days={STEPS[k]: d for k, v in days.items() if k in STEPS and (d := _day(v))},
        found_in=_version(raw.get("found_in")), fixed_in=_version(raw.get("fixed_in")) if status == "fixed" else "",
        reason=line(raw.get("reason"), REASON) if status == "wontfix" else "",
        same_as=(_number(raw.get("duplicate_of")) or None) if status == "duplicate" else None,
        answers=tuple(a for a in said if a["text"] and a["day"]),
    )  # fmt: skip


def page(body: bytes) -> Page:
    """One answer; NotAnAnswer when the whole is none (then nothing of it is taken, and nothing is withdrawn)."""
    try:
        raw = json.loads(body)
    except (ValueError, RecursionError):
        raise NotAnAnswer("it is no JSON") from None
    if not isinstance(raw, dict) or raw.get("format") != FORMAT or not isinstance(raw.get("issues"), list):
        raise NotAnAnswer("it is no list of problems")
    following = raw.get("next", 0)
    if type(following) is not int or not 0 <= following < 2**31:
        raise NotAnAnswer("it does not say where it goes on")
    labels = raw.get("categories") if isinstance(raw.get("categories"), dict) else {}
    categories = {k: t for k, v in list(labels.items())[:60] if isinstance(k, str) and _KEY.fullmatch(k) and (t := _said(v, 60))}
    out = Page(following=following)
    for x in raw["issues"]:
        number = _number(x.get("id")) if isinstance(x, dict) else 0
        if not number:
            raise NotAnAnswer("a problem in it has no number")  # (which one it is cannot be told: none is taken for withdrawn)
        found = one(x, number, categories)
        if found is not None:
            out.ones.append(found)
        elif isinstance(x.get("kind"), str) and x["kind"] in PROBLEMS | IDEAS:
            out.broken.add(number)
    return out
