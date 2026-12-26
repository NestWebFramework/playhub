"""The team's pages in the panel, /admin/playhub-team/…: reports, those kept from writing, news, the history; and for the owner
the people, calling somebody, and what each role may do. Everybody finds their own part; the rest is not there."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from nest_auth import CurrentUser, act, entrust, icons_of, require_user, told
from nest_auth.audit import ActRefused
from nest_auth.sessions import AccountError, close_all_sessions
from nest_content.service import ContentError
from nest_db import Database
from nest_proposals import service as proposals
from starlette.concurrency import run_in_threadpool

from nest import admin_url, bound, render, toast, translator
from nest.host import module_state

from . import history, news, reports, roles
from .roles import BY_KEY, ROLES, in_order, role_of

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


# --- reports -------------------------------------------------------------------------------------------


def first_page(request: Request, user: Any) -> str:
    """Where somebody begins who answers no reports: their news, else what they did."""
    return "noutati" if news.zones(user, _games(request)) else "istoric"


@admin.get("/")
def reports_page(request: Request, user: CurrentUser = Depends(require_user)):
    if not reports.judges(user):
        return _to(request, first_page(request, user))
    return _page(request, "reports", rows=reports.waiting(request, user), private=reports.private(request, user))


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


@admin.get("/echipa")
def team_page(request: Request, user: CurrentUser = Depends(owner)):
    people = _state(request)["people"]
    called = [{"id": i.user_id, "at": i.created_at, "until": i.expires_at, "chips": chips(request, roles.parse(i.held)),
               "name": u.name if (u := people.member(i.user_id)) else "?"} for i in people.called()]  # fmt: skip
    there = people.all()
    return _page(request, "team", faces=[*(p.id for p in there), *(c["id"] for c in called)], called=called,
                 people=[{"p": p, "chips": chips(request, p.held)} for p in there])  # fmt: skip


def _asked(form: Any, games: list[str]) -> set[roles.Held]:
    """The role chosen and its places; nothing when they do not go together."""
    role = BY_KEY.get(str(form.get("role") or ""))
    return roles.held(role, [str(x) for x in form.getlist("where")], games) if role else set()


def _call_page(request: Request, name: str, status: int = 200, error: str = "", form: Any = None) -> Any:
    people, games = _state(request)["people"], _games(request)
    found = people.named(name) if name.strip() else None
    plays = request.app.state.nest.lookup("people.marks", [found.id]) if found else None  # only what they show others too
    return _page(
        request, "call", status, faces=[found.id] if found else (), name=name, found=found, alike=people.alike(found) if found else False, error=error, roles=ROLES, games=games, days=_state(request)["days"](),
        plays=[m["text"] for m in (plays or {}).get(found.id, ())] if found else [], chips=chips(request, people.held(found.id)) if found else [],
        waits=people.invitation(found.id) if found else None, chosen=str(form.get("role") or "") if form else "moderator",
        where=[str(x) for x in form.getlist("where")] if form else [],
    )  # fmt: skip


@admin.get("/echipa/numeste")
def call_page(request: Request, nume: str = "", user: CurrentUser = Depends(owner)):
    return _call_page(request, nume[:80])


@admin.post("/echipa/numeste")
async def call(request: Request, user: CurrentUser = Depends(owner)):
    return await run_in_threadpool(_call, request, user, await _form(request))


def _call(request: Request, user: Any, form: Any) -> Any:
    _, people, games = _words(request), _state(request)["people"], _games(request)
    name = str(form.get("nume") or "")[:80]
    found = people.named(name)
    if found is None or found.id == user.id:
        return _call_page(request, name, 400, form=form)
    if form.get("cine") not in (None, str(found.id)):  # the name went to another since the page was opened
        return _call_page(request, name, 400, _("This name is another member's now. Look who it is before you call them."), form)
    if people.alike(found) and form.get("sure") != "1":
        return _call_page(request, name, 400, _("Another member's name looks like this one. Say that you looked who it is."), form)
    held = _asked(form, games)
    if not held:
        return _call_page(request, name, 400, _("Choose the role, and where."), form)
    if held <= people.held(found.id):
        return _call_page(request, name, 400, _("They have this role there already."), form)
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


def _change_page(request: Request, found: Any, status: int = 200, error: str = "") -> Any:
    people, games = _state(request)["people"], _games(request)
    held = people.held(found.id)
    grid = [{"role": r, "places": [{"place": p or "peste-tot", "on": roles.held(r, [p] if p else [], games) <= held} for p in roles.places_of(r, games)]}
            for r in ROLES]  # fmt: skip
    return _page(request, "change", status, faces=[found.id], found=found, grid=grid, error=error, chips=chips(request, held), waits=people.invitation(found.id))


@admin.get("/echipa/{user_id:int}")
def change_page(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    found = _member(request, user, user_id)
    if not _state(request)["people"].held(user_id):
        return _to(request, "echipa")  # called, not come yet
    return _change_page(request, found)


@admin.post("/echipa/{user_id:int}")
async def change(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    return await run_in_threadpool(_change, request, user, user_id, await _form(request))


def _change(request: Request, user: Any, user_id: int, form: Any) -> Any:
    found, _, games = _member(request, user, user_id), _words(request), _games(request)
    held: set[roles.Held] = set()
    for r in ROLES:
        asked = [str(x) for x in form.getlist(r.key)]
        if asked:
            held |= roles.held(r, asked, games)
    if not held:
        return _change_page(request, found, 400, _("Choose at least one role, or take them out of the team below."))
    was = _state(request)["people"].held(user_id)
    if held != was:
        _give(request, user, user_id, "team.change", held, was)
        toast(request, _("Saved. {name} opens the panel anew.", name=found.name))
    return _to(request, "echipa")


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
    """Out of the team at once: the roles, the open panel, the ways into it, and an invitation that waits."""
    found, people = _member(request, user, user_id), _state(request)["people"]
    if waits := people.invitation(user_id):
        _take_back(request, user, waits)
    if was := people.held(user_id):
        _give(request, user, user_id, "team.remove", set(), was)
    toast(request, _words(request)("{name} is no longer in the team.", name=found.name))
    return _to(request, "echipa")


@admin.post("/echipa/{user_id:int}/din-nou")
def renew(request: Request, user_id: int, user: CurrentUser = Depends(owner)):
    """A lost device: they are signed out everywhere, their ways into the panel end, and an invitation lets them set one
    again. The roles stay; one they were called to and did not answer yet waits with it."""
    found, people = _member(request, user, user_id), _state(request)["people"]
    held = people.held(user_id)
    if not held:
        raise HTTPException(404)
    _give(request, user, user_id, "team.renew", held, held, renew=True)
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
    return _page(request, "news_form", status, e=e, said=values, zone=zone, zones=mine, error=error,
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
    line: Callable[[str, int], str] = lambda name, most: " ".join(str(form.get(name) or "").split())[:most]  # noqa: E731
    said = {k: line(k, news.TITLE) for k in ("title", "title_en")} | {k: line(k, news.SHORT) for k in ("excerpt", "excerpt_en")}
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
