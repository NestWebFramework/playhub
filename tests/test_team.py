"""The team: PlayHub's keepers called and taking it up, the roles a game tells of, the panel opened apart, each with their own part of it, what they decide and
what they may not, the history, leaving. Every road is tried, not only the pages' own buttons."""

import asyncio
import json
import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import PANEL_PASSWORD as SECRET
from conftest import SILENT, THREE, TOLD, Browser, make, problem, propose, seeded, topic_of
from nest_auth import entrust, session_rights, staff, token_id
from nest_auth.judging import barred
from nest_auth.models import Grant
from nest_auth.permissions import held_by
from nest_chat import service as chat
from nest_vouch import service as vouch
from nest_vouch.models import Identity
from sqlalchemy import select, text
from test_site import words

BUSY = {"NEST_PLAYHUB__FORUM__POSTS_PER_MINUTE": "99", "NEST_PLAYHUB__CHAT__PER_MINUTE": "99", "NEST_PLAYHUB__AUTH__ADDRESS_ATTEMPTS": "500",
        "NEST_PLAYHUB__VOUCH__NEW_ACCOUNTS_PER_DAY": "500"}  # fmt: skip
PANEL, WAY = "/admin/playhub-team", "/cont/panel"
KEEPER = {("keeper", "")}  # PlayHub's: the one role given here
NAMES = {"keeper": "Vlaicu", "game": "Neagoe", "other": "Dochia", "moderator": "Stoica", "editor": "Ilinca"}
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPRSTUVXY0123456789"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("team"), **BUSY, **THREE))


@pytest.fixture(scope="module")
def owner(app):
    return Browser(app).team(name="Paznicul")


@pytest.fixture
def new(app):
    """A new member, each of another name; ``role``: what their game tells of them."""
    count = app.state.__dict__.setdefault("members", iter(LETTERS))

    def one(name=None, role=""):
        letter = next(count)
        b = Browser(app).player(letter, name or f"Omul {ord(letter)}", role=role)
        b.id = b.me()
        return b

    return one


def call(owner, b):
    r = owner.post(f"{PANEL}/echipa/numeste", nume=name_of(b))
    assert r.status_code == 303, words(r.text)[-600:]


def name_of(b):
    with b.db.session() as s:
        return s.scalar(text("SELECT name FROM auth_user WHERE id = :i"), {"i": b.id})


def accept(b, says="yes"):
    page = b.get("/eu/chemare").text
    return b.post("/eu/chemare", number=re.search(r'name="number" value="(\d+)"', page)[1], answer=says)


def open_first(b):
    """The first way in, set by the browser that took up the role."""
    r = b.post(f"{WAY}/password", new=SECRET, again=SECRET)
    assert r.status_code == 303, words(r.text)[-500:]
    return b


@pytest.fixture
def keeper(owner, new):
    """PlayHub's: called by the owner."""

    def one(role=""):
        b = new(role=role)
        call(owner, b)
        assert accept(b).headers["location"].startswith(WAY)
        return open_first(b)

    return one


@pytest.fixture
def helper(new):
    """One of Voievodate's team, come in from it, their panel open."""
    return lambda role: open_first(new(role=role))


def told(b, word, after=6):
    """What the game says of them from now on, and the next look at it, so many minutes later."""
    TOLD["voievodate-alfa", b.letter * 43] = word
    state, gone = b.nest.module_state, timedelta(minutes=after)
    with b.db.session() as s, s.begin():
        for g in s.scalars(select(Grant).where(Grant.user_id == b.id, Grant.source != "")):
            g.until -= gone
        for i in s.scalars(select(Identity).where(Identity.user_id == b.id, Identity.role_at.is_not(None))):
            i.role_at -= gone
    state["vouch"]["helpers"]._waits.clear()
    state["auth"]["matrix"].forget(b.id)
    state["vouch"]["helpers"].round()


def say(b, room, body):
    assert b.post(f"/discutii/{room}", body=body).status_code in (200, 303)
    return chat.history(b.db, f"hub.{room}", limit=1)[-1]["id"]


def line(number, b):
    """A message's own menu, in its room."""
    return f"/discutii/{chat.room_of(b.db, number).removeprefix('hub.')}/m/{number}"


def hidden(b, number):
    with b.db.session() as s:
        return bool(s.scalar(text("SELECT hidden FROM chat_message WHERE id = :i"), {"i": number}))


def report(b, number, reason="Jignire"):
    assert b.post(line(number, b), do="report", why=reason).status_code == 303


def by_menu(b, do, number, hours="24", why="x"):
    return b.post(line(number, b), do=do, hours=hours, why=why)


def judge(b, kind, number, **said):
    return b.post(f"{PANEL}/sesizari/{kind}/{number}", **said)


def seen(b):
    """The reports in one's list."""
    r = b.c.get(f"{PANEL}/", headers={"accept": "text/html"})
    return set(re.findall(r"/sesizari/(\w+/\d+)", r.text)) if r.status_code == 200 else r.status_code


# --- PlayHub's keeper: called, taking up, leaving --------------------------------------------------------


def test_one_is_called_by_their_exact_name_and_takes_up_the_role_once(app, owner, new):
    b, other = new("Măriuca"), new("Toader")
    for near in ("Măriuc", "Mariuca", "%", "Omul"):
        page = words(owner.get(f"{PANEL}/echipa/numeste?nume={near}").text)
        assert "Nu e niciun membru cu acest nume" in page and "Toader" not in page
    page = owner.get(f"{PANEL}/echipa/numeste?nume=măriuca").text  # large and small letters alike
    assert "Pe PlayHub de azi" in words(page) and "Joacă" not in words(page)  # what they do not show, the owner is not told either
    assert 'name="role"' not in page and 'name="where"' not in page and "Îngrijitor PlayHub" in page  # one role is given here
    # whatever else a form asks for, it is that role alone
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Măriuca", role="admin", where="voievodate").status_code == 303
    assert b.nest.module_state["playhub-team"]["people"].invitation(b.id).held == "keeper"
    assert "Ești chemat în echipă" in b.get("/eu").text and "Ești chemat în echipă" in b.get("/forum/notices").text
    assert "Ești chemat" not in other.get("/eu").text
    other.get("/eu/chemare", 404)
    assert Browser(app).get("/eu/chemare", 303)
    page = b.get("/eu/chemare").text
    assert "Îngrijitor PlayHub" in words(page) and "Ascunzi mesaje, oriunde" in page and "Nu dai roluri și nu schimbi setările" in page, words(page)
    number = re.search(r'name="number" value="(\d+)"', page)[1]
    assert other.post("/eu/chemare", number=number, answer="yes").headers["location"] == "/eu"  # another's: nothing
    assert held_by(b.db, other.id) == set() == held_by(b.db, b.id)
    r = b.post("/eu/chemare", number=number, answer="yes")
    assert r.headers["location"].startswith(WAY) and held_by(b.db, b.id) == KEEPER
    b.post("/eu/chemare", number=number, answer="yes")  # used
    b.get("/eu/chemare", 404)
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Măriuca").status_code == 400  # already


def test_an_invitation_is_refused_withdrawn_replaced_or_too_old(app, owner, new):
    b = new()
    call(owner, b)
    assert accept(b, "no").status_code == 303 and held_by(b.db, b.id) == set()
    call(owner, b)
    old = re.search(r'name="number" value="(\d+)"', b.get("/eu/chemare").text)[1]
    call(owner, b)  # in its place
    b.post("/eu/chemare", number=old, answer="yes")
    assert held_by(b.db, b.id) == set()
    assert owner.post(f"{PANEL}/echipa/{b.id}/retrage").status_code == 303
    b.get("/eu/chemare", 404)
    call(owner, b)
    page = b.get("/eu/chemare").text
    with b.db.session() as s, s.begin():
        s.execute(text("UPDATE playhub_team_invite SET expires_at = '2026-01-01 00:00:00.000000' WHERE user_id = :i"), {"i": b.id})
    b.post("/eu/chemare", number=re.search(r'name="number" value="(\d+)"', page)[1], answer="yes")
    assert held_by(b.db, b.id) == set()


def test_a_role_in_a_game_is_the_games_and_nobody_gives_it_here(app, owner, new):
    """No road of the panel's gives one by hand: not the team's pages, not the account's own."""
    b = new()
    page = owner.get(f"/admin/auth/{b.id}").text
    assert f'action="/admin/auth/{b.id}/grant"' not in page
    for path, said in ((f"{PANEL}/echipa/{b.id}", {"moderator": "voievodate"}), (f"/admin/auth/{b.id}/grant", {"role": "moderator", "scope": "game:voievodate"})):
        assert owner.post(path, **said).status_code in (400, 403, 404, 405), path
    assert held_by(b.db, b.id) == set()


def test_a_games_account_alone_opens_nothing_on_any_road(app, owner, new):
    b, writer = new(role="moderator"), new()
    bad = say(writer, "voievodate", "o vorba")
    report(new(), bad)
    # in the team, the panel not open: led to its step, and no right on any road
    assert b.get("/admin/", 303).headers["location"].startswith(WAY)
    assert b.c.get(f"{PANEL}/", headers={"accept": "application/json"}).status_code in (303, 401)
    told = judge(b, "room", bad, what="hide", why="x")
    assert told.status_code == 303 and told.headers["location"].startswith(WAY) and not hidden(b, bad)  # (led there, and nothing done)
    assert 'value="hide"' not in b.get(line(bad, b)).text
    assert by_menu(b, "hide", bad).status_code in (403, 404)
    assert by_menu(b, "mute", bad).status_code in (403, 404)
    b.get("/discutii/cancelaria-voievodate", 404)
    assert not hidden(b, bad)
    open_first(b)
    assert seen(b) == {f"room/{bad}"} and b.get("/discutii/cancelaria-voievodate")
    # the same account from another device: its game's sign-in is not enough, nor may it set a way of its own
    for role in ("", "moderator"):
        again = Browser(app)
        again.player(b.letter, "x", role=role)
        assert again.get("/admin/", 303).headers["location"].startswith(WAY)
        assert again.post(f"{WAY}/password", new="alta parola lunga", again="alta parola lunga").status_code == 403
        assert again.post(WAY, password="gresita de tot").status_code == 400
        assert again.post(WAY, password=SECRET).status_code == 303
        again.get(f"{PANEL}/")
    # a member of no team finds no panel at all
    for url in ("/admin/", f"{PANEL}/", f"{PANEL}/echipa", WAY):
        writer.get(url, 404)
    shown = words(writer.get("/admin/", 404).text)  # the words of any page that is not there, nothing of a panel
    assert shown == words(writer.get("/nu-exista", 404).text) and "Panoul echipei" not in shown
    head = re.search(r'(?s)<header.*?</header>', b.get("/admin/").text)[0]  # and those who have one find the way back
    assert "Panoul echipei" in head and "Înapoi pe PlayHub" in head
    assert f'href="{WAY}"' in b.get("/eu").text and WAY not in writer.get("/eu").text  # and to the step itself


def test_the_flag_taken_away_at_once_and_laid_down(app, owner, new, keeper):
    b = keeper()
    assert seen(b) is not None and b.get("/admin/")
    assert owner.post(f"{PANEL}/echipa/{b.id}/scoate").status_code == 303
    b.get("/admin/", 404)
    b.get(WAY, 404)
    assert held_by(b.db, b.id) == set() and "Omul" in b.get("/eu").text  # still signed in, as a member
    c = keeper()
    assert "Ești în echipă" in c.get("/eu").text
    assert c.post("/eu/cont", sure="da").status_code == 409  # the team is left first
    assert c.post("/eu/echipa/iesire").headers["location"] == "/eu#echipa" and held_by(c.db, c.id)
    c.post("/eu/echipa/iesire", sure="da")
    assert held_by(c.db, c.id) == set()
    c.get("/admin/", 404)
    assert c.post("/eu/cont", sure="da").status_code == 303


def test_both_the_flag_and_a_role_from_a_game_each_goes_alone(app, owner, new, keeper):
    b = keeper(role="editor")
    both = KEEPER | {("editor", "game:voievodate")}
    assert held_by(b.db, b.id) == both
    page = words(owner.get(f"{PANEL}/echipa/{b.id}").text)
    assert "Îngrijitor PlayHub" in page and "Redactor, Voievodate din Voievodate" in page
    assert owner.post(f"{PANEL}/echipa/{b.id}/scoate").status_code == 303
    assert held_by(b.db, b.id) == both - KEEPER
    assert b.get("/admin/", 303).headers["location"].startswith(WAY)  # opened anew after a change, as before
    assert b.post(WAY, password=SECRET).status_code == 303
    b.get(f"{PANEL}/noutati"), b.get(f"{PANEL}/opriti", 404)
    assert owner.post(f"{PANEL}/echipa/{b.id}/scoate").status_code == 303  # what the game gave is not taken here
    assert held_by(b.db, b.id) == both - KEEPER
    own = words(b.get("/eu").text)
    assert "vine din panoul jocului" in own and "Renunță la rol" not in own, own
    b.post("/eu/echipa/iesire", sure="da")
    assert held_by(b.db, b.id) == both - KEEPER


def test_a_lost_device_the_way_in_is_set_again(app, owner, keeper):
    b = keeper()
    owner.post(f"{PANEL}/echipa/{b.id}/din-nou")
    lost, b = b, Browser(b.app)  # they come in again through their game, on another device
    b.player(lost.letter, "x")
    b.id = lost.id
    assert b.get("/admin/", 303)
    assert b.post(WAY, password=SECRET).status_code == 400
    assert b.post(f"{WAY}/password", new=SECRET, again=SECRET).status_code == 403  # not before they take it up
    own = b.get("/eu").text  # they are in the team already: not called into it again
    assert "Pune-ți din nou intrarea în panou" in own and "Ești chemat în echipă" not in own
    assert "Intrarea ta în panou, din nou" in b.get("/eu/chemare").text
    log = owner.get(f"{PANEL}/istoric").text
    assert "→" not in re.search(r'(?s)<ol class="log">.*?</li>', log)[0]  # the role in words, once
    accept(b)
    open_first(b).get(f"{PANEL}/")
    assert held_by(b.db, b.id) == KEEPER


# --- the roles from the games ------------------------------------------------------------------------------


def _from(owner, b):
    """Their card in Echipa."""
    page = owner.get(f"{PANEL}/echipa").text
    return next((words(x) for x in re.findall(r'(?s)<article class="who">.*?</article>', page) if name_of(b) in x), "")


def test_the_game_says_who_is_of_its_team_and_the_panel_shows_whose_word_it_is(app, owner, helper):
    b = helper("moderator")
    assert held_by(b.db, b.id) == {("moderator", "game:voievodate")}
    card = _from(owner, b)
    assert "Moderator, Voievodate din Voievodate" in card and "nu răspunde" not in card, card
    page = owner.get(f"{PANEL}/echipa/{b.id}").text
    assert "/scoate" not in page and "/din-nou" in page and "<select" not in page and 'type="radio"' not in page
    assert "se dă și se ia în panoul jocului" in words(page)
    said = words(owner.get(f"{PANEL}/echipa").text)
    assert "se dau și se iau în panoul jocului" in said
    # who gave it, in the history: the game; and it is the owner's to read, not theirs nor PlayHub's keeper's
    log = _deeds(owner, "?ce=roluri&unde=voievodate")
    assert "Voievodate" in log and name_of(b) in log
    assert "Voievodate a dat un rol" in log and "a dat un rol" not in _deeds(b, "?ce=roluri")
    told(b, "none")
    row = next(x for x in re.findall(r"(?s)<li>.*?</li>", owner.get(f"{PANEL}/istoric?ce=roluri").text) if "a luat rolul" in x and name_of(b) in x)
    assert 'class="tag' not in row and "Moderator, Voievodate" in words(row), words(row)  # the game once, not twice


def test_changed_and_taken_away_in_the_game(app, owner, helper):
    b = helper("moderator")
    b.get(f"{PANEL}/opriti")
    told(b, "editor")
    b.get(f"{PANEL}/opriti", 303)  # shut: opened anew after a change
    assert b.post(WAY, password=SECRET).status_code == 303
    b.get(f"{PANEL}/opriti", 404), b.get(f"{PANEL}/noutati")
    told(b, "none")
    b.get("/admin/", 404), b.get(WAY, 404)
    assert held_by(b.db, b.id) == set() and _from(owner, b) == "" and "Ești în echipă" not in b.get("/eu").text
    assert b.post(f"{WAY}/password", new=SECRET, again=SECRET).status_code in (403, 404)


def test_the_open_live_page_of_the_teams_room_closes_with_the_role(app, helper):
    """What they hear is shut at the next asking, the page itself still open; a member's rooms they may read go on."""
    b = helper("moderator")
    live, find, room = app.state.nest.module_state["hub"]["live"], app.state.nest.broker.find, "hub.live.cancelaria-voievodate"
    request = lambda: SimpleNamespace(app=app, cookies=dict(b.c.cookies), headers={}, state=SimpleNamespace(user=session_rights(app, token_id(b.c.cookies["nest_session"]))))  # noqa: E731

    async def go():
        heard = []
        page = await find(room).connect(request(), room, lambda event, _data: heard.append(event))
        assert page in live.pages and "cancelaria-voievodate" in page.rooms
        await asyncio.to_thread(told, b, "none")
        for _ in range(500):
            if page not in live.pages and heard[-1:] == ["closed"]:  # (said a moment after, from another thread)
                break
            await asyncio.sleep(0.01)
        assert page not in live.pages and heard[-1:] == ["closed"], heard
        assert not find(room).authorize(request(), room)

    asyncio.run(go())
    assert b.c.get(f"/_nest/events?topic={room}").status_code == 403
    b.get("/discutii/cancelaria-voievodate", 404), b.get("/discutii/taverna")


def test_a_word_playhub_does_not_know_and_the_administrators_are_no_roles(app, new):
    for word in ("admin", "gamemaster", "observer", "owner"):
        b = new(role=word)
        assert held_by(b.db, b.id) == set(), word
        b.get("/admin/", 404)


def test_a_silent_game_is_told_of_plainly(app, owner, helper):
    b = helper("keeper")
    told(b, SILENT, after=10)
    assert b.get("/admin/") and "Voievodate nu răspunde. Prima întrebare fără răspuns: azi" in words(owner.get(f"{PANEL}/echipa").text)
    told(b, SILENT, after=55)
    assert "în așteptare: jocul nu răspunde" in _from(owner, b), _from(owner, b)
    b.get(f"{PANEL}/", 303)
    assert "Jocul nu răspunde acum" in words(b.get("/eu").text)
    page = words(b.get(WAY, 503).text)  # nothing to open until the game answers
    assert "Voievodate" in page and "nu răspunde" in page, page
    told(b, "keeper")
    b.get("/admin/")  # awake, and the panel open as it was
    assert "nu răspunde" not in words(owner.get(f"{PANEL}/echipa").text)


def test_a_helper_deletes_the_account_and_the_role_goes_with_it(app, owner, helper):
    b = helper("moderator")
    r = b.post("/eu/cont", sure="da")
    assert r.status_code == 303, words(r.text)[-400:]
    with owner.db.session() as s:
        assert not s.scalar(text("SELECT count(*) FROM auth_grant WHERE user_id = :i"), {"i": b.id})
        assert not s.scalar(text("SELECT count(*) FROM vouch_identity WHERE user_id = :i"), {"i": b.id})


def test_the_link_with_the_game_undone_takes_the_role_away(app, owner, helper):
    b = helper("moderator")
    vouch.link(b.db, "principate", "y" * 43, b.id)  # another way in, so that this one may go
    (here,) = [i.id for i in vouch.identities(b.db, b.id) if i.iss == "voievodate-alfa"]
    r = b.post("/intra/unlink", identity=here)
    assert r.status_code == 303 and held_by(b.db, b.id) == set(), words(r.text)[-400:]
    b.get("/admin/", 404)


def test_a_role_given_by_hand_before_goes_at_the_start_and_the_history_says_so(app, owner, new):
    b, c = new(role="editor"), new()
    people = app.state.nest.module_state["playhub-team"]["people"]
    entrust(app.state.nest, b.db, b.id, KEEPER | {("moderator", "zone:common"), ("moderator", "game:voievodate")})
    entrust(app.state.nest, c.db, c.id, {("editor", "zone:common")})
    waits = new()
    people.call(waits.id, {("moderator", "zone:common")}, owner.me(), 7)
    people.only_from_games(app.state.nest)
    assert held_by(b.db, b.id) == KEEPER | {("editor", "game:voievodate")} and held_by(c.db, c.id) == set()
    assert people.invitation(waits.id) is None
    log = _deeds(owner, "?ce=roluri")
    assert log.count("Rolurile într-un joc vin acum din joc.") == 3, log
    people.only_from_games(app.state.nest)  # nothing left to do
    assert _deeds(owner, "?ce=roluri") == log


def test_the_old_levels_held_everywhere_go_at_the_start_too(app, owner, new):
    b, people = new(), app.state.nest.module_state["playhub-team"]["people"]
    entrust(app.state.nest, b.db, b.id, {("moderator", ""), ("keeper", "")})
    second = staff.create(b.db, "al.doilea@example.ro", "Al doilea", "editor")
    people.only_from_games(app.state.nest)
    assert held_by(b.db, b.id) == KEEPER and held_by(b.db, second.id) == set() and held_by(b.db, owner.me()) == {("admin", "")}
    assert "Al doilea" not in words(owner.get(f"{PANEL}/echipa").text)


def test_the_accounts_pages_give_none_of_the_team_s_roles(app, owner, new, keeper):
    """No second way beside Echipa and the games: neither on an account's page nor by an account for the panel alone."""
    b, k = new(), keeper()
    page = owner.get(f"/admin/auth/{b.id}").text
    assert re.findall(r'name="role" value="(\w+)"', page) == ["admin"] and 'name="scope"' not in page and "Roluri doar" not in page
    for more in ({"role": "moderator"}, {"roles": "keeper"}):
        assert owner.post(f"/admin/auth/{b.id}", active="1", why="proba", **more).status_code == 403
    assert owner.post(f"/admin/auth/{b.id}/grant", role="moderator", scope="game:voievodate", why="proba").status_code == 403
    assert "/admin/auth/new" not in owner.get("/admin/auth/team").text
    owner.get("/admin/auth/new", 404)
    owner.post("/admin/auth/new", name="Alt", email="alt@example.ro", role="moderator", why="proba")
    assert held_by(b.db, b.id) == set() and "Alt" not in words(owner.get("/admin/auth/team").text).split()
    assert owner.post(f"/admin/auth/{k.id}", active="1", why="proba").status_code == 303 and held_by(k.db, k.id) == KEEPER


def test_a_second_role_is_taken_with_the_panel_open(app, new, keeper):
    """PlayHub's keeper given a role in the game: come in from it on a device where the panel is shut, they read what to do."""
    k = keeper()
    there = Browser(app).player(k.letter, "", role="moderator")
    assert held_by(k.db, k.id) == KEEPER
    assert "Rolul tău din Voievodate nu e încă aici" in words(there.get("/eu").text)
    k.player(k.letter, "", role="moderator")  # signed in, the panel open
    assert held_by(k.db, k.id) == KEEPER | {("moderator", "game:voievodate")}
    assert k.post(WAY, password=SECRET).status_code == 303


# --- each with their own part ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def team(app, owner):
    """One of each kind, their panel open."""
    out = {"owner": owner}
    for letter, (key, role, world) in {
        "_": ("keeper", "", "voievodate-alfa"), "-": ("game", "keeper", "voievodate-alfa"), "W": ("moderator", "moderator", "voievodate-alfa"),
        "Q": ("other", "moderator", "principate"), "Z": ("editor", "editor", "voievodate-alfa"),
    }.items():  # fmt: skip
        b = Browser(app).player(letter, NAMES[key], world, role=role)
        b.id = b.me()
        if key == "keeper":
            call(owner, b)
            accept(b)
        out[key] = open_first(b)
    return out


PAGES = {
    "": {"owner", "keeper", "game", "moderator", "other"},
    "opriti": {"owner", "keeper", "game", "moderator", "other"},
    "istoric": {"owner", "keeper", "game", "moderator", "other", "editor"},
    "propuneri": {"owner", "keeper", "game"},
    "noutati": {"owner", "keeper", "game", "editor"},
    "noutati/nou": {"owner", "keeper", "game", "editor"},
    "echipa": {"owner"},
    "echipa/numeste": {"owner"},
    "drepturi": {"owner"},
}


def test_each_finds_only_their_pages(team):
    for page, who in PAGES.items():
        for key, b in team.items():
            r = b.c.get(f"{PANEL}/{page}", headers={"accept": "text/html"})
            wanted = 200 if key in who else 303 if page == "" else 404
            assert r.status_code == wanted, (page, key, r.status_code)
    for key, b in team.items():
        if key == "owner":
            continue
        for path in (f"echipa/{b.id}/scoate", f"echipa/{b.id}/din-nou", f"echipa/{b.id}/retrage", "echipa/numeste"):
            assert b.post(f"{PANEL}/{path}", nume=name_of(b)).status_code == 404, (key, path)
        menu = words(re.search(r'(?s)<nav class="admin-nav".*?</nav>', b.get("/admin/").text)[0])
        assert "Numai tu" not in menu and "Setări" not in menu and "Echipa" not in menu, (key, menu)
        assert ("Mesaje private" in menu) is ("Semne" in menu) is (key == "keeper") and ("Propuneri" in menu) is (key in PAGES["propuneri"]), (key, menu)
        assert ("Raportări" in menu) is (key != "editor") and ("Noutăți" in menu) is (key in PAGES["noutati"]), (key, menu)


def _addresses(app):
    """Every address of the panel, its parameters filled in: (method, path, module)."""
    from nest_admin import languages, modules, regions, settings, themes  # noqa: PLC0415

    nest = app.state.nest
    found = [(nest.admin_root + r.path, "admin", r) for x in (languages, modules, regions, settings, themes) for r in x.router.routes]
    found += [(p.base + r.path, p.module, r) for p in nest.admin_pages for r in p.router.routes if hasattr(r, "methods")]
    return sorted({(m, re.sub(r"{\w+:int}", "999999", re.sub(r"{\w+}", "none", path)), module)
                   for path, module, r in found for m in ("GET", "POST") if m in (r.methods or ())})  # fmt: skip


def test_no_other_page_of_the_panel_opens_to_a_helper(app, team):
    """Every page and form of the panel, asked for by each helper: only the team's own answer."""
    found = _addresses(app)
    assert len(found) > 100
    for key, b in team.items():
        opened = set()
        for method, path, module in found:
            if key == "owner" or module == "playhub-team":
                continue
            r = b.c.get(path, headers={"accept": "text/html"}) if method == "GET" else b.post(path)
            if path == "/admin/themes/preview/stop":  # one's own look back as it was
                continue
            if r.status_code not in (401, 403, 404, 405):
                opened.add((module, method, path, r.status_code))
        # the keeper of all PlayHub is a moderator by role: the chat's own page leads to the team's; what it takes is judged alike.
        # Both keepers read the letters about their part (test_access.py says which)
        letters = {"/admin/contact/"} if key in ("keeper", "game") else set()
        # the private messages somebody reported and the members' icons: PlayHub's keeper, nobody of a game's team
        letters |= {"/admin/messages/", "/admin/avatars/"} if key == "keeper" else set()
        chat = {"/admin/chat/", "/admin/chat/mute/999999", "/admin/chat/unmute/999999"} if key == "keeper" else set()
        assert {x[2] for x in opened} <= letters | chat, key


# --- deciding -----------------------------------------------------------------------------------------


def test_reports_wait_for_those_of_the_place_with_the_messages_around(app, team, new):
    ana, dan, watcher = new(), new(), new()
    say(ana, "voievodate", "podul trebuia votat")
    bad = say(dan, "voievodate", "sa taci <b>tu</b>")
    say(ana, "voievodate", "sa vorbim frumos")
    report(watcher, bad, "Nu e prima oara")
    t = dan.post("/forum/istoria-noastra/new", title="Ceva", body="vorbe rele aici").headers["location"]
    post = _first_post(dan, t)
    assert watcher.post(f"/forum/p/{post}/report", reason="reclama").status_code == 303
    here, common = f"room/{bad}", f"forum/{post}"
    for key, wanted in {"owner": {here, common}, "keeper": {here, common}, "game": {here}, "moderator": {here}, "other": set()}.items():
        assert seen(team[key]) & {here, common} == wanted, key
    page = team["moderator"].get(f"{PANEL}/sesizari/{here}").text
    said = words(page)
    assert said.index("podul trebuia") < said.index("sa taci") < said.index("sa vorbim frumos") and "<b>tu</b>" not in page
    assert "Nu e prima oara" in said and name_of(watcher) not in said  # who reported is not told
    assert "O săptămână" in said and "O lună" not in said and "Numai la Voievodate" in said
    assert "O lună" in words(team["game"].get(f"{PANEL}/sesizari/{here}").text)
    team["moderator"].get(f"{PANEL}/sesizari/{common}", 404)
    assert judge(team["moderator"], *common.split("/"), what="hide", why="x").status_code == 404  # not theirs: nothing done
    assert not hidden(dan, bad) and seen(team["keeper"]) >= {common}
    assert judge(team["editor"], *here.split("/"), what="hide", why="x").status_code == 404
    # why, how long: asked for
    m = team["moderator"]
    assert judge(m, "room", bad, what="hide").status_code == 400
    assert judge(m, "room", bad, what="stop", hours="720", why="Jignire").status_code == 400
    assert judge(m, "room", bad, what="stop", hours="9999", why="Jignire").status_code == 400
    assert judge(m, "room", bad, what="stop", hours="72", why="Jignire, regula 1").status_code == 303
    assert hidden(dan, bad) and chat.muted_until(dan.db, dan.id, scope="game:voievodate")
    assert chat.muted_until(dan.db, dan.id) is None
    for b in (team["owner"], team["game"], m):
        assert here not in seen(b)
    # the one stopped reads why; writes elsewhere, not there, on neither road
    mine = words(dan.get("/eu").text)
    assert "Un mesaj al tău a fost ascuns" in mine and "Ai fost oprit din scris" in mine and "Jignire, regula 1" in mine
    assert name_of(m) not in mine
    say(dan, "taverna", "buna seara")
    assert dan.post("/discutii/voievodate", body="iar eu").status_code in (400, 403)
    for write, said in (("/forum/voievodate-ghiduri/new", {"title": "Iar", "body": "eu"}),
                        ("/jocuri/voievodate/propuneri/new", {"title": "Iar", "body": "eu", "anyway": "1"})):
        assert dan.post(write, **said).status_code in (400, 403)
    assert judge(team["keeper"], "forum", post, what="nothing").status_code == 303 and common not in seen(team["owner"])


def _first_post(b, address):
    number = int(re.search(r"/t/(\d+)", address)[1])
    with b.db.session() as s:
        return s.scalar(text("SELECT min(id) FROM forum_post WHERE topic_id = :t"), {"t": number})


def test_a_moderators_week_is_not_made_longer(app, team, new):
    dan, m = new(), team["moderator"]
    first, second, third = (say(dan, "voievodate", x) for x in ("una", "doua", "trei"))
    report(new(), first), report(new(), second)
    assert judge(m, "room", first, what="stop", hours="168", why="una").status_code == 303
    until = chat.muted_until(dan.db, dan.id, scope="game:voievodate")
    with dan.db.session() as s, s.begin():  # five days later
        s.execute(text("UPDATE chat_mute_in SET until = datetime(until, '-5 days') || '.000000' WHERE user_id = :i"), {"i": dan.id})
        s.execute(text("DROP TRIGGER IF EXISTS auth_audit_no_update"))
        names = [n for n in s.scalars(text("SELECT name FROM sqlite_master WHERE type = 'trigger'"))]
        kept = {n: s.scalar(text("SELECT sql FROM sqlite_master WHERE name = :n"), {"n": n}) for n in names if "audit" in n}
        for n in kept:
            s.execute(text(f"DROP TRIGGER {n}"))
        s.execute(text("UPDATE auth_audit SET at = datetime(at, '-5 days') || '.000000' WHERE account = :i"), {"i": dan.id})
        for sql in kept.values():
            s.execute(text(sql))
    r = judge(m, "room", second, what="stop", hours="168", why="doua")
    assert r.status_code == 403 and "cel mult 7 zile" in words(r.text), words(r.text)[:900]
    assert not hidden(dan, second)  # refused: nothing done
    # by the rooms' own menu, by the forum, by the chat's JSON: the same
    assert by_menu(m, "mute", second, "168").status_code == 403
    assert chat.muted_until(dan.db, dan.id, scope="game:voievodate") < until
    # let go and stopped anew: still the same week
    assert m.post(f"{PANEL}/opriti/{dan.id}", scope="game:voievodate", why="gata").status_code == 303
    assert chat.muted_until(dan.db, dan.id, scope="game:voievodate") is None
    assert judge(m, "room", second, what="stop", hours="168", why="iar").status_code == 403
    assert judge(m, "room", second, what="stop", hours="24", why="iar").status_code == 303
    # the keeper of the game may give more; the moderator does not undo it
    assert by_menu(team["game"], "mute", third, "720", "prea des").status_code == 200
    m.post(f"{PANEL}/opriti/{dan.id}", scope="game:voievodate")
    assert chat.muted_until(dan.db, dan.id, scope="game:voievodate") > until
    assert "Lasă-l să scrie" not in _row(m, dan) and "Lasă-l să scrie" in _row(team["game"], dan)
    assert name_of(dan) not in words(team["other"].get(f"{PANEL}/opriti").text)
    assert team["other"].post(f"{PANEL}/opriti/{dan.id}", scope="game:voievodate").status_code == 404


def _row(b, member):
    page = b.get(f"{PANEL}/opriti").text
    return next(words(x) for x in re.findall(r"(?s)<article.*?</article>", page) if name_of(member) in x)


def test_nobody_judges_themselves_nor_one_above(app, team, new):
    m, game, watcher = team["moderator"], team["game"], new()
    own, over, top = say(m, "voievodate", "eu insumi"), say(game, "voievodate", "de mai sus"), say(team["owner"], "voievodate", "de tot")
    for number in (own, over, top):
        report(watcher, number)
    mine = {f"room/{n}" for n in (own, over, top)}
    assert seen(m) & mine == set() and seen(game) & mine == {f"room/{own}"}
    assert seen(team["keeper"]) & mine == {f"room/{own}", f"room/{over}"} and seen(team["owner"]) & mine == mine
    for number in (own, over, top):
        judge(m, "room", number, what="hide", why="x")
        assert by_menu(m, "hide", number).status_code in (403, 404)
        assert by_menu(m, "mute", number).status_code in (400, 403, 404)
        assert not hidden(m, number)
    assert chat.muted_until(m.db, game.id, scope="game:voievodate") is None and chat.muted_until(m.db, m.id, scope="game:voievodate") is None
    assert judge(game, "room", own, what="hide", why="regula 1").status_code == 303


def test_a_report_passed_up_waits_for_those_above(app, team, new):
    here, common = say(new(), "voievodate", "nu stiu ce sa fac"), say(new(), "taverna", "nici aici")
    report(new(), here), report(new(), common)
    assert judge(team["moderator"], "room", here, up="1", why="nu mă pricep").status_code == 303
    assert f"room/{here}" not in seen(team["moderator"]) and f"room/{here}" in seen(team["game"])
    assert "nu mă pricep" in team["game"].get(f"{PANEL}/sesizari/room/{here}").text
    judge(team["game"], "room", here, up="1")
    assert f"room/{here}" not in seen(team["game"]) and f"room/{here}" in seen(team["keeper"])
    judge(team["keeper"], "room", here, up="1")
    assert f"room/{here}" not in seen(team["keeper"]) and f"room/{here}" in seen(team["owner"])
    assert judge(team["owner"], "room", here, up="1").status_code == 400  # nobody above
    judge(team["keeper"], "room", common, up="1")  # the common places have PlayHub's keepers, then the owner
    assert f"room/{common}" not in seen(team["keeper"]) and f"room/{common}" in seen(team["owner"])
    judge(team["owner"], "room", here, what="nothing")
    assert f"room/{here}" not in seen(team["owner"])


def test_an_idea_somebody_reported_is_judged_with_the_others(app, team, new):
    """In the game's zone; hidden, the whole idea goes, and comes back from its own page. Nobody goes around one passed up."""
    dan, watcher = new(), new()
    page, other = propose(dan, "Un pod la Orhei", "vorbe rele"), propose(dan, "Alt pod", "alte vorbe")
    first, second = (_first_post(dan, f"/t/{topic_of(dan, x)}") for x in (page, other))
    for number in (first, second):
        assert watcher.post(f"/forum/p/{number}/report", reason="urât").status_code == 303
    for key, wanted in {"owner": True, "keeper": True, "game": True, "moderator": True, "other": False}.items():
        assert (f"forum/{first}" in seen(team[key])) is wanted, key
    m = team["moderator"]
    said = words(m.get(f"{PANEL}/sesizari/forum/{first}").text)
    assert "Propuneri" in said and "vorbe rele" in said and "Ascund propunerea" in said and "Vezi la locul lui" in said
    assert judge(m, "forum", first, what="hide", why="regula 2").status_code == 303
    assert f"forum/{first}" not in seen(team["owner"]) and "Un pod la Orhei" not in watcher.get("/jocuri/voievodate/propuneri/").text
    watcher.get(page, 404)
    assert "Un mesaj al tău a fost ascuns" in words(dan.get("/eu").text) and "regula 2" in dan.get("/eu").text
    assert m.post(f"/forum/t/{topic_of(dan, page)}/moderate", action="show").status_code == 303 and "vorbe rele" in watcher.get(page).text
    # passed up: neither by the idea's own page, nor by the forum's roads
    judge(m, "forum", second, up="1", why="nu știu")
    topic = topic_of(dan, other)
    assert m.post(f"/forum/t/{topic}/moderate", action="hide", why="x").status_code == 403
    assert m.post(f"/forum/p/{second}/hide", hidden="1", why="x").status_code == 403
    assert m.post(f"/forum/reports/{second}/keep", why="x").status_code == 403
    assert "alte vorbe" in watcher.get(other).text and judge(team["game"], "forum", second, what="nothing").status_code == 303


def test_a_private_message_somebody_reported(app, team, new):
    """PlayHub's keeper and the owner, never a game's team; and what is about one of the two waits for the owner."""
    dan, ana = new(), new()

    def shown(by, to, body):
        assert by.post(f"/mesaje/with/{to.id}", body=body).status_code == 303
        page = to.get(f"/mesaje/with/{by.id}").text
        number = max(int(n) for n in re.findall(rf"/mesaje/with/{by.id}/report/(\d+)", page))
        assert to.post(f"/mesaje/with/{by.id}/report/{number}", reason="semnal").status_code == 200

    ana.post("/mesaje/settings", who="anyone")
    shown(dan, ana, "vorba din privat"), shown(team["keeper"], ana, "vorba ingrijitorului")
    for key in ("game", "moderator", "other", "editor"):
        assert "Mesaj privat" not in words(team[key].get("/admin/").text) and "privat raportat" not in words(team[key].c.get(f"{PANEL}/").text)
        for r in (team[key].c.get("/admin/messages/"), team[key].post("/admin/messages/1", do="hide")):
            assert r.status_code in (403, 404)
    assert "Un mesaj privat raportat" in words(team["keeper"].get(f"{PANEL}/").text)
    assert "2 mesaje private raportate" in words(team["owner"].get(f"{PANEL}/").text)
    page = team["keeper"].get("/admin/messages/").text
    assert "vorba din privat" in page and "vorba ingrijitorului" not in page and "O lună" not in page and "30 de zile" in words(page)
    numbers = [int(n) for n in re.findall(r'action="/admin/messages/(\d+)"', team["owner"].get("/admin/messages/").text)]
    hers = next(int(n) for n in re.findall(r'action="/admin/messages/(\d+)"', page))
    assert len(numbers) == 2 and team["keeper"].post(f"/admin/messages/{next(n for n in numbers if n != hers)}", do="keep").status_code == 404
    assert team["keeper"].post(f"/admin/messages/{hers}", do="hide", why="regula 1").status_code == 303
    assert "Un mesaj privat al tău a fost ascuns" in words(dan.get("/eu").text)
    said = _deeds(team["owner"], "?ce=ascunse")
    assert "a ascuns un mesaj privat raportat" in said and "din privat" not in said
    assert "mesaj privat" not in _deeds(team["game"])


# --- the history, the news, the mark ---------------------------------------------------------------------


def _deeds(b, query=""):
    return words(re.search(r'(?s)<ol class="log">.*?</ol>', b.get(f"{PANEL}/istoric{query}").text)[0])


def test_the_history_as_far_as_each_may_read_it(app, team, new):
    here, common = say(new(), "voievodate", "text ascuns unu"), say(new(), "taverna", "text ascuns doi")
    report(new(), here), report(new(), common)
    judge(team["moderator"], "room", here, what="hide", why="motivul unu")
    judge(team["keeper"], "room", common, what="hide", why="motivul doi")
    for key, wanted in {"owner": (1, 1, 1), "keeper": (1, 1, 0), "game": (1, 0, 0), "moderator": (1, 0, 0), "other": (0, 0, 0), "editor": (0, 0, 0)}.items():
        said = _deeds(team[key])
        got = (*(int(x in said) for x in ("motivul unu", "motivul doi")), int("a chemat în echipă" in _deeds(team[key], "?ce=roluri")))
        assert got == wanted, (key, got)
        assert "text ascuns" not in said
    owner = team["owner"]
    assert "motivul doi" not in _deeds(owner, "?unde=voievodate") and "motivul doi" in _deeds(owner, "?unde=comun")
    assert "a chemat" not in _deeds(owner, "?ce=ascunse") and "motivul" not in _deeds(owner, "?ce=roluri")
    assert "motivul unu" not in _deeds(owner, f"?cine={team['keeper'].id}")
    for odd in ("?cine=x&unde=%27&ce=zz&older=zz", "?cine=99999999999999999", "?unde=" + "a" * 500):
        team["moderator"].get(f"{PANEL}/istoric{odd}")
    assert "a chemat" not in _deeds(team["keeper"], "?ce=roluri")


def test_news_are_written_in_ones_own_zone_in_both_languages(app, team):
    editor, owner = team["editor"], team["owner"]
    said = {"title": "Târg de iarnă", "excerpt": "Pe scurt", "body": "Primul <b>rând</b>\nși al doilea.\n\nAlt paragraf.",
            "title_en": "Winter fair", "body_en": "In English."}  # fmt: skip
    assert editor.post(f"{PANEL}/noutati/nou", zone="", **said).status_code == 404
    assert editor.post(f"{PANEL}/noutati/nou", zone="principate", **said).status_code == 404
    assert editor.post(f"{PANEL}/noutati/nou", zone="voievodate", title="x", body="").status_code == 400
    assert editor.post(f"{PANEL}/noutati/nou", zone="voievodate", **said).status_code == 303
    assert "Târg de iarnă" in editor.get("/jocuri/voievodate/noutati/").text
    assert "Winter fair" in editor.get("/en/jocuri/voievodate/noutati/").text
    number = int(re.search(r"/noutati/(\d+)", editor.get(f"{PANEL}/noutati").text)[1])
    ticked = lambda page: re.findall(r'name="zone" value="([^"]*)" checked', team["keeper"].get(f"{PANEL}/{page}").text)  # noqa: E731
    assert (len(ticked("noutati/nou")), ticked(f"noutati/{number}")) == (1, ["voievodate"])  # else saving would move it
    page = editor.get(f"{PANEL}/noutati/{number}").text
    assert "Primul &lt;b&gt;rând&lt;/b&gt;\nși al doilea.\n\nAlt paragraf." in page and "In English." in page
    path = re.search(r'href="(/noutati/targ[^"]+)"', editor.get(f"{PANEL}/noutati").text)[1]
    assert "<b>rând</b>" not in editor.get(path).text
    assert editor.post(f"{PANEL}/noutati/{number}", zone="voievodate", **{**said, "title": "Târg de primăvară"}).status_code == 303
    assert "Târg de primăvară" in editor.get(path).text  # its address stays
    with editor.db.session() as s:
        others = s.scalar(text("SELECT id FROM content_entry WHERE type = 'noutate' AND id != :n"), {"n": number})
    editor.get(f"{PANEL}/noutati/{others}", 404)
    assert editor.post(f"{PANEL}/noutati/{others}/scoate").status_code == 404
    assert team["moderator"].post(f"{PANEL}/noutati/{number}/scoate").status_code == 404
    assert editor.post(f"{PANEL}/noutati/{number}/scoate").status_code == 303
    assert "Târg" not in editor.get("/jocuri/voievodate/noutati/").text and "a scris noutăți" in _deeds(owner)
    # word in Anunțuri: PlayHub's keepers and the owner, nobody of a game's team
    assert editor.post("/discutii/anunturi", body="vești").status_code in (400, 403, 404)
    assert team["other"].post("/discutii/anunturi", body="vești").status_code in (400, 403, 404)
    assert team["keeper"].post("/discutii/anunturi", body="vești de la îngrijitor").status_code in (200, 303)


def test_the_mark_beside_the_name_where_they_are_of_the_team(app, team, new):
    m, reader = team["moderator"], new()
    say(m, "voievodate", "aici sunt echipa"), say(m, "taverna", "aici sunt un om")
    shown = lambda room, said: next(x for x in re.findall(r'(?s)<li[^>]*class="hub-line.*?</li>', reader.get(f"/discutii/{room}").text) if said in x)  # noqa: E731
    mark = '<span class="hub-team">echipă'
    assert mark in shown("voievodate", "aici sunt echipa") and mark not in shown("taverna", "aici sunt un om")
    for board, wanted in {"voievodate-ghiduri": True, "despre-playhub": False}.items():
        t = m.post(f"/forum/{board}/new", title=f"In {board}", body="un gand").headers["location"]
        assert ("forum-staff" in reader.get(t).text) is wanted, board
    # under a proposal and a problem as in the rooms: their own idea, a reply
    idea, others, fault = propose(m, "Un han la drum", "gând"), propose(reader, "Un iaz", "gând"), problem(app, (71, "Poarta scârțâie", "Tare."))[0]
    assert "forum-staff" in reader.get(idea).text and "forum-staff" not in reader.get(others).text + reader.get(fault).text
    for page in (others, fault):
        topic = int(re.search(r'/forum/t/(\d+)/reply', m.get(page).text)[1])
        assert m.post(f"/forum/t/{topic}/reply", body="Am văzut.").status_code == 303
        said = reader.get(page).text
        assert "Am văzut." in said and said.count("forum-staff") == 1, page


def test_the_mark_waits_for_the_panel_and_goes_with_the_role(app, new):
    """Nobody is shown as the team before they opened the panel once, having read of it; nor after the game took the role away
    or stopped answering, when nobody below is kept from judging them either."""
    b = new(role="keeper")
    say(b, "voievodate", "cuvinte ale unui nou venit")
    beside = lambda: b.id in app.state.nest.lookup("place.team", "hub:voievodate")  # noqa: E731
    fresh = app.state.nest.module_state["playhub-team"]["people"].changed
    assert not beside() and "Cine citește ce scrii" in words(b.get("/eu").text) and "de când deschizi panoul prima dată" in words(b.get("/eu").text)
    open_first(b), fresh()
    assert beside()
    b.post("/cont/logout")
    told(b, SILENT, after=65), fresh()
    assert held_by(b.db, b.id) and not beside()
    m = open_first(new(role="moderator"))
    me = session_rights(app, token_id(m.c.cookies["nest_session"]))
    assert barred(app.state.nest, b.db, me, b.id, "game:voievodate") == ""
    told(b, "keeper"), fresh()
    assert beside() and barred(app.state.nest, b.db, me, b.id, "game:voievodate")
    told(b, "none", after=31), fresh()  # nobody at the panel: asked within the half hour all the same
    assert not held_by(b.db, b.id) and not beside()


def test_a_proposal_moved_is_in_the_history_in_words(app, team, new):
    page = propose(new(), "O moară pe Prut", "vorbe")
    assert team["moderator"].post(page + "step", step="seen").status_code == 404 and team["editor"].post(page + "step", step="seen").status_code == 404
    assert team["game"].post(page + "step", step="seen").status_code == 303
    said = _deeds(team["game"], "?ce=propuneri")
    assert "a mutat o propunere : O moară pe Prut" in said and "Văzută" in said, said
    assert "O moară" in _deeds(team["owner"], "?unde=voievodate") and "O moară" not in _deeds(team["moderator"])
    board = words(team["game"].get(f"{PANEL}/propuneri").text)
    assert "/jocuri/playhub/propuneri/" not in team["game"].get(f"{PANEL}/propuneri").text
    assert "/jocuri/playhub/propuneri/" in team["owner"].get(f"{PANEL}/propuneri").text
    assert "Voievodate" in board and "Principate" not in board and "Principate" in words(team["owner"].get(f"{PANEL}/propuneri").text)


def test_one_whose_name_looks_like_another_is_not_called_by_mistake(app, owner, new):
    """Two such names can only be from before auth refused them."""
    b, other = new("Sorinel"), new("Altul")
    with b.db.session() as s, s.begin():
        s.execute(text("UPDATE auth_user SET name = 'Sórinel' WHERE id = :i"), {"i": other.id})
    page = owner.get(f"{PANEL}/echipa/numeste?nume=Sorinel").text
    assert "Mai este un nume care seamănă" in page and 'name="sure"' in page and 'name="sure"' not in owner.get(f"{PANEL}/echipa/numeste?nume={name_of(new())}").text
    r = owner.post(f"{PANEL}/echipa/numeste", nume="Sorinel")
    assert r.status_code == 400 and "Spune că te-ai uitat" in r.text
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Sorinel", sure="1").status_code == 303
    assert "member-icon" in owner.get(f"{PANEL}/echipa").text and "Ești chemat" in b.get("/eu").text and "Ești chemat" not in other.get("/eu").text


# --- the rights as they were drawn ------------------------------------------------------------------------


def test_the_table_says_what_was_approved_and_what_is_so(app, team):
    page = team["owner"].get(f"{PANEL}/drepturi").text
    rows = {words(re.search(r"(?s)<th scope=\"row\">(.*?)</th>", tr)[1]).strip(): [words(x).strip() for x in re.findall(r"(?s)<td[^>]*><span>(.*?)</span>", tr)]
            for tr in re.findall(r"(?s)<tr>(.*?)</tr>", page) if 'scope="row"' in tr}  # fmt: skip
    every, game = "peste tot", "la jocul lui"
    assert rows == {
        "Răspunde la raportări": [every, every, game, game, "nu"],
        "Ascunde mesaje": [every, every, game, game, "nu"],
        "Oprește din scris": [every, every, game, "cel mult 7 zile", "nu"],
        "Închide un cont PlayHub": ["da", "nu", "nu", "nu", "nu"],
        "Scrie noutăți și ghiduri": [every, every, game, "nu", game],
        "Pune sondaje": [every, every, game, "nu", game],
        "Face, schimbă și închide camere": [every, every, game, "nu", "nu"],
        "Fixează un rând sus, într-o cameră": [every, every, game, "nu", "nu"],
        "Stabilește și anulează întâlniri": [every, every, game, "nu", "nu"],
        "Propuneri: pasul următor": [every, every, game, "nu", "nu"],
        "Propuneri: documentele nepublicate": [every, every, game, "nu", "nu"],
        "Probleme: răspuns și pas": [every, every, game, "nu", "nu"],
        "Citește scrisorile din Scrie-ne": [every, every, game, "nu", "nu"],
        "Citește acolo și: Datele mele, Vreau să ajut": ["da", "nu", "nu", "nu", "nu"],
        "Mesaj privat raportat": ["da", "da", "nu", "nu", "nu"],
        "Alte mesaje private": ["nu"] * 5,
        "Dă unui membru alt semn": ["da", "da", "nu", "nu", "nu"],
        "Vede istoricul": ["tot", "tot, fără roluri", game, "ce a făcut el", "ce a făcut el"],
        "Dă și ia roluri": ["da", "nu", "nu", "nu", "nu"],
        "Schimbă setările": ["da", "nu", "nu", "nu", "nu"],
    }


def test_the_zones_are_the_same_for_both_modules():
    """The team's module and the site's each know a zone's scope (they cannot import one another)."""
    from paths import APPLICATION

    at = APPLICATION / "modules"
    both = [(at / "playhub-site/playhub_site/levels.py").read_text(encoding="utf-8"), (at / "playhub-team/playhub_team/roles.py").read_text(encoding="utf-8")]
    of = [re.search(r'(?m)^COMMON\b[^=]*= *"([^"]+)"', x)[1] for x in both]
    assert of == ["zone:common"] * 2


def test_every_word_of_the_team_is_in_romanian():
    """Each word in the templates and the code has its Romanian (locales/ro.json), by the module's name or for the whole site."""
    from paths import APPLICATION

    module = APPLICATION / "modules" / "playhub-team"
    have = json.loads((module / "locales" / "ro.json").read_text(encoding="utf-8"))
    have |= json.loads((APPLICATION / "modules/playhub-site/locales/ro.json").read_text(encoding="utf-8"))
    found = set()
    for p in [*module.glob("templates/*.html"), *module.glob("playhub_team/*.py")]:
        found |= {m.replace('\\"', '"') for m in re.findall(r'(?<!\w)(?:_|_words\(request\)|ngettext)\(\s*"((?:[^"\\]|\\.)*)"', p.read_text(encoding="utf-8"))}
    assert len(found) > 100
    assert not {w for w in found if w not in have and f"playhub-team::{w}" not in have}
    mine = re.findall(r'_\("((?:[^"\\]|\\.)*)"', (module / "templates/_mine.html").read_text(encoding="utf-8"))
    assert len(mine) > 5 and not {w for w in mine if w not in have}  # shown on the site's own page: looked up without the module's name
