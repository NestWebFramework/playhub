"""The roles as the team knows them, and where each comes from.

PlayHub gives one role itself: its keeper (auth's ``keeper``, held everywhere), called by the owner. The others are the
games': whoever is keeper, moderator or editor in a game's own admin is that here too, in the zone of their game
(``game:<game>``), for as long as they are it there (vouch's roles_from; nest_auth.sourced). The common places
(``zone:common``) are looked after by PlayHub's keepers and the owner, who is the administrator."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

Held = tuple[str, str]  # (auth's role, scope)
COMMON = "zone:common"  # as levels.py has it (the site's modules do not import one another)


def scope_of(zone: str) -> str:
    """The scope a role is held in for a zone: a game's slug, or "" for the common places."""
    return f"game:{zone}" if zone else COMMON


@dataclass(frozen=True)
class Role:
    key: str
    role: str  # auth's
    name: str
    where: str  # everywhere | game (in the game it comes from)


ROLES = (
    Role("ingrijitor", "keeper", "PlayHub keeper", "everywhere"),
    Role("ingrijitor-joc", "keeper", "Game keeper", "game"),
    Role("moderator", "moderator", "Moderator", "game"),
    Role("redactor", "editor", "Editor", "game"),
)
FLAG: frozenset[Held] = frozenset({("keeper", "")})  # the one role given here: PlayHub's keeper
# what PlayHub's keeper may do: (words, the permission that gives it), and what they may not: (words, the permissions they
# lack; "" for what no permission gives). Each line is shown only while the matrix says so
CAN = (("Answers all the reports", "chat.moderate"), ("Hides messages, anywhere", "chat.moderate"),
       ("Keeps somebody from writing, anywhere", "forum.mute"), ("Reads the letters about PlayHub and the games", "contact.manage"),
       ("Writes news and polls", "team.news"), ("Makes, changes and closes the rooms", "team.rooms"),
       ("Makes and calls off meetings", "meetings.manage"),
       ("Moves the proposals to the next step", "proposals.manage"),
       ("Decides about the private messages somebody reported", "messages.judge"))
CANNOT = (("Gives no roles and changes no settings", "team.roles panel.settings"), ("Does not read private messages", ""))
BY_KEY = {r.key: r for r in ROLES}
OWNER = "Owner"

# the steps, from below: who decides on a report passed up (Raised.level)
MODERATOR, GAME_KEEPER, KEEPER, OWNS = 1, 2, 3, 4


def parse(text: str) -> set[Held]:
    """Roles as auth tells them (nest_auth.told): "editor@game:voievodate, keeper"."""
    out = set()
    for part in text.split(","):
        role, _, scope = part.strip().partition("@")
        if role:
            out.add((role, scope))
    return out


def role_of(one: Held) -> Role | None:
    """The role as the team calls it, of one held in auth."""
    kind, scope = one
    if kind == "keeper":
        return BY_KEY["ingrijitor-joc" if scope.startswith("game:") else "ingrijitor"]
    return next((r for r in ROLES if r.role == kind), None)


def zone_of(scope: str) -> str:
    """The game's slug of a scope; "" for the common zone, and for what is everywhere."""
    return scope.partition(":")[2] if scope.startswith("game:") else ""


def in_order(some: Iterable[Held], games: list[str]) -> list[Held]:
    order = [r.key for r in ROLES]
    where = lambda sc: -1 if sc in ("", COMMON) else games.index(zone_of(sc)) if zone_of(sc) in games else len(games)  # noqa: E731
    known = [h for h in some if role_of(h)]
    return sorted(known, key=lambda h: (order.index(role_of(h).key), where(h[1])))


def rank(user: Any, scope: str) -> int:
    """On which step somebody stands in a part of the site; 0: on none."""
    if user.has("admin"):
        return OWNS
    if user.has("keeper"):
        return KEEPER
    if "keeper" in user.roles_in(scope):
        return GAME_KEEPER
    return MODERATOR if user.can_in(scope, "chat.moderate", "forum.moderate") else 0


def above(step: int, scope: str) -> int:
    """The step a report goes to from ``step``: a game has its keeper in between."""
    if step == MODERATOR and scope.startswith("game:"):
        return GAME_KEEPER
    return min(OWNS, max(step, GAME_KEEPER) + 1)
