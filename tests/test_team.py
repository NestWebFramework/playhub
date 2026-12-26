"""The team: calling somebody, taking up a role, the panel opened apart, each with their own part of it, what they decide and
what they may not, the history, leaving. Every road is tried, not only the pages' own buttons."""

import json
import re

import pytest
from conftest import PANEL_PASSWORD as SECRET
from conftest import Browser, make, problem, propose, seeded, topic_of
from nest_auth.permissions import held_by
from nest_chat import service as chat
from sqlalchemy import text
from test_site import words

BUSY = {"NEST_PLAYHUB__FORUM__POSTS_PER_MINUTE": "99", "NEST_PLAYHUB__CHAT__PER_MINUTE": "99", "NEST_PLAYHUB__AUTH__ADDRESS_ATTEMPTS": "500",
        "NEST_PLAYHUB__VOUCH__NEW_ACCOUNTS_PER_DAY": "500"}  # fmt: skip
PANEL, WAY = "/admin/playhub-team", "/cont/panel"
NAMES = {"keeper": "Vlaicu", "game": "Neagoe", "common": "Dochia", "moderator": "Stoica", "editor": "Ilinca"}
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPRSTUVXY0123456789"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("team"), **BUSY))


@pytest.fixture(scope="module")
def owner(app):
    return Browser(app).team(name="Paznicul")


@pytest.fixture
def new(app):
    """A new member, each of another name."""
    count = app.state.__dict__.setdefault("members", iter(LETTERS))

    def one(name=None):
        letter = next(count)
        b = Browser(app).player(letter, name or f"Omul {ord(letter)}")
        b.id, b.letter = b.me(), letter
        return b

    return one


def call(owner, b, role, *where):
    r = owner.post(f"{PANEL}/echipa/numeste", nume=name_of(b), role=role, where=list(where))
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
def helper(owner, new):
    def one(role, *where, name=None):
        b = new(name)
        call(owner, b, role, *where)
        assert accept(b).headers["location"].startswith(WAY)
        return open_first(b)

    return one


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
    assert b.post(line(number, b), do="report", why=reason).status_code == 200


def by_menu(b, do, number, hours="24", why="x"):
    return b.post(line(number, b), do=do, hours=hours, why=why)


def judge(b, kind, number, **said):
    return b.post(f"{PANEL}/sesizari/{kind}/{number}", **said)


def seen(b):
    """The reports in one's list."""
    r = b.c.get(f"{PANEL}/", headers={"accept": "text/html"})
    return set(re.findall(r"/sesizari/(\w+/\d+)", r.text)) if r.status_code == 200 else r.status_code


# --- calling, taking up, leaving --------------------------------------------------------------------


def test_one_is_called_by_their_exact_name_and_takes_up_the_role_once(app, owner, new):
    b, other = new("Măriuca"), new("Toader")
    for near in ("Măriuc", "Mariuca", "%", "Omul"):
        page = words(owner.get(f"{PANEL}/echipa/numeste?nume={near}").text)
        assert "Nu e niciun membru cu acest nume" in page and "Toader" not in page
    page = words(owner.get(f"{PANEL}/echipa/numeste?nume=măriuca").text)  # large and small letters alike
    assert "Pe PlayHub de azi" in page and "Joacă" not in page  # what they do not show, the owner is not told either
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Măriuca", role="moderator").status_code == 400  # no place
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Măriuca", role="ingrijitor-joc", where="comun").status_code == 400
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Măriuca", role="admin", where="comun").status_code == 400
    call(owner, b, "moderator", "voievodate")
    assert "Ești chemat în echipă" in b.get("/eu").text and "Ești chemat în echipă" in b.get("/forum/notices").text
    assert "Ești chemat" not in other.get("/eu").text
    other.get("/eu/chemare", 404)
    assert Browser(app).get("/eu/chemare", 303)
    page = b.get("/eu/chemare").text
    assert "Moderator, Voievodate" in words(page) and "Ascunzi mesaje" in page and "Nu dai roluri" in page
    number = re.search(r'name="number" value="(\d+)"', page)[1]
    assert other.post("/eu/chemare", number=number, answer="yes").headers["location"] == "/eu"  # another's: nothing
    assert held_by(b.db, other.id) == set() == held_by(b.db, b.id)
    r = b.post("/eu/chemare", number=number, answer="yes")
    assert r.headers["location"].startswith(WAY) and held_by(b.db, b.id) == {("moderator", "game:voievodate")}
    b.post("/eu/chemare", number=number, answer="yes")  # used
    b.get("/eu/chemare", 404)


def test_an_invitation_is_refused_withdrawn_replaced_or_too_old(app, owner, new):
    b = new()
    call(owner, b, "redactor", "comun")
    assert accept(b, "no").status_code == 303 and held_by(b.db, b.id) == set()
    call(owner, b, "redactor", "comun")
    old = re.search(r'name="number" value="(\d+)"', b.get("/eu/chemare").text)[1]
    call(owner, b, "moderator", "comun")  # in its place
    b.post("/eu/chemare", number=old, answer="yes")
    assert held_by(b.db, b.id) == set()
    assert owner.post(f"{PANEL}/echipa/{b.id}/retrage").status_code == 303
    b.get("/eu/chemare", 404)
    call(owner, b, "moderator", "comun")
    page = b.get("/eu/chemare").text
    with b.db.session() as s, s.begin():
        s.execute(text("UPDATE playhub_team_invite SET expires_at = '2026-01-01 00:00:00.000000' WHERE user_id = :i"), {"i": b.id})
    b.post("/eu/chemare", number=re.search(r'name="number" value="(\d+)"', page)[1], answer="yes")
    assert held_by(b.db, b.id) == set()


def test_a_games_account_alone_opens_nothing_on_any_road(app, owner, new, helper):
    b, writer = new(), new()
    call(owner, b, "moderator", "voievodate")
    accept(b)
    bad = say(writer, "voievodate", "o vorba")
    report(new(), bad)
    # in the team, the panel not open: led to its step, and no right on any road
    assert b.get("/admin/", 303).headers["location"].startswith(WAY)
    assert b.c.get(f"{PANEL}/", headers={"accept": "application/json"}).status_code in (303, 401)
    assert judge(b, "room", bad, what="hide", why="x").status_code == 401
    assert 'value="hide"' not in b.get(line(bad, b)).text
    assert by_menu(b, "hide", bad).status_code in (403, 404)
    assert by_menu(b, "mute", bad).status_code in (403, 404)
    b.get("/discutii/cancelaria-voievodate", 404)
    assert not hidden(b, bad)
    open_first(b)
    assert seen(b) == {f"room/{bad}"} and b.get("/discutii/cancelaria-voievodate")
    # the same account from another device: its game's sign-in is not enough, nor may it set a way of its own
    again = Browser(app)
    again.player(b.letter, "x")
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


def test_taken_away_at_once_changed_and_left(app, owner, new, helper):
    b = helper("moderator", "voievodate")
    assert seen(b) is not None and b.get("/admin/")
    assert owner.post(f"{PANEL}/echipa/{b.id}", redactor="principate", moderator="voievodate").status_code == 303
    assert held_by(b.db, b.id) == {("moderator", "game:voievodate"), ("editor", "game:principate")}
    b.get(f"{PANEL}/", 303)  # opened anew after a change
    assert b.post(WAY, password=SECRET).status_code == 303
    b.get(f"{PANEL}/")
    assert owner.post(f"{PANEL}/echipa/{b.id}/scoate").status_code == 303
    b.get("/admin/", 404)
    b.get(WAY, 404)
    assert held_by(b.db, b.id) == set() and "Omul" in b.get("/eu").text  # still signed in, as a member
    c = helper("redactor", "comun")
    assert "Ești în echipă" in c.get("/eu").text
    assert c.post("/eu/cont", sure="da").status_code == 409  # the team is left first
    assert c.post("/eu/echipa/iesire").headers["location"] == "/eu#echipa" and held_by(c.db, c.id)
    c.post("/eu/echipa/iesire", sure="da")
    assert held_by(c.db, c.id) == set()
    c.get("/admin/", 404)
    assert c.post("/eu/cont", sure="da").status_code == 303


def test_a_lost_device_the_way_in_is_set_again(app, owner, helper):
    b = helper("moderator", "comun")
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
    assert "@zone:common" not in log and "→" not in re.search(r'(?s)<ol class="log">.*?</li>', log)[0]  # the role in words, once
    accept(b)
    open_first(b).get(f"{PANEL}/")
    assert held_by(b.db, b.id) == {("moderator", "zone:common")}


# --- each with their own part ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def team(app, owner):
    """One of each kind, their panel open."""
    out = {"owner": owner}
    for letter, (key, role, *where) in {
        "_": ("keeper", "ingrijitor"), "-": ("game", "ingrijitor-joc", "voievodate"), "W": ("moderator", "moderator", "voievodate"),
        "Q": ("common", "moderator", "comun"), "Z": ("editor", "redactor", "voievodate"),
    }.items():  # fmt: skip
        b = Browser(app).player(letter, NAMES[key])
        b.id = b.me()
        call(owner, b, role, *where)
        accept(b)
        out[key] = open_first(b)
    return out


PAGES = {
    "": {"owner", "keeper", "game", "moderator", "common"},
    "opriti": {"owner", "keeper", "game", "moderator", "common"},
    "istoric": {"owner", "keeper", "game", "moderator", "common", "editor"},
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
        for path in (f"echipa/{b.id}", f"echipa/{b.id}/scoate", f"echipa/{b.id}/din-nou", f"echipa/{b.id}/retrage", "echipa/numeste"):
            assert b.post(f"{PANEL}/{path}", nume=name_of(b), role="ingrijitor", ingrijitor="peste-tot").status_code == 404, (key, path)
        menu = words(re.search(r'(?s)<nav class="admin-nav".*?</nav>', b.get("/admin/").text)[0])
        assert "Numai tu" not in menu and "Setări" not in menu and "Echipa" not in menu, (key, menu)
        assert ("Mesaje private" in menu) is ("Semne" in menu) is (key == "keeper") and ("Propuneri" in menu) is (key in PAGES["propuneri"]), (key, menu)
        assert ("Sesizări" in menu) is (key != "editor") and ("Noutăți" in menu) is (key in PAGES["noutati"]), (key, menu)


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
    for key, wanted in {"owner": {here, common}, "keeper": {here, common}, "game": {here}, "moderator": {here}, "common": {common}}.items():
        assert seen(team[key]) & {here, common} == wanted, key
    page = team["moderator"].get(f"{PANEL}/sesizari/{here}").text
    said = words(page)
    assert said.index("podul trebuia") < said.index("sa taci") < said.index("sa vorbim frumos") and "<b>tu</b>" not in page
    assert "Nu e prima oara" in said and name_of(watcher) not in said  # who reported is not told
    assert "O săptămână" in said and "O lună" not in said and "Numai la Voievodate" in said
    assert "O lună" in words(team["game"].get(f"{PANEL}/sesizari/{here}").text)
    team["moderator"].get(f"{PANEL}/sesizari/{common}", 404)
    assert judge(team["moderator"], *common.split("/"), what="hide", why="x").status_code == 404  # not theirs: nothing done
    assert not hidden(dan, bad) and seen(team["common"]) >= {common}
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
    assert judge(team["common"], "forum", post, what="nothing").status_code == 303 and common not in seen(team["owner"])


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
    assert name_of(dan) not in words(team["common"].get(f"{PANEL}/opriti").text)
    assert team["common"].post(f"{PANEL}/opriti/{dan.id}", scope="game:voievodate").status_code == 404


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
    judge(team["common"], "room", common, up="1")
    assert f"room/{common}" not in seen(team["common"]) and f"room/{common}" in seen(team["keeper"])
    judge(team["owner"], "room", here, what="nothing")
    assert f"room/{here}" not in seen(team["owner"])


def test_an_idea_somebody_reported_is_judged_with_the_others(app, team, new):
    """In the game's zone; hidden, the whole idea goes, and comes back from its own page. Nobody goes around one passed up."""
    dan, watcher = new(), new()
    page, other = propose(dan, "Un pod la Orhei", "vorbe rele"), propose(dan, "Alt pod", "alte vorbe")
    first, second = (_first_post(dan, f"/t/{topic_of(dan, x)}") for x in (page, other))
    for number in (first, second):
        assert watcher.post(f"/forum/p/{number}/report", reason="urât").status_code == 303
    for key, wanted in {"owner": True, "keeper": True, "game": True, "moderator": True, "common": False}.items():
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
    for key in ("game", "moderator", "common", "editor"):
        assert "Mesaj privat" not in words(team[key].get("/admin/").text) and "privat semnalat" not in words(team[key].c.get(f"{PANEL}/").text)
        for r in (team[key].c.get("/admin/messages/"), team[key].post("/admin/messages/1", do="hide")):
            assert r.status_code in (403, 404)
    assert "Un mesaj privat semnalat" in words(team["keeper"].get(f"{PANEL}/").text)
    assert "2 mesaje private semnalate" in words(team["owner"].get(f"{PANEL}/").text)
    page = team["keeper"].get("/admin/messages/").text
    assert "vorba din privat" in page and "vorba ingrijitorului" not in page and "O lună" not in page and "30 de zile" in words(page)
    numbers = [int(n) for n in re.findall(r'action="/admin/messages/(\d+)"', team["owner"].get("/admin/messages/").text)]
    hers = next(int(n) for n in re.findall(r'action="/admin/messages/(\d+)"', page))
    assert len(numbers) == 2 and team["keeper"].post(f"/admin/messages/{next(n for n in numbers if n != hers)}", do="keep").status_code == 404
    assert team["keeper"].post(f"/admin/messages/{hers}", do="hide", why="regula 1").status_code == 303
    assert "Un mesaj privat al tău a fost ascuns" in words(dan.get("/eu").text)
    said = _deeds(team["owner"], "?ce=ascunse")
    assert "a ascuns un mesaj privat semnalat" in said and "din privat" not in said
    assert "mesaj privat" not in _deeds(team["game"])


# --- the history, the news, the mark ---------------------------------------------------------------------


def _deeds(b, query=""):
    return words(re.search(r'(?s)<ol class="log">.*?</ol>', b.get(f"{PANEL}/istoric{query}").text)[0])


def test_the_history_as_far_as_each_may_read_it(app, team, new):
    here, common = say(new(), "voievodate", "text ascuns unu"), say(new(), "taverna", "text ascuns doi")
    report(new(), here), report(new(), common)
    judge(team["moderator"], "room", here, what="hide", why="motivul unu")
    judge(team["common"], "room", common, what="hide", why="motivul doi")
    for key, wanted in {"owner": (1, 1, 1), "keeper": (1, 1, 0), "game": (1, 0, 0), "moderator": (1, 0, 0), "common": (0, 1, 0), "editor": (0, 0, 0)}.items():
        said = _deeds(team[key])
        got = tuple(int(x in said) for x in ("motivul unu", "motivul doi", "a chemat în echipă"))
        assert got == wanted, (key, got)
        assert "text ascuns" not in said
    owner = team["owner"]
    assert "motivul doi" not in _deeds(owner, "?unde=voievodate") and "motivul doi" in _deeds(owner, "?unde=comun")
    assert "a chemat" not in _deeds(owner, "?ce=ascunse") and "motivul" not in _deeds(owner, "?ce=roluri")
    assert "motivul unu" not in _deeds(owner, f"?cine={team['common'].id}")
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
    # word in Anunțuri: the common zone's editors, not a game's, nor a moderator
    assert editor.post("/discutii/anunturi", body="vești").status_code in (400, 403, 404)
    assert team["common"].post("/discutii/anunturi", body="vești").status_code in (400, 403, 404)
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
    r = owner.post(f"{PANEL}/echipa/numeste", nume="Sorinel", role="moderator", where="comun")
    assert r.status_code == 400 and "Spune că te-ai uitat" in r.text
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Sorinel", role="moderator", where="comun", sure="1").status_code == 303
    assert "member-icon" in owner.get(f"{PANEL}/echipa").text and "Ești chemat" in b.get("/eu").text and "Ești chemat" not in other.get("/eu").text


# --- the rights as they were drawn ------------------------------------------------------------------------


def test_the_table_says_what_was_approved_and_what_is_so(app, team):
    page = team["owner"].get(f"{PANEL}/drepturi").text
    rows = {words(re.search(r"(?s)<th scope=\"row\">(.*?)</th>", tr)[1]).strip(): [words(x).strip() for x in re.findall(r"(?s)<td[^>]*><span>(.*?)</span>", tr)]
            for tr in re.findall(r"(?s)<tr>(.*?)</tr>", page) if 'scope="row"' in tr}  # fmt: skip
    every, game, where = "peste tot", "la jocul lui", "unde a primit"
    assert rows == {
        "Răspunde la sesizări": [every, every, game, where, "nu"],
        "Ascunde mesaje": [every, every, game, where, "nu"],
        "Oprește din scris": [every, every, game, "cel mult 7 zile", "nu"],
        "Închide un cont PlayHub": ["da", "nu", "nu", "nu", "nu"],
        "Scrie noutăți și ghiduri": [every, every, game, "nu", where],
        "Pune sondaje": [every, every, game, "nu", where],
        "Propuneri: pasul următor": [every, every, game, "nu", "nu"],
        "Propuneri: documentele nepublicate": [every, every, game, "nu", "nu"],
        "Probleme: răspuns și pas": [every, every, game, "nu", "nu"],
        "Citește scrisorile din Scrie-ne": [every, every, game, "nu", "nu"],
        "Citește acolo și: Datele mele, Vreau să ajut": ["da", "nu", "nu", "nu", "nu"],
        "Mesaj privat semnalat": ["da", "da", "nu", "nu", "nu"],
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
