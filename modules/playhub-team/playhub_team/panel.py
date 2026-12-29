"""The team's pages in the panel, /admin/playhub-team/…: reports, those kept from writing, news, the rooms, the history; and for the owner
the people, calling somebody, and what each role may do. Everybody finds their own part; the rest is not there."""

from __future__ import annotations

from functools import partial
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from nest_auth import CurrentUser, act, entrust, icons_of, require, require_user, told
from nest_auth.audit import ActRefused
from nest_auth.sessions import AccountError, close_all_sessions
from nest_content.service import ContentError
from nest_db import Database
from nest_forum import service as forum
from nest_hub import RoomError, keeping
from nest_meetings import web as meetings
from nest_proposals import service as proposals
from starlette.concurrency import run_in_threadpool

from nest import admin_url, bound, render, toast, translator
from nest.host import module_state

from . import history, news, reports, roles, rooms, sections
from .roles import in_order, role_of

admin = APIRouter()
WHY = 500


def owner(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    """The pages about the people and their roles: the owner's; to anybody else they are not there."""
    if not user.can("team.roles"):
        raise HTTPException(404)
    return user


def _state(request: Request) -> dict[str, Any]:
    return module_state(request, "playhub-team")


def _games(request: Request) -> list[str]:
    return list(module_state(request, "playhub-site")["levels"].games)


def _words(request: Request) -> Any:
    return translator(request).scoped("playhub-team")[0]


def _to(request: Request, path: str = "", **asked: Any) -> RedirectResponse:
    query = urlencode({k: v for k, v in asked.items() if v})
    return RedirectResponse(admin_url(request, "playhub-team", path) + (f"?{query}" if query else ""), status_code=303)


def _page(request: Request, template: str, status: int = 200, faces: Any = (), **values: Any) -> Any:
    """``faces``: the accounts whose icons stand beside their names on the page."""
    base = admin_url(request, "playhub-team").rstrip("/")
    return render(request, f"playhub-team/{template}.html", status_code=status, base=base, helpers=_state(request)["shown"](request),
                  icons=icons_of(request, [x for x in faces if x]), **values)  # fmt: skip


def _said(request: Request, e: Any) -> str:
    """A refusal in the reader's language, whoever's words it is."""
    t = translator(request)
    message, params = getattr(e, "message", str(e)), getattr(e, "params", {})
    for module in ("playhub-team", "auth", "chat", "forum", "content"):
        if (words := t.scoped(module)[0](message, **params)) != message:
            return words
    return t(message, **params)


async def _form(request: Request) -> Any:
    return await request.form()


def _line(form: Any, name: str, most: int) -> str:
    """A field of one line."""
    return " ".join(str(form.get(name) or "").split())[:most]


# --- reports -------------------------------------------------------------------------------------------


def first_page(request: Request, user: Any) -> str:
    """Where somebody begins who answers no reports: their news, else what they did."""
    return "noutati" if news.zones(user, _games(request)) else "istoric"


@admin.get("/")
def reports_page(request: Request, user: CurrentUser = Depends(require_user)):
    if not reports.judges(user):
        return _to(request, first_page(request, user))
    first = reports.first_words(request, user)
    return _page(request, "reports", faces=[m["id"] for m in first], rows=reports.waiting(request, user), private=reports.private(request, user), first=first)


def _one(request: Request, user: Any, r: Any, status: int = 200, error: str = "", said: Any = None) -> Any:
    place, lines = roles.scope_of(r.zone), reports.around(request, r)
    return _page(
        request, "report", status, faces=[x["id"] for x in lines], r=r, lines=lines, error=error, said=said or {},
        hours=reports.hours(request, user, r.scope) if r.author and r.author != user.id else [], everywhere=r.scope == "",
        above=roles.rank(user, place) < roles.OWNS and roles.above(roles.rank(user, place), place),
    )  # fmt: skip


@admin.get("/sesizari/{kind}/{item:int}")
def report_page(request: Request, kind: str, item: int, user: CurrentUser = Depends(require_user)):
    return _one(request, user, reports.one(request, user, kind, item))


@admin.post("/sesizari/{kind}/{item:int}")
async def decide(request: Request, kind: str, item: int, user: CurrentUser = Depends(require_user)):
    form = await _form(request)
    return await run_in_threadpool(_decide, request, user, kind, item, form)


def _decide(request: Request, user: Any, kind: str, item: int, form: Any) -> Any:
    _ = _words(request)
    try:
        r = reports.one(request, user, kind, item)
    except HTTPException:
        if reports.looks_after(request, user, kind, item):  # another was quicker, or it is for those above
            toast(request, _("This one does not wait for you any more."), level="warning")
            return _to(request)
        raise
    if r.wording != str(form.get("wording") or "") and not form.get("up"):  # corrected since the page was opened: other words
        return _one(request, user, r, 409, _("The message was corrected meanwhile. Read it again before you decide."))
    what, why = str(form.get("what") or ""), " ".join(str(form.get("why") or "").split())[:WHY]
    hours = int(form.get("hours")) if str(form.get("hours") or "").isdecimal() and len(str(form.get("hours"))) < 6 else 0
    again = partial(_one, request, user, r, said={"what": what, "why": why, "hours": hours})
    try:
        if form.get("up"):
            if not (roles.rank(user, roles.scope_of(r.zone)) < roles.OWNS):
                raise HTTPException(400)
            reports.pass_up(request, user, r, why)
            toast(request, _("Passed up. It waits for somebody above you."))
            return _to(request)
        if what not in ("nothing", "hide", "stop"):
            return again(400, _("Choose what we do."))
        if what != "nothing" and not why:
            return again(400, _("Say why: the one who wrote it sees it too."))
        if what == "stop" and hours not in reports.hours(request, user, r.scope):
            return again(400, _("Choose for how long."))
        reports.decide(request, user, r, what, hours, why)
    except ActRefused as e:
        return again(e.status_code, _said(request, e))
    toast(request, _("Decided. It is in the history."))
    return _to(request)


@admin.get("/opriti")
def stopped_page(request: Request, user: CurrentUser = Depends(require_user)):
    if not reports.judges(user):
        raise HTTPException(404)
    rows = reports.stopped(request, user)
    return _page(request, "stopped", faces=[r["id"] for r in rows], rows=rows)


@admin.post("/opriti/{user_id:int}")
async def let_write(request: Request, user_id: int, user: CurrentUser = Depends(require_user)):
    form = await _form(request)
    if not reports.judges(user):
        raise HTTPException(404)
    try:
        await run_in_threadpool(reports.let, request, user, user_id, str(form.get("scope") or ""), " ".join(str(form.get("why") or "").split())[:WHY])
        toast(request, _words(request)("They may write again."))
    except ActRefused as e:
        toast(request, _said(request, e), level="error")
    return _to(request, "opriti")


# --- the proposals and the problems ----------------------------------------------------------------------


@admin.get("/propuneri")
def proposals_page(request: Request, user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    """The games whose proposals one moves along, and PlayHub's own: how many wait for their first step, the documents not published yet, and the way to
    each board, where the steps are given."""
    shelves, rows = module_state(request, "proposals")["shelves"], []
    for game in [*_games(request), "playhub"]:
        if game in shelves and user.can_in(shelves[game].scope, "proposals.manage"):
            new = proposals.listing(db, shelves[game], everybody=False, step="proposed", per_page=1)[1]
            rows.append({"game": game, "new": new, "drafts": len(proposals.drafts(db, shelves[game]))})
    if not rows:
        raise HTTPException(404)
    return _page(request, "proposals", rows=rows)


# --- the meetings -----------------------------------------------------------------------------------------


@admin.get("/intalniri")
def meetings_page(request: Request, user: CurrentUser = Depends(require_user)):
    """The meetings ahead of the parts one looks after. They are made and changed on the site's own pages (Nest's meetings)."""
    if not meetings.mine(request):
        raise HTTPException(404)
    rows = [m for m in meetings.shown(request, meetings.readable(request)) if m["manage"]]
    return _page(request, "meetings", rows=rows, at=request.app.state.nest.module_url("meetings").rstrip("/"))


# --- the history -----------------------------------------------------------------------------------------


@admin.get("/istoric")
def history_page(request: Request, user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    found = history.page(request, db, user, request.query_params)
    return _page(request, "history", **found, whole=history.whole(user), doers=history.doers(db, user) if history.whole(user) else [],
                 kinds={k: v[0] for k, v in history.KINDS.items()})  # fmt: skip


# --- the people --------------------------------------------------------------------------------------------


def chips(request: Request, held: Any) -> list[dict[str, str]]:
    """Roles as the pages show them: the name, and the zone's slug ("comun", "" for one held everywhere)."""
    return [{"name": role_of(h).name, "zone": roles.zone_of(h[1]) or ("comun" if h[1] else "")} for h in in_order(held, _games(request))]


def sources(request: Request, user_id: int | None = None) -> list[dict[str, Any]]:
    """The games that told a role of a member (or of everyone): whose it is, the game, the roles, and since when the game
    does not answer, with whether the roles rest for it already."""
    found = request.app.state.nest.lookup("vouch.roles", user_id) or []
    return [{"user": r["user"], "title": r["title"], "chips": chips(request, r["roles"]), "silent": r["silent_since"], "rests": r["rests"]}
            for r in found]


@admin.get("/echipa")
def team_page(request: Request, user: CurrentUser = Depends(owner)):
    people, theirs = _state(request)["people"], sources(request)
    called = [{"id": i.user_id, "at": i.created_at, "until": i.expires_at, "chips": chips(request, roles.parse(i.held)),
               "name": u.name if (u := people.member(i.user_id)) else "?"} for i in people.called()]  # fmt: skip
    there = people.all()
    rows = [{"p": p, "chips": chips(request, p.by_hand), "games": [g for g in theirs if g["user"] == p.id]} for p in there]
    rows.sort(key=lambda r: (not r["p"].owner, not r["chips"]))  # the owner, PlayHub's keepers, those of the games
    silent = {g["title"]: g["silent"] for g in theirs if g["silent"]}
    return _page(request, "team", faces=[*(p.id for p in there), *(c["id"] for c in called)], called=called, people=rows, silent=silent)


def _call_page(request: Request, name: str, status: int = 200, error: str = "") -> Any:
    people = _state(request)["people"]
    found = people.named(name) if name.strip() else None
    plays = request.app.state.nest.lookup("people.marks", [found.id]) if found else None  # only what they show others too
    return _page(
        request, "call", status, faces=[found.id] if found else (), name=name, found=found, alike=people.alike(found) if found else False, error=error, days=_state(request)["days"](),
        plays=[m["text"] for m in (plays or {}).get(found.id, ())] if found else [], chips=chips(request, people.held(found.id)) if found else [],
        waits=people.invitation(found.id) if found else None,
    )  # fmt: skip


@admin.get("/echipa/numeste")
def call_page(request: Request, nume: str = "", user: CurrentUser = Depends(owner)):
    return _call_page(request, nume[:80])


@admin.post("/echipa/numeste")
async def call(request: Request, user: CurrentUser = Depends(owner)):
    return await run_in_threadpool(_call, request, user, await _form(request))


def _call(request: Request, user: Any, form: Any) -> Any:
    """Somebody called to be PlayHub's keeper: the one role given here."""
    _, people, held = _words(request), _state(request)["people"], set(roles.FLAG)
    name = str(form.get("nume") or "")[:80]
    found = people.named(name)
    if found is None or found.id == user.id:
        return _call_page(request, name, 400)
    if form.get("cine") not in (None, str(found.id)):  # the name went to another since the page was opened
        return _call_page(request, name, 400, _("This name is another member's now. Look who it is before you call them."))
    if people.alike(found) and form.get("sure") != "1":
        return _call_page(request, name, 400, _("Another member's name looks like this one. Say that you looked who it is."))
    if held <= people.by_hand(found.id):
        return _call_page(request, name, 400, _("They are PlayHub's keeper already."))
    with act(request, user, "team.invite", f"account:{found.id}", after=told(held), scope=zone_scope(held), ask_why=False):
        people.call(found.id, held, user.id, _state(request)["days"]())
    toast(request, _("The invitation is sent. {name} finds it on their page.", name=found.name))
    return _to(request, "echipa")


def zone_scope(held: Any) -> str:
    """The zone an act on roles belongs to in the history, when it is one alone."""
    found = {sc for _r, sc in held}
    return found.pop() if len(found) == 1 else ""


def _member(request: Request, user: Any, user_id: int) -> Any:
    """One of the team, or one called into it; not the owner's own accounts."""
    people = _state(request)["people"]
    found = people.member(user_id)
    if found is None or found.id == user.id or not (people.held(user_id) or people.invitation(user_id)):
        raise HTTPException(404)
    return found


@admin.post("/echipa/{user_id:int}/retrage")
def withdraw(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    people = _state(request)["people"]
    if waits := people.invitation(user_id):
        _take_back(request, user, waits)
        toast(request, _words(request)("The invitation is taken back."))
    return _to(request, "echipa")


def _take_back(request: Request, user: Any, waits: Any) -> None:
    scope = zone_scope(roles.parse(waits.held))
    with act(request, user, "team.withdraw", f"account:{waits.user_id}", before=waits.held, scope=scope, ask_why=False):
        _state(request)["people"].forget(waits.user_id)


@admin.get("/echipa/{user_id:int}")
def person_page(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    """One of the team: what they have from here and from their games, a lost device, and out of being PlayHub's keeper."""
    found, people = _member(request, user, user_id), _state(request)["people"]
    if not people.held(user_id):
        return _to(request, "echipa")  # called, not come yet
    return _page(request, "person", faces=[found.id], found=found, chips=chips(request, people.by_hand(user_id)),
                 games=sources(request, user_id), waits=people.invitation(user_id))  # fmt: skip


def _give(request: Request, user: Any, user_id: int, code: str, held: set[roles.Held], was: set[roles.Held], **more: Any) -> None:
    """Their roles, all at once; what was open of the panel is shut."""
    nest, db = request.app.state.nest, request.app.state.nest.bindings.get("nest.db")
    try:
        with act(request, user, code, f"account:{user_id}", before=told(was), after=told(held), scope=zone_scope(held or was),
                 level="danger", ask_why=False):  # fmt: skip
            if more.get("renew"):  # the lost device is signed in still: it would find the invitation too
                close_all_sessions(db, user_id)
            entrust(nest, db, user_id, held, user.id, **more)
    except AccountError as e:
        raise HTTPException(400, _said(request, e)) from None
    _state(request)["people"].changed()


@admin.post("/echipa/{user_id:int}/scoate")
def remove(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    """No longer PlayHub's keeper, at once: the panel shut, the ways into it ended (but for one who still has a role from a
    game), and an invitation that waits. What a game gave is taken away there."""
    found, people = _member(request, user, user_id), _state(request)["people"]
    if waits := people.invitation(user_id):
        _take_back(request, user, waits)
    if was := people.by_hand(user_id):
        _give(request, user, user_id, "team.remove", set(), was)
    toast(request, _words(request)("{name} is no longer PlayHub's keeper.", name=found.name))
    return _to(request, "echipa")


@admin.post("/echipa/{user_id:int}/din-nou")
def renew(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    """A lost device: they are signed out everywhere and their ways into the panel end. The roles stay. PlayHub's keeper sets
    a way again by an invitation (one they did not answer yet waits with it); one with a role from a game alone, as they
    come in from that game again (vouch, role_enrol_hours)."""
    found, people = _member(request, user, user_id), _state(request)["people"]
    held = people.by_hand(user_id)
    if not people.held(user_id):
        raise HTTPException(404)
    _give(request, user, user_id, "team.renew", held, held, renew=True)
    if not held:
        toast(request, _words(request)("{name} sets the way into the panel again as they come in from their game.", name=found.name))
        return _to(request, "echipa")
    waits = people.invitation(user_id)
    people.call(user_id, roles.parse(waits.held) if waits else set(), user.id, _state(request)["days"]())
    toast(request, _words(request)("{name} finds on their page how to set the way into the panel again.", name=found.name))
    return _to(request, "echipa")


@admin.get("/drepturi")
def rights_page(request: Request, user: CurrentUser = Depends(owner)):
    return _page(request, "rights", **_state(request)["table"]())


# --- the news ----------------------------------------------------------------------------------------------


def _writes(request: Request, user: Any) -> list[str]:
    mine = news.zones(user, _games(request))
    if not mine:
        raise HTTPException(404)
    return mine


def _writer(request: Request) -> news.News:
    return _state(request)["news"]


@admin.get("/noutati")
def news_page(request: Request, user: CurrentUser = Depends(require_user)):
    mine, w = _writes(request, user), _writer(request)
    return _page(request, "news", rows=[{"e": e, "zone": w.zone(e), "en": bool(w.english(e).get("title"))} for e in w.all(mine)])


def _news_form(request: Request, mine: list[str], e: Any, said: Any, status: int = 200, error: str = "") -> Any:
    zone = said.get("zone") if said and "zone" in said else _writer(request).zone(e) if e is not None else mine[0]
    values = said if said is not None else {} if e is None else _writer(request).form(e)
    return _page(request, "news_form", status, e=e, said=values, part=zone, zones=mine, error=error,  # ("zone" is the frame's own word)
                 most={"title": news.TITLE, "short": news.SHORT, "body": news.BODY})  # fmt: skip


@admin.get("/noutati/nou")
def news_new(request: Request, user: CurrentUser = Depends(require_user)):
    return _news_form(request, _writes(request, user), None, None)


@admin.get("/noutati/{number:int}")
def news_one(request: Request, number: int, user: CurrentUser = Depends(require_user)):
    mine = _writes(request, user)
    return _news_form(request, mine, _writer(request).one(number, mine), None)


async def _news_save(request: Request, user: Any, number: int | None) -> Any:
    return await run_in_threadpool(_save, request, user, number, await _form(request))


@admin.post("/noutati/nou")
async def news_add(request: Request, user: CurrentUser = Depends(require_user)):
    return await _news_save(request, user, None)


@admin.post("/noutati/{number:int}")
async def news_change(request: Request, number: int, user: CurrentUser = Depends(require_user)):
    return await _news_save(request, user, number)


def _save(request: Request, user: Any, number: int | None, form: Any) -> Any:
    _, mine, w = _words(request), _writes(request, user), _writer(request)
    e = w.one(number, mine) if number is not None else None
    if e is not None and w.form(e) is None:
        raise HTTPException(409)
    said = {k: _line(form, k, news.TITLE) for k in ("title", "title_en")} | {k: _line(form, k, news.SHORT) for k in ("excerpt", "excerpt_en")}
    said |= {k: str(form.get(k) or "").strip()[: news.BODY] for k in ("body", "body_en")}
    zone = str(form.get("zone") or "")
    if zone not in mine:
        raise HTTPException(404)
    again = partial(_news_form, request, mine, e, said | {"zone": zone}, 400)
    if not said["title"] or not said["body"]:
        return again(_("News have a title and a text."))
    if bool(said["title_en"]) != bool(said["body_en"]):
        return again(_("In English too, a title and a text; or leave both empty."))
    try:
        w.save(request, user, e, zone, said)
    except (ActRefused, ContentError) as x:
        return again(_said(request, x))
    toast(request, _("Published.") if e is None else _("Saved."))
    return _to(request, "noutati")


@admin.post("/noutati/{number:int}/scoate")
def news_remove(request: Request, number: int, user: CurrentUser = Depends(require_user)):
    w = _writer(request)
    w.remove(request, user, w.one(number, _writes(request, user)))
    toast(request, _words(request)("Taken off the site."))
    return _to(request, "noutati")


# --- the rooms ---------------------------------------------------------------------------------------------

TYPED = 300  # characters of a field shown again when it is refused: more than a name or a description may have


def _keeps(request: Request, user: Any) -> list[str]:
    mine = rooms.zones(user, _games(request))
    if not mine:
        raise HTTPException(404)
    return mine


def _why_not(request: Request, e: RoomError) -> str:
    return translator(request).scoped("hub")[0](e.key, **e.params)


def _to_room(request: Request, slug: str) -> RedirectResponse:
    """The list, at the room something was done with."""
    to = _to(request, "camere")
    to.headers["location"] += f"#{slug}"
    return to


@admin.get("/camere")
def rooms_page(request: Request, user: CurrentUser = Depends(require_user)):
    return _page(request, "rooms", zones=rooms.listed(request, _keeps(request, user)))


def _room_form(request: Request, zone: str, room: Any = None, said: Any = None, status: int = 200, error: str = "", *, pinned: Any = None, wrong: str = "") -> Any:
    """The form of a new room of a zone, or to change one; beside this the line pinned in it (``pinned``: as typed, ``wrong``: why not)."""
    nest, locale = request.app.state.nest, translator(request).locale
    levels, hub, more = module_state(request, "playhub-site")["levels"], nest.module_state["hub"], {"closes": False}
    if room is not None:
        who = levels.label(levels.level(f"hub:{room.slug}"))
        more = {"name": hub["say"](room.title, locale), "who": who.get(locale) or who["ro"], "closes": rooms.stays(nest, room) is None,
                "pin": keeping.pin_fields(request, room, pinned), "wrong": wrong}  # fmt: skip
        said = said or rooms.form(nest, room)
    return _page(request, "room", status, part=zone, one=room, said=said or {}, error=error, days=hub["keep_days"], opened=bool(zone and levels.games[zone].get("playable")),
                 most={"title": hub["title_most"], "about": hub["about_most"]}, **more)  # fmt: skip


def _typed(form: Any) -> dict[str, str]:
    return {k: _line(form, k, TYPED) for k in ("title", "about", "title_en", "about_en", "who")}


def _new_in(request: Request, user: Any, zone: str) -> str:
    """The zone an address names ("comun": the common one), if they look after its rooms."""
    mine, slug = _keeps(request, user), "" if zone == "comun" else zone
    if slug not in mine:
        raise HTTPException(404)
    return slug


@admin.get("/camere/zona/{zone}/noua")
def room_new(request: Request, zone: str, user: CurrentUser = Depends(require_user)):
    return _room_form(request, _new_in(request, user, zone))


@admin.post("/camere/zona/{zone}/noua")
async def room_make(request: Request, zone: str, user: CurrentUser = Depends(require_user)):
    return await run_in_threadpool(_make_room, request, user, zone, await _form(request))


def _make_room(request: Request, user: Any, zone: str, form: Any) -> Any:
    slug, said = _new_in(request, user, zone), _typed(form)
    try:
        made = rooms.make(request, user, slug, said)
    except RoomError as e:
        return _room_form(request, slug, None, said, 400, _why_not(request, e))
    toast(request, _words(request)("The room is made."))
    return _to_room(request, made.slug)


def _of_theirs(request: Request, user: Any, slug: str) -> tuple[Any, str]:
    return rooms.one(request.app.state.nest, _keeps(request, user), slug)


@admin.get("/camere/{slug}")
def room_page(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    room, zone = _of_theirs(request, user, slug)
    if room.closed_at is not None:  # opened again first, from the list
        return _to_room(request, slug)
    return _room_form(request, zone, room)


@admin.post("/camere/{slug}")
async def room_change(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    return await run_in_threadpool(_change_room, request, user, slug, await _form(request))


def _change_room(request: Request, user: Any, slug: str, form: Any) -> Any:
    (room, zone), said = _of_theirs(request, user, slug), _typed(form)
    if room.closed_at is not None:
        return _refused(request, slug, RoomError("closed"))
    try:
        rooms.change(request, user, room, zone, said)
    except RoomError as e:
        return _room_form(request, zone, room, said, 400, _why_not(request, e))
    toast(request, _words(request)("Saved."))
    return _to_room(request, slug)


def _refused(request: Request, slug: str, e: RoomError) -> RedirectResponse:
    """The page was old: the list as it is now, and why."""
    toast(request, _why_not(request, e), level="warning")
    return _to_room(request, slug)


@admin.post("/camere/{slug}/fixat")
async def room_pin(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    """The line pinned at the head of the room, or (``off``) taken away."""
    return await run_in_threadpool(_pin, request, user, slug, await _form(request))


def _pin(request: Request, user: Any, slug: str, form: Any) -> Any:
    room, zone = _of_theirs(request, user, slug)
    if room.closed_at is not None:
        return _refused(request, slug, RoomError("closed"))
    if form.get("off"):
        rooms.unpin(request, user, room, zone)
        toast(request, _words(request)("The line is taken off."))
        return _to_room(request, slug)
    try:
        rooms.pin(request, user, room, zone, form)
    except RoomError as e:
        return _room_form(request, zone, room, None, 400, pinned=form, wrong=_why_not(request, e))
    toast(request, _words(request)("The line stands at the head of the room."))
    return _to_room(request, slug)


@admin.post("/camere/{slug}/muta")
async def room_move(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    return await run_in_threadpool(_move_room, request, user, slug, str((await _form(request)).get("way") or ""))


def _move_room(request: Request, user: Any, slug: str, way: str) -> Any:
    room, zone = _of_theirs(request, user, slug)
    try:
        rooms.move(request, user, room, zone, way)
    except RoomError as e:
        return _refused(request, slug, e)
    return _to_room(request, slug)


@admin.post("/camere/{slug}/inchide")
def room_close(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    room, zone = _of_theirs(request, user, slug)
    try:
        rooms.close(request, user, room, zone)
    except RoomError as e:
        if e.code == "closed":
            return _refused(request, slug, e)
        return _room_form(request, zone, room, None, 400, _why_not(request, e))
    toast(request, _words(request)("The room is closed."))
    return _to_room(request, slug)


@admin.post("/camere/{slug}/deschide")
def room_reopen(request: Request, slug: str, user: CurrentUser = Depends(require_user)):
    room, zone = _of_theirs(request, user, slug)
    try:
        rooms.reopen(request, user, room, zone)
    except RoomError as e:
        return _refused(request, slug, e)
    toast(request, _words(request)("The room is open again."))
    return _to_room(request, slug)


# --- the forum's sections ---------------------------------------------------------------------------------------


shelver = require("forum.boards")  # whoever may make and change the forum's sections: the owner


SECTION = ("title", "about", "who", "starts")
REFUSED = {
    "title": "A section needs a name.",
    "wide": "Something is written in it already, so it cannot be opened to more people: who wrote there knew who reads it.",
}


def _to_section(request: Request, slug: str) -> RedirectResponse:
    to = _to(request, "forum")
    to.headers["location"] += f"#{slug}"
    return to


@admin.get("/forum")
def sections_page(request: Request, user: CurrentUser = Depends(shelver)):
    return _page(request, "sections", zones=sections.listed(request))


def _section_form(request: Request, zone: str, b: Any = None, said: Any = None, status: int = 200, error: str = "") -> Any:
    levels = module_state(request, "playhub-site")["levels"]
    if b is not None:
        choices = levels.choices(b.slug, zone)
        said = sections.form(request, b, zone) | {k: v for k, v in (said or {}).items() if v or k in ("title", "about")}
        said["who"] = said.get("who") or next((c["who"] for c in choices if c["on"]), "")
        kept = levels.kept(b.slug)
    else:
        choices, kept = [{"who": w, "may": True} for w in sections.WHOSE[bool(zone)]], False
        said = {"title": "", "about": "", "who": "members", "starts": "all"} | {k: v for k, v in (said or {}).items() if v}
    begun = sections.form(request, b, zone)["title"] if b is not None else ""
    return _page(request, "section", status, part=zone, one=b, begun=begun, said=said, choices=choices, kept=kept, error=REFUSED.get(error, ""),
                 opened=bool(zone and levels.games[zone].get("playable")), most={"title": sections.TITLE, "about": sections.ABOUT},
                 topics=forum.reach(request.app.state.nest.bindings.get("nest.db"), b.id)["topics"] if b is not None else 0,
                 raw=admin_url(request, "forum").rstrip("/"))  # fmt: skip


def _zone_named(request: Request, zone: str) -> str:
    slug = "" if zone == "comun" else zone
    if slug not in sections.zones(request):
        raise HTTPException(404)
    return slug


@admin.get("/forum/zona/{zone}/noua")
def section_new(request: Request, zone: str, user: CurrentUser = Depends(shelver)):
    return _section_form(request, _zone_named(request, zone))


@admin.post("/forum/zona/{zone}/noua")
async def section_make(request: Request, zone: str, user: CurrentUser = Depends(shelver)):
    return await run_in_threadpool(_make_section, request, user, zone, await _form(request))


def _make_section(request: Request, user: Any, zone: str, form: Any) -> Any:
    slug, said = _zone_named(request, zone), {k: _line(form, k, TYPED) for k in SECTION}
    try:
        made = sections.make(request, user, slug, said)
    except sections.Refused as e:
        return _section_form(request, slug, None, said, 400, str(e))
    toast(request, _words(request)("The section is made."))
    return _to_section(request, made)


@admin.get("/forum/{slug}")
def section_page(request: Request, slug: str, user: CurrentUser = Depends(shelver)):
    b, zone = sections.one(request, slug)
    return _section_form(request, zone, b)


@admin.post("/forum/{slug}")
async def section_change(request: Request, slug: str, user: CurrentUser = Depends(shelver)):
    return await run_in_threadpool(_change_section, request, user, slug, await _form(request))


def _change_section(request: Request, user: Any, slug: str, form: Any) -> Any:
    (b, zone), said = sections.one(request, slug), {k: _line(form, k, TYPED) for k in SECTION}
    try:
        sections.change(request, user, b, zone, said)
    except sections.Refused as e:
        return _section_form(request, zone, b, said, 400, str(e))
    toast(request, _words(request)("Saved."))
    return _to_section(request, slug)


@admin.post("/forum/{slug}/muta")
async def section_move(request: Request, slug: str, user: CurrentUser = Depends(shelver)):
    way = str((await _form(request)).get("way") or "")
    b, zone = await run_in_threadpool(sections.one, request, slug)
    await run_in_threadpool(sections.move, request, user, b, zone, way)
    return _to_section(request, slug)
