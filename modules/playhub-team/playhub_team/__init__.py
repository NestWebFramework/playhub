"""PlayHub's team (see module.yml): its people and their roles, one page for all the reports, the team's news, the history."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

from nest_auth import current_user, numbered
from nest_contact import service as letters
from nest_contact import subjects

from nest import ModuleHost, admin_url, translator

from . import history, reports, roles, rooms
from .news import News, zones
from .panel import admin, chips, sources
from .people import People
from .roles import scope_of
from .web import router

HERE = ZoneInfo("Europe/Bucharest")
# "What each may do", as it was drawn: (words, the permission its cells are read from; None: no permission opens it)
ROWS = (
    ("Answers reports", "chat.moderate"),
    ("Hides messages", "chat.moderate"),
    ("Keeps somebody from writing", "forum.mute"),
    ("Closes a PlayHub account", "auth.accounts"),
    ("Writes news and guides", "team.news"),
    ("Puts up polls", "team.news"),
    ("Makes, changes and closes rooms", "team.rooms"),
    ("Pins a line at the head of a room", "team.rooms"),
    ("Sets the meetings and calls them off", "meetings.manage"),
    ("Proposals: the next step", "proposals.manage"),
    ("Proposals: the documents not published yet", "proposals.drafts"),
    ("Problems: answer and step", "forum.status"),
    ("Reads the letters sent to us", "contact.manage"),
    ("Reads there also:", "contact.private"),  # and the subjects that are so (contact's private_topics)
    ("A private message somebody reported", "messages.judge"),
    ("Other private messages", None),
    ("Gives a member another icon", "avatars.change"),
    ("Reads the history", "team.history"),
    ("Gives and takes away roles", "team.roles"),
    ("Changes the settings", "panel.settings"),
)
# held for all of PlayHub or not at all: a role that comes from a game does not open them
WHOLE = ("auth.accounts", "contact.private", "messages.judge", "avatars.change", "team.roles", "panel.settings")


def setup(host: ModuleHost) -> None:
    db = host.bound("nest.db")
    people = People(db)

    def days() -> int:
        return min(60, max(1, int(host.settings.get("invite_days") or 7)))

    def holds(role: str, permission: str) -> bool:
        return permission in host.host_of("auth").state["matrix"].holds(frozenset({role}))

    def apart() -> list[str]:
        """The subjects of a letter that only some read, by their names."""
        settings = host.host_of("contact").state["settings"]
        return [label for key, label in letters.topics(settings.get("topics")) if key in subjects.private(settings)]

    def table() -> dict[str, Any]:
        """The table, read from the rights as they are: ``heads``, ``rows`` (the words, the subjects they name, and for the owner and
        each role "yes", "no", "everywhere", "game" (their game), "days", "all", "but-roles",
        "own"), and ``most_days``, the longest a moderator stops somebody."""
        out, most_days = [], int(host.host_of("auth").settings.get("stop_most_days") or 0)
        for words, permission in ROWS:
            single = permission in WHOLE
            cells = ["no" if permission is None else "yes" if single else "all" if permission == "team.history" else "everywhere"]
            for r in roles.ROLES:
                if permission is None:
                    cells.append("no")
                elif permission == "team.history":
                    cells.append(("but-roles" if r.where == "everywhere" else "game") if holds(r.role, permission) else "own")
                elif not holds(r.role, permission):
                    cells.append("no")
                elif single:
                    cells.append("yes" if r.where == "everywhere" else "no")
                elif permission == "forum.mute" and most_days and not holds(r.role, "auth.stop_longer"):
                    cells.append("days")
                else:
                    cells.append(r.where)
            out.append((words, apart() if permission == "contact.private" else [], cells))
        return {"heads": [roles.OWNER, *(r.name for r in roles.ROLES)], "rows": out, "most_days": most_days}

    @host.on_startup
    def _of_the_games() -> None:
        """Roles in a game or in the common zone were given by hand once: those left are taken away, and the log says so."""
        people.only_from_games(host._nest)

    host.state.update(
        people=people, news=News(host), days=days, table=table, shown=lambda request: Shown(request, host, people, holds)
    )

    # who is marked as the team beside their name, where they write in their place
    levels = lambda: host.host_of("playhub-site").state["levels"]  # noqa: E731
    host.answer("place.team", lambda place: people.beside(scope_of(levels().zone(str(place)))))
    host.answer("place.changed", people.changed)
    host.answer("account.forget", lambda user_id: people.forget(int(user_id)))
    host.answer("account.export", lambda user_id: people.export(int(user_id)))
    host.answer("account.join", lambda ask: people.join(ask["s"], ask["old"], ask["new"]))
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

    host.answer("audit.may_not", lambda asked: reports.above_them(*asked))

    def home(request: Any) -> dict[str, Any] | None:
        """admin.dashboard: a helper's first page says what waits, and leads to their own."""
        user = current_user(request)
        if user is None or not user.can_anywhere("team.panel"):
            return None
        _ = translator(request).scoped("playhub-team")[0]
        base, links = admin_url(request, "playhub-team"), []
        judges, writes = reports.judges(user), bool(zones(user, list(levels().games)))
        if judges:
            links.append({"href": f"{base}/opriti", "label": _("People kept from writing")})
        if writes:
            links.append({"href": f"{base}/noutati", "label": _("News")})
        if rooms.zones(user, list(levels().games)):
            links.append({"href": f"{base}/camere", "label": _("Rooms")})
        if user.can_anywhere("meetings.manage"):
            links.append({"href": f"{base}/intalniri", "label": _("Meetings")})
        if user.can_anywhere("proposals.manage"):
            links.append({"href": f"{base}/propuneri", "label": _("Proposals")})
        reach = subjects.reach(host.host_of("contact").state["settings"], user)
        links.append({"href": f"{base}/istoric", "label": _("History") if history.whole(user) else _("What I did")})
        said: dict[str, Any] = {"title": _("The team"), "role": "", "first": True, "links": links}
        # what waits is told of once, in the panel's own "waiting for someone" (admin.waiting); here, where nothing does
        tiles = [("Reports", f"{base}/")] if judges and not reports.waiting(request, user) else []
        if reach and not letters.waiting(db, reach)[0]:
            tiles.append(("Letters", f"{admin_url(request, 'contact')}/"))
        if tiles:
            said["tiles"] = [{"value": 0, "label": _(label), "href": href} for label, href in tiles]
        return said

    host.answer("admin.dashboard", home)

    @host.context
    def _team(request: Any) -> dict[str, Any]:
        return {"helpers": Shown(request, host, people, holds)}

    host.template_filter("clock", lambda at: at.replace(tzinfo=UTC).astimezone(HERE).strftime("%H:%M") if at else "")

    host.mount(router)
    host.admin(admin)


class Shown:
    """What the templates ask of the team (``helpers``), on the site's pages and on its own."""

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

    @property
    def renewing(self) -> bool:
        """Whether what waits is only the way into the panel, to be set again (panel.renew)."""
        user = self._user
        waits = self._people.invitation(user.id) if user is not None else None
        return waits is not None and not waits.held

    def mine(self) -> list[dict[str, str]]:
        """The reader's own roles, as chips."""
        user = self._user
        return chips(self._request, self._people.held(user.id)) if user is not None and user.entrusted and not user.staff else []

    @property
    def flagged(self) -> bool:
        """Whether the reader has a role given here, which they may lay down here."""
        user = self._user
        return user is not None and bool(self._people.by_hand(user.id))

    def from_games(self) -> list[dict[str, Any]]:
        """The games the reader has a role from: {"title", "silent"}."""
        user = self._user
        return sources(self._request, user.id) if user is not None else []

    @property
    def panel(self) -> str:
        """Where their part of the panel begins."""
        return f"{self._request.app.state.nest.admin_root}/playhub-team/"

    def told(self) -> list[dict[str, Any]]:
        """What the team decided about the reader in the last month."""
        user = self._user
        return history.about(self._host.bound("nest.db"), user.id) if user is not None else []

    def game(self, slug: str) -> str:
        if slug == "playhub":
            return "PlayHub"
        games = self._request.app.state.nest.module_state["playhub-site"]["levels"].games
        return games[slug]["title"] if slug in games else ""

    def can(self) -> list[str]:
        """What PlayHub's keeper may do, in words: only what the matrix gives them now."""
        return [words for words, permission in roles.CAN if self._holds("keeper", permission)]

    def cannot(self) -> list[str]:
        """What they may not, in words: only while it is so."""
        return [words for words, permissions in roles.CANNOT if not any(self._holds("keeper", p) for p in permissions.split())]
