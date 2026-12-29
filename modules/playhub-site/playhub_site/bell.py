"""The bell: what all the modules have to tell the one signed in, in one list and one number (``bell.rows``, ``bell.count``,
``bell.seen``: their shapes are in the README of Nest's meetings). Each module says only what this reader may read now; here
nothing is kept."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from nest_auth import active_user, icons_of, place_memo

from nest import translator

from .talks import HERE

MOST = 30  # rows on the page
KEPT = timedelta(days=30)  # as the privacy page says
SIGNS = {"taverna": "mug", "voievodate-ajutor": "ask"}  # the rooms with a sign of their own


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def count(request: Any, user: Any) -> int:
    """How many are new, asked once in a request however many places show it."""
    kept = getattr(request.state, "playhub_bell", None)
    if kept is None or kept[0] != user.id:
        said = request.app.state.nest.gather("bell.count", {"user": user, "memo": place_memo(request)})
        kept = request.state.playhub_bell = (user.id, sum(int(n or 0) for n in said))
    return kept[1]


def waiting(host: Any, user_id: int) -> int:
    """How many are new for an account, whoever asks: the game it came from, once they agreed (``vouch.waits``)."""
    user = active_user(host.bound("nest.db"), user_id)
    return sum(int(n or 0) for n in host.gather("bell.count", {"user": user, "memo": {}})) if user else 0


def opened(request: Any, user: Any, levels: Any) -> list[dict[str, Any]]:
    """The rows, the newest first; what they tell is no longer new once they are read here (what comes meanwhile is). Each with
    ``icon``, ``sign`` and ``colour`` (what stands beside it), ``ago`` (when) and ``module``."""
    nest, now = request.app.state.nest, _now()
    ask = {"user": user, "language": translator(request).locale, "limit": MOST, "memo": place_memo(request)}
    rows = sorted((r for some in nest.gather("bell.rows", ask) for r in some or () if r["at"] > now - KEPT), key=lambda r: r["at"], reverse=True)[:MOST]
    if not request.headers.get("sec-purpose", "").startswith("prefetch"):  # (a browser that only gets it ready has shown it to nobody)
        nest.gather("bell.seen", {"user": user, "at": now})
        request.state.playhub_bell = None
    icons = icons_of(request, {r["by"] for r in rows if r["by"]})
    return [{**r, **_beside(r, levels), "icon": icons.get(r["by"]), "ago": ago(request, r["at"], now)} for r in rows]


def _beside(row: dict[str, Any], levels: Any) -> dict[str, str]:
    module, words = row["kind"].partition(".")[0], row["href"].partition("?")[0].strip("/").split("/")
    if module == "meetings":
        return {"module": module, "sign": "mug", "colour": "playhub"}
    if module == "hub":
        slug = words[1] if len(words) > 1 else ""
        return {"module": module, "sign": SIGNS.get(slug, "talk"), "colour": levels.zone(f"hub:{slug}") or "playhub"}
    return {"module": module, "sign": "forum", "colour": "playhub"}


def ago(request: Any, at: datetime, now: datetime) -> str:
    """How long since, in words: minutes and hours of today, yesterday, then the day."""
    _, ngettext = translator(request).scoped("playhub-site")
    minutes, then, today = max(0, int((now - at).total_seconds() // 60)), at.replace(tzinfo=UTC).astimezone(HERE), now.replace(tzinfo=UTC).astimezone(HERE).date()
    if minutes < 1:
        return _("just now")
    if minutes < 60:
        return ngettext("{n} minute ago", "{n} minutes ago", minutes)
    if then.date() == today:
        return ngettext("{n} hour ago", "{n} hours ago", minutes // 60)
    if then.date() == today - timedelta(days=1):
        return _("yesterday")
    return f"{then.day} {_(MONTHS[then.month - 1])}"


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
