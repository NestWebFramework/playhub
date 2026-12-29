"""What the team did, from auth's audit log, as far as each may read it: the owner all of it; PlayHub's keeper all but the
roles; a game's keeper what was done in their game's zone; everybody their own deeds. And what a member is told of what was
decided about them."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from nest_auth import accounts_behind, audit_page
from nest_auth.models import AuditEntry, utcnow
from nest_auth.sessions import users_by_ids
from sqlalchemy import and_, false, not_, or_, select

from nest import translator

from .roles import COMMON, in_order, parse, role_of, zone_of

E = AuditEntry
HIDES = ("chat.hide", "forum.post_hide", "forum.topic_hide", "messages.hide", "playhub-issues.hide")
STOPS = ("chat.mute", "forum.member_mute")
ROOMS = {
    "team.room_make": "Made a room", "team.room_change": "Changed a room", "team.room_move": "Moved a room",
    "team.room_close": "Closed a room", "team.room_open": "Opened a room again", "team.room_pin": "Pinned a line in a room", "team.room_unpin": "Took a pinned line off",
}  # fmt: skip
SECTIONS = {
    "forum.board_add": "Made a section", "forum.board_save": "Changed a section", "forum.board_archive": "Put a section away", "forum.board_unarchive": "Took a section out again",
    "forum.board_delete": "Deleted a section",
}  # fmt: skip
KINDS = {  # what one may look for: (words, the acts)
    "roluri": ("Roles", or_(E.action.like("auth.%"), and_(E.action.like("team.%"), E.action.not_in(("team.pass_up", "team.news", *ROOMS))))),
    "ascunse": ("Hidden messages", E.action.in_(HIDES)),
    "propuneri": ("Proposals and problems", or_(E.action.like("proposals.%"), E.action.like("playhub-issues.%"), E.action == "forum.topic_status")),
    "camere": ("Rooms", E.action.in_(tuple(ROOMS))),
    "forum": ("Forum", E.action.in_(tuple(SECTIONS))),
    "intalniri": ("Meetings", E.action.like("meetings.%")),
    "opriri": ("Stops", E.action.in_((*STOPS, "chat.unmute", "forum.member_unmute"))),
}
ROLES = KINDS["roluri"][1]
KNOWN_FOR = 31  # days a member sees what the team decided about them


def _held(s: Any, text: str) -> str:
    out = []
    for one in in_order(parse(text), []):
        role = role_of(one)
        out.append(s._(role.name) + (f", {zone_of(one[1]).capitalize() or s._('The common zone')}" if one[1] else ""))
    return "; ".join(out)


def _roles(s: Any, before: str, after: str) -> tuple[str, str]:
    return _held(s, before), _held(s, after)


ACTS: dict[str, Any] = {
    "team.invite": ("Called into the team", _roles),
    "team.withdraw": ("Took back the invitation", _roles),
    "team.accept": ("Came into the team", _roles),
    "team.decline": ("Did not take up the invitation", _roles),
    "team.change": ("Changed the roles", _roles),
    "team.remove": ("Taken out of the team", _roles),
    "team.leave": ("Left the team", _roles),
    "team.renew": ("Let set the way into the panel anew", _roles),
    # what the games told (nest_auth.sourced): who did it is the game
    "auth.role_given": ("Gave them a role", _roles),
    "auth.role_changed": ("Changed their role", _roles),
    "auth.role_ended": ("Took their role away", _roles),
    "auth.role_left": ("No longer tied to them, so the role is gone", _roles),
    "team.pass_up": "Passed a report up",
    "team.news": "Wrote news",
    **ROOMS,
}


DEEDS = {  # what those who judge do, said of them; the modules' own names for it are for a log
    **SECTIONS,
    "chat.hide": "Hid a message", "chat.keep": "Left a message as it was", "chat.mute": "Kept from writing", "chat.unmute": "Let write again",
    "forum.post_hide": "Hid a message", "forum.post_keep": "Left a message as it was", "forum.post_show": "Showed a message again",
    "forum.topic_hide": "Hid a topic", "forum.topic_show": "Showed a topic again", "forum.member_mute": "Kept from writing",
    "forum.member_unmute": "Let write again", "auth.panel_way": "Set a way into the panel",
    "contact.status": "Moved a letter", "contact.delete": "Deleted a letter",
    "messages.hide": "Hid a private message somebody reported", "messages.keep": "Left a private message somebody reported as it was",
    "forum.topic_status": "Said how far a topic has come", "avatars.change": "Gave another icon",
    "proposals.step": "Moved a proposal", "proposals.document": "Put in a document, not published yet", "proposals.change": "Changed a document",
    "proposals.version": "Put in a new version of a document", "proposals.publish": "Published a document",
    "proposals.delete": "Deleted a document not published", "proposals.sort": "Changed a proposal's tags and links",
    "proposals.join": "Joined a proposal to another", "proposals.part": "Set a proposal on its own again",
    "proposals.poll": "Opened a poll under a proposal", "proposals.tags": "Changed the tags",
    "meetings.make": "Made a meeting", "meetings.change": "Changed a meeting", "meetings.cancel": "Called a meeting off", "meetings.restore": "Said a meeting is held after all",
    "playhub-issues.hide": "Hid a problem", "playhub-issues.show": "Showed a problem again",
}  # fmt: skip
THINGS = ("proposals.", "playhub-issues.", "meetings.")  # what is told by its own title, not by whose it was


def seen_by(user: Any) -> list[Any]:
    """The conditions on the log for what this helper may read of it."""
    if user.has("admin"):
        return []
    own = E.user_id == user.id
    if user.can("team.history"):
        return [or_(own, not_(ROLES))]
    zones = user.scopes_with("team.history")
    return [or_(own, and_(E.scope.in_(zones), not_(ROLES)))] if zones else [own]


def whole(user: Any) -> bool:
    """Whether they read of others' deeds too."""
    return user.can_anywhere("team.history")


def page(request: Any, db: Any, user: Any, asked: Any) -> dict[str, Any]:
    """The rows asked for (``cine``: a number, ``unde``: a zone, ``ce``: a kind), in words, and where the older ones begin."""
    who, where, what = (str(asked.get(k) or "") for k in ("cine", "unde", "ce"))
    only = seen_by(user)
    if where:
        only.append(E.scope.in_(("", COMMON)) & not_(ROLES) if where == "comun" else E.scope == f"game:{where}"[:120])
    if what in KINDS:
        only.append(KINDS[what][1])
    if who:
        only.append(E.user_id == int(who) if who.isdecimal() and len(who) < 10 else false())
    rows, older = audit_page.read(request, db, audit_page.Asked(only=only), limit=40, older=str(asked.get("older") or "")[:60])
    lines = audit_page.lines(request, db, rows)
    say = words(request)
    for line in lines:
        line["zone"] = zone_of(line["scope"])
        if line["code"] in DEEDS:
            line["what"] = say(DEEDS[line["code"]])
        told = line["code"] in DEEDS or line["code"] in ("team.news", "team.pass_up")
        if line["code"].startswith(THINGS):
            line["whom"] = line["whom"][:1]
        elif told and not line["target"].startswith(("account:", "contact.")):  # whose it was, not its number
            line["whom"] = [w for w in line["whom"] if not w["code"]][1:]
        if line["code"] in (*HIDES, "chat.keep", "forum.post_keep", "forum.post_show", "forum.topic_show") or line["words"] or line["erased"]:
            line["before"] = line["after"] = ""  # what somebody wrote is not told again here
        if line["before"] == line["after"]:  # the roles stayed as they were
            line["before"] = ""
        hours = re.search(r"\d+", line["after"]) if line["code"] in STOPS else None
        line["hours"] = int(hours[0]) if hours else 0  # said as it was chosen: one day, one week
    return {"rows": lines, "older": older, "cine": who, "unde": where, "ce": what if what in KINDS else ""}


def doers(db: Any, user: Any) -> list[tuple[int, str]]:
    """Those who did something this helper may read of."""
    with db.session() as s:
        ids = [x for x in s.scalars(select(E.user_id).where(E.user_id.is_not(None), *seen_by(user)).distinct()) if x]
    return sorted(((uid, u.name or "?") for uid, u in users_by_ids(db, ids).items()), key=lambda x: x[1].casefold())


def about(db: Any, user_id: int) -> list[dict[str, Any]]:
    """What the team decided about a member in the last month, with the reasons: their messages hidden, and their stops. What was
    decided about another account of theirs, since made one with this, too."""
    with db.session() as s:
        whose = accounts_behind(s, user_id)
        undone = select(E.of_id).where(E.account.in_(whose), E.of_id.is_not(None), E.outcome.in_(("refused", "failed")))
        rows = s.execute(select(E.action, E.scope, E.reason, E.at).where(
            E.account.in_(whose), E.action.in_((*HIDES, *STOPS)), E.of_id.is_(None), E.user_id != user_id,
            E.at > utcnow() - timedelta(days=KNOWN_FOR), E.id.not_in(undone)).order_by(E.at.desc(), E.id.desc()).limit(30)).all()  # fmt: skip
    return [{"hidden": a in HIDES, "private": a == "messages.hide", "zone": zone_of(sc), "scope": sc, "why": why, "at": at} for a, sc, why, at in rows]


def words(request: Any) -> Any:
    return translator(request).scoped("playhub-team")[0]


__all__ = ["ACTS", "KINDS", "about", "doers", "page", "seen_by", "whole", "words"]
