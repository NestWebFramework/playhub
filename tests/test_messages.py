"""The private messages: who may write to whom, one block for the rooms and for them, what the team sees, what goes with
an account. How the conversations themselves work is Nest's to test (test_messages_pairs)."""

import re

import pytest
from conftest import PASSWORD, Browser, make, seeded
from nest_auth.permissions import grant
from nest_auth.sessions import create_user
from nest_chat import service as chat

SECRET = "Taina dintre noi 7391"
KEYS = {"NEST_PLAYHUB__VOUCH__VOUCH_FROM": "\n".join(
    f"{w} | {t} | https://{w}.ro/playhub/ask | on | x" for w, t in (("voievodate-alfa", "Voievodate"), ("principate", "Principate"))),
    "NEST_PLAYHUB__VOUCH__KEYS": f"voievodate-alfa={'k' * 40}, principate={'k' * 40}"}  # fmt: skip


@pytest.fixture
def app(tmp_path):  # one for each test: only so many accounts are made in an hour
    return seeded(make(tmp_path, **KEYS))


made = iter(range(10, 100))  # each player's number in their game (two digits)


def player(app, name, world="voievodate-alfa"):
    n = next(made)
    one = Browser(app).player(n, f"{name} {n}", world=world)
    one.uid, one.name = one.me(), f"{name} {n}"
    return one


@pytest.fixture
def people(app):
    """Two who play Voievodate and one who plays Principate."""
    return player(app, "Ana"), player(app, "Ion"), player(app, "Eva", "principate")


def helper(app, email, scope=None, role="moderator"):
    """One of a team, signed in: PlayHub's, or a game's alone (``scope``)."""
    b = Browser(app)
    b.uid = create_user(b.db, email, PASSWORD, name=email.partition("@")[0], roles=() if scope else (role,)).id
    if scope:
        grant(b.db, b.uid, role, scope)
        app.state.nest.module_state["auth"]["matrix"].forget(b.uid)
    assert b.post("/cont/login", email=email, password=PASSWORD).status_code == 303
    return b


def write(one, other, body=SECRET, status=303):
    r = one.post(f"/mesaje/with/{other.uid}", body=body)
    assert r.status_code == status, r.text[-500:]
    return r


def test_a_conversation_from_a_name_in_the_rooms_and_in_the_forum(people):
    ana, ion, eva = people
    ana.post("/discutii/taverna", body="Bună seara")
    line = re.search(r'<a class="hub-name"[^>]* href="([^"]+)"[^>]*>Ana \d+</a>', ion.get("/discutii/taverna").text)[1]
    assert f'href="/mesaje/with/{ana.uid}"' in ion.get(line).text and f'href="/mesaje/with/{ana.uid}"' in ion.get(f"/membri/{ana.uid}/").text
    write(ion, ana)
    page = ana.get("/").text
    assert re.search(r'<a href="/mesaje/">Mesaje<span class="badge new" data-unread><b>1</b>', page)
    assert re.search(r'href="/mesaje/">Mesajele tale <span class="badge new">1', ana.get("/eu").text) and 'href="/mesaje/settings"' in ana.get("/eu").text
    talk = ana.get(f"/mesaje/with/{ion.uid}")
    assert SECRET in talk.text and "Doar voi doi" in talk.text and talk.headers["cache-control"] == "private, no-store"
    assert "data-unread hidden" in ana.get("/").text
    # a visitor has no such thing in the menu, and is led in
    guest = Browser(ana.app)
    assert "/mesaje/" not in guest.get("/").text and guest.get("/mesaje/", 303).headers["location"].startswith("/intra/")
    assert ">Messages<" in ana.get("/en/mesaje/").text


def test_at_first_only_those_of_ones_games_begin(app, people):
    ana, ion, eva = people
    said = "nu primește acum mesaje de la tine"
    page = ana.get("/mesaje/settings").text
    assert re.search(r'value="circle" checked> Cei care joacă jocurile mele', page)
    assert said in write(eva, ana, status=400).text and said in write(ana, eva, status=400).text
    assert said in eva.post("/mesaje/new", to=ana.name, body="x").text
    write(ana, ion)
    ana.post("/mesaje/settings", who="anyone")
    write(eva, ana)
    write(ana, eva, "răspuns")  # though Eva takes only her games' players
    ion.post("/mesaje/settings", who="nobody")
    # refused the same way: nobody, and blocked
    new = player(app, "Nou")
    nobody = re.search(r'talk-refused">([^<]*)', new.get(f"/mesaje/with/{ion.uid}").text)[1]
    ion.post("/mesaje/settings", who="anyone")
    ion.post("/mesaje/block", user=new.uid)
    assert re.search(r'talk-refused">([^<]*)', new.get(f"/mesaje/with/{ion.uid}").text)[1] == nobody and said in nobody
    # PlayHub's team is of every game, a game's keeper of theirs
    team, keeper = helper(app, f"t{ana.uid}@example.ro"), helper(app, f"k{ana.uid}@example.ro", "game:principate")
    write(team, ion)
    write(keeper, ion)  # (he takes anyone's)
    ion.post("/mesaje/settings", who="circle")
    other = helper(app, f"o{ana.uid}@example.ro", "game:principate")
    write(other, ion, status=400)
    write(other, eva)


def test_one_block_for_the_rooms_and_the_messages(people):
    ana, ion, _ = people
    write(ana, ion)
    ion.post("/mesaje/block", user=ana.uid)
    assert chat.blocked(ion.db, ion.uid) == {f"u{ana.uid}"} and "Ana" in ion.get("/discutii/blocked").text
    write(ana, ion, status=400)
    ion.post("/discutii/blocked", who=ana.uid)  # taken back from the rooms' page
    write(ana, ion)
    ana.post("/discutii/taverna", body="Un rând")
    message = max(re.findall(r'href="(/discutii/taverna/m/\d+)', ion.get("/discutii/taverna").text), key=lambda u: int(u.rpartition("/")[2]))
    menu = ion.get(message).text
    assert "nu îți mai poate scrie în privat" in menu
    ion.post(message, do="block")
    write(ana, ion, status=400)
    assert "Ana" in ion.get("/mesaje/settings").text


def test_one_kept_from_writing_everywhere_begins_no_conversation(app, people):
    ana, ion, _ = people
    other = player(app, "Mihai")
    write(ion, ana)
    chat.mute(ana.db, ana.uid, 24, scope="game:voievodate")  # in a game's places: its own matter
    write(ana, other)
    write(other, ana)
    third = player(app, "Radu")
    chat.mute(ana.db, ana.uid, 24)
    assert "Un moderator te-a oprit din scris până la" in write(ana, third, status=400).text
    assert "A moderator has kept you from writing until" in ana.get(f"/en/mesaje/with/{third.uid}").text
    write(ana, ion, "răspuns")


def test_a_report_is_for_playhubs_team_alone(app, people):
    ana, ion, eva = people
    write(ana, ion, "ceva dinainte")
    write(ana, ion, "vorbă urâtă")
    write(ion, ana, "de ce?")
    page = ion.get(f"/mesaje/with/{ana.uid}").text
    first, bad = [int(x) for x in re.findall(r'data-id="(\d+)"', page)][:2]
    asked = ion.get(f"/mesaje/with/{ana.uid}/report/{bad}").text
    assert "Numai echipa PlayHub va vedea" in asked and "ceva dinainte" in asked
    assert ion.post(f"/mesaje/with/{ana.uid}/report/{bad}", reason="jignire").status_code == 200
    keeper = helper(app, f"kk{ana.uid}@example.ro", "game:voievodate")
    chief = helper(app, f"kc{ana.uid}@example.ro", "game:voievodate", "admin")
    for who in (keeper, chief, eva):
        r = who.c.get("/admin/messages/", headers={"accept": "text/html"})
        assert r.status_code != 200 and "urâtă" not in r.text
    judge = helper(app, f"mm{ana.uid}@example.ro")  # a moderator, of every place at that: not these
    assert judge.c.get("/admin/messages/", headers={"accept": "text/html"}).status_code == 404
    team = helper(app, f"tt{ana.uid}@example.ro", role="keeper")
    seen = team.get("/admin/messages/").text
    assert "vorbă urâtă" in seen and "jignire" in seen and "ceva dinainte" not in seen and "de ce?" not in seen
    assert f'action="/forum/u/{ana.uid}/mute"' in seen and re.search(r'<option value="24">24 de ore', seen)
    # nowhere else, not even for the first of the team
    boss = helper(app, f"b{ana.uid}@example.ro", role="admin")
    for url in ("/admin/", "/admin/auth/audit", "/admin/chat/", f"/membri/{ana.uid}/", "/clopotel/", f"/mesaje/with/{ana.uid}", "/forum/search?q=vorbă", "/discutii/"):
        assert "urâtă" not in boss.c.get(url, headers={"accept": "text/html"}, follow_redirects=True).text, url
    assert boss.post(f"/forum/u/{ana.uid}/mute", hours=24, why="jignire").status_code == 303
    third = player(app, "Dan")
    write(ana, third, status=400)


def test_an_account_deleted_leaves_the_others_copy(people):
    ana, ion, _ = people
    write(ana, ion, "de la Ana")
    write(ion, ana, "de la Ion")
    ana.post("/eu/scrise", sure="da")  # what was written in public: the conversations stay
    assert "de la Ana" in ion.get(f"/mesaje/with/{ana.uid}").text and "din pagina ei" in ana.get("/eu").text
    assert ana.post("/eu/cont", sure="da").status_code == 303
    listed = ion.get("/mesaje/").text
    assert "cont șters" in listed
    page = ion.get(re.search(r'talk-row[^"]*" href="([^"#]+)', listed)[1]).text
    assert "de la Ana" in page and "Ana " not in re.sub(r"<[^>]+>", " ", page).replace("de la Ana", "")
    ion.get(f"/mesaje/with/{ana.uid}", 404)


def test_the_privacy_page_says_it_as_it_is(site):
    ro, en = (site.get(u).text for u in ("/confidentialitate/", "/en/confidentialitate/"))
    assert "nu sunt criptate de la un capăt la altul" in ro and "copia celuilalt rămâne la el" in ro
    assert "not encrypted end to end" in en and "the other person's copy" in en
    assert "Disallow: /mesaje" in site.get("/robots.txt").text


@pytest.fixture
def site(app):
    return Browser(app)
