"""The roles as the team knows them: the four one may be given, where each may be held, what it may do, in words.

In auth a role is ``keeper``, ``moderator`` or ``editor``, held everywhere (scope "") or in a zone (``zone:common``,
``game:<game>``). PlayHub's keeper holds ``keeper`` everywhere; a game's, in that game. The owner is the administrator."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Any

Held = tuple[str, str]  # (auth's role, scope)
COMMON = "zone:common"  # as levels.py has it (the site's modules do not import one another)


def scope_of(zone: str) -> str:
    """The scope a role is held in for a zone: a game's slug, or "" for the common places."""
    return f"game:{zone}" if zone else COMMON


@dataclass(frozen=True)
class Role:
    key: str  # its word in the forms
    role: str  # auth's
    name: str
    about: str
    where: str  # everywhere | games | zones (the common one and the games)
    # what it may do: (words, the permission that gives it), and what it may not: (words, the permissions it lacks; "" for
    # what no permission gives). Each line is shown only while the matrix says so
    can: tuple[tuple[str, str], ...]
    cannot: tuple[tuple[str, str], ...]


PRIVATE = ("Does not read private messages", "")  # no page shows them, but for one somebody reported (messages.judge)
ROLES = (
    Role("ingrijitor", "keeper", "PlayHub keeper", "Looks after all of PlayHub, together with you.", "everywhere",
         (("Answers all the reports", "chat.moderate"), ("Hides messages, anywhere", "chat.moderate"),
          ("Keeps somebody from writing, anywhere", "forum.mute"), ("Reads the letters about PlayHub and the games", "contact.manage"),
          ("Writes news and polls", "team.news"), ("Moves the proposals to the next step", "proposals.manage"),
          ("Decides about the private messages somebody reported", "messages.judge")),
         (("Gives no roles and changes no settings", "team.roles panel.settings"), PRIVATE)),
    Role("ingrijitor-joc", "keeper", "Game keeper", "Answers for the zone of a game.", "games",
         (("Answers the reports of the game's zone", "chat.moderate"), ("Hides messages in the game's zone", "chat.moderate"),
          ("Keeps somebody from writing, there alone", "forum.mute"), ("Reads the letters about the game", "contact.manage"),
          ("Writes the game's news", "team.news"), ("Moves the game's proposals to the next step", "proposals.manage")),
         (("Does not see another game's team zone", ""), ("Gives no roles", "team.roles"), PRIVATE)),
    Role("moderator", "moderator", "Moderator", "Keeps the peace where they are asked to.", "zones",
         (("Answers the reports from there", "chat.moderate"), ("Hides messages", "chat.moderate"),
          ("Keeps somebody from writing, for a week at most", "forum.mute")),
         (("Writes no news", "team.news"), ("Gives no roles", "team.roles"), PRIVATE)),
    Role("redactor", "editor", "Editor", "Writes news, guides and polls.", "zones",
         (("Writes news and guides", "team.news"), ("Puts up polls", "team.news"), ("Writes the texts in English", "team.news")),
         (("Does not see the reports", "chat.moderate"), ("Does not hide others' messages", "chat.moderate"), PRIVATE)),
)  # fmt: skip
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


def places_of(role: Role, games: Iterable[str]) -> list[str]:
    """Where a role may be held, as the forms say it: "comun" and the games' slugs; [""] for one held everywhere."""
    if role.where == "everywhere":
        return [""]
    return [*(["comun"] if role.where == "zones" else []), *games]


def held(role: Role, places: Collection[str], games: Collection[str]) -> set[Held]:
    """What the role is in auth, in these places; empty when one is not a place of its."""
    if role.where == "everywhere":
        return {(role.role, "")}
    if not places or not set(places) <= set(places_of(role, games)):
        return set()
    return {(role.role, scope_of("" if p == "comun" else p)) for p in places}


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
