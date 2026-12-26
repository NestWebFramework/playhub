"""PlayHub's team (see module.yml): its people and their roles, one page for all the reports, the team's news, the history."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

from nest_auth import current_user, numbered

from nest import ModuleHost, admin_url, translator

from . import history, reports, roles
from .news import News, zones
from .panel import admin, chips
from .people import People
from .roles import scope_of
from .web import router

HERE = ZoneInfo("Europe/Bucharest")
# "What each may do", as it was drawn: (words, the permission its cells are read from). What no permission says is written out
ROWS = (
    ("Answers reports", "chat.moderate"),
    ("Hides messages", "chat.moderate"),
    ("Keeps somebody from writing", "forum.mute"),
    ("Closes a PlayHub account", "auth.accounts"),
    ("Writes news and guides", "team.news"),
    ("Puts up polls", "team.news"),
    ("Reads private messages", None),
    ("Reads the history", "team.history"),
    ("Gives and takes away roles", "team.roles"),
    ("Changes the settings", "panel.settings"),
)


def setup(host: ModuleHost) -> None:
    db = host.bound("nest.db")
    people = People(db)

    def days() -> int:
        return min(60, max(1, int(host.settings.get("invite_days") or 7)))

    def holds(role: str, permission: str) -> bool:
        return permission in host.host_of("auth").state["matrix"].holds(frozenset({role}))

    def table() -> list[tuple[str, list[str]]]:
        """The table's rows: for the owner and each role, "yes", "no", "everywhere", "game" (their game), "zone" (where they are
        asked to), "week", "all", "but-roles", "own"."""
        out = []
        for words, permission in ROWS:
            single = permission in ("auth.accounts", "team.roles", "panel.settings")
            cells = ["no" if permission is None else "yes" if single else "all" if permission == "team.history" else "everywhere"]
            for r in roles.ROLES:
                if permission is None:
                    cells.append("no")
                elif permission == "team.history":
                    cells.append(("but-roles" if r.where == "everywhere" else "game") if holds(r.role, permission) else "own")
                elif not holds(r.role, permission):
                    cells.append("no")
                elif single:
                    cells.append("yes")
                elif permission == "forum.mute" and not holds(r.role, "auth.stop_longer"):
                    cells.append("week")
                else:
                    cells.append({"everywhere": "everywhere", "games": "game", "zones": "zone"}[r.where])
            out.append((words, cells))
        return out

    host.state.update(
        people=people, news=News(host), days=days, table=table, shown=lambda request: Shown(request, host, people, holds)
    )

    # who is marked as the team beside their name, where they write in their place
    levels = lambda: host.host_of("playhub-site").state["levels"]  # noqa: E731
    host.answer("place.team", lambda place: people.beside(scope_of(levels().zone(str(place)))))
    host.answer("place.changed", people.changed)
    host.answer("account.forget", lambda user_id: people.forget(int(user_id)))
    host.answer("audit.acts", lambda _key=None: history.ACTS)
    host.answer("audit.names", numbered("playhub-team", {"content.entry": "News {n}"}))

    def reported(request: Any) -> dict[str, Any] | None:
        """reports.open: the one page of all reports, and how many wait there for this helper."""
        user = current_user(request)
        if not reports.judges(user):
            return None
        return {"href": admin_url(request, "playhub-team") + "/", "count": len(reports.waiting(request, user))}

    host.answer("reports.open", reported)
    host.answer("admin.waiting", lambda request: {"playhub-team": n} if (n := (reported(request) or {}).get("count")) else None)

    def home(request: Any) -> dict[str, Any] | None:
        """admin.dashboard: a helper's first page says what waits, and leads to their own."""
        user = current_user(request)
        if user is None or not user.can_anywhere("team.panel"):
            return None
        _ = translator(request).scoped("playhub-team")[0]
        base, links = admin_url(request, "playhub-team"), []
        judges, writes = reports.judges(user), bool(zones(user, list(levels().games)))
        if judges:
            links.append({"href": f"{base}/opriti", "label": _("Kept from writing")})
        if writes:
            links.append({"href": f"{base}/noutati", "label": _("News")})
        links.append({"href": f"{base}/istoric", "label": _("History") if history.whole(user) else _("What I did")})
        said: dict[str, Any] = {"title": _("The team"), "role": "", "first": True, "links": links}
        if judges:
            n = len(reports.waiting(request, user))
            said["tiles"] = [{"value": n, "label": _("Reports"), "href": f"{base}/", "warn": bool(n)}]
        return said

    host.answer("admin.dashboard", home)

    @host.context
    def _team(request: Any) -> dict[str, Any]:
        return {"team": Shown(request, host, people, holds)}

    host.template_filter("clock", lambda at: at.replace(tzinfo=UTC).astimezone(HERE).strftime("%H:%M") if at else "")

    host.mount(router)
    host.admin(admin)


class Shown:
    """What the templates ask of the team (``team``), on the site's pages and on its own."""

    def __init__(self, request: Any, host: ModuleHost, people: People, holds: Callable[[str, str], bool]) -> None:
        self._request, self._host, self._people, self._holds = request, host, people, holds

    @property
    def _user(self) -> Any:
        return current_user(self._request)

    @property
    def called(self) -> bool:
        """Whether an invitation waits for the reader."""
        user = self._user
        return user is not None and self._people.waits(user.id)

    def mine(self) -> list[dict[str, str]]:
        """The reader's own roles, as chips."""
        user = self._user
        return chips(self._request, self._people.held(user.id)) if user is not None and user.entrusted and not user.staff else []

    @property
    def panel(self) -> str:
        """Where their part of the panel begins."""
        return f"{self._request.app.state.nest.admin_root}/playhub-team/"

    def told(self) -> list[dict[str, Any]]:
        """What the team decided about the reader in the last month."""
        user = self._user
        return history.about(self._host.bound("nest.db"), user.id) if user is not None else []

    def game(self, slug: str) -> str:
        games = self._request.app.state.nest.module_state["playhub-site"]["levels"].games
        return games[slug]["title"] if slug in games else ""

    def can(self, role: roles.Role) -> list[str]:
        """What a role may do, in words: only what the matrix gives it now."""
        return [words for words, permission in role.can if not permission or self._holds(role.role, permission)]
