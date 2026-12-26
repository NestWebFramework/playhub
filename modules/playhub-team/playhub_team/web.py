"""What a member sees of the team on their own page: the invitation that waits for them, to take up or not; leaving."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from nest_auth import CurrentUser, act, entrust, let_enrol, other_way_in, require_user, session_token, told
from nest_auth.sessions import AccountError
from nest_db import Database

from nest import bound, render, toast, translator
from nest.host import module_state

from . import roles
from .panel import chips, zone_scope

router = APIRouter()


def _state(request: Request) -> dict[str, Any]:
    return module_state(request, "playhub-team")


@router.get("/eu/chemare")
def invitation(request: Request, user: CurrentUser = Depends(require_user)):
    """Only the one called finds it; for anybody else there is nothing here."""
    waits = _state(request)["people"].invitation(user.id)
    if waits is None:
        raise HTTPException(404)
    held = roles.parse(waits.held) & roles.FLAG
    page = render(
        request, "playhub-team/invitation.html", invite=waits, chips=chips(request, held), helpers=_state(request)["shown"](request),
    )  # fmt: skip
    page.headers["Cache-Control"] = "no-store"
    return page


@router.post("/eu/chemare")
def answer(
    request: Request, number: int = Form(0), answer: str = Form(""), user: CurrentUser = Depends(require_user),
    db: Database = bound(Database),
):  # fmt: skip
    """Taken up, once: the roles are theirs, and this browser may set their way into the panel. Or not now."""
    _, people, nest = translator(request).scoped("playhub-team")[0], _state(request)["people"], request.app.state.nest
    if answer not in ("yes", "no"):
        raise HTTPException(400)
    held = people.take(user.id, number)
    if held is None:
        toast(request, _("This invitation is no more."), level="warning")
        return RedirectResponse("/eu", status_code=303)
    if answer == "no":
        with act(request, user, "team.decline", f"account:{user.id}", before=told(held), scope=zone_scope(held), ask_why=False):
            pass
        toast(request, _("All right. Nothing changes for you."))
        return RedirectResponse("/eu", status_code=303)
    held &= roles.FLAG  # (nothing else is given here)
    was = people.by_hand(user.id)
    if not (held or people.held(user.id)):
        raise HTTPException(404)
    if held:
        try:
            with act(request, user, "team.accept", f"account:{user.id}", before=told(was), after=told(held | was), scope=zone_scope(held),
                     level="danger", ask_why=False):  # fmt: skip
                entrust(nest, db, user.id, held | was, user.id)
        except AccountError as e:
            raise HTTPException(400, translator(request).scoped("auth")[0](e.message, **e.params)) from None
        people.changed()
    if not other_way_in(nest, db, user.id):
        let_enrol(db, session_token(request))
    return RedirectResponse(f"{nest.module_state['auth']['urls']['panel']}?next={nest.admin_root}/playhub-team/", status_code=303)


@router.post("/eu/echipa/iesire")
def leave(request: Request, sure: str = Form(""), user: CurrentUser = Depends(require_user), db: Database = bound(Database)):
    """No longer PlayHub's keeper, by one's own will; the account stays a member's. A role from a game is laid down in the
    game, or goes with the link to it."""
    _, people = translator(request).scoped("playhub-team")[0], _state(request)["people"]
    was = people.by_hand(user.id)
    if not was or people.member(user.id) is None:
        raise HTTPException(404)
    if sure != "da":
        toast(request, _("Nothing changed: tick the box to say you are sure."), level="warning")
        return RedirectResponse("/eu#echipa", status_code=303)
    with act(request, user, "team.leave", f"account:{user.id}", before=told(was), scope=zone_scope(was), level="danger", ask_why=False):
        entrust(request.app.state.nest, db, user.id, set(), user.id)
    people.changed()
    toast(request, _("You are no longer PlayHub's keeper. Thank you for the help."))
    return RedirectResponse("/eu", status_code=303)
