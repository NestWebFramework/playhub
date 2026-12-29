"""The owner's own account, made on the server (`nest-site account`): it takes part as every member does, in every game's
part of the site, though it has no account of a game behind it. The name it has is nobody else's, its owner's own
character in a game too: a name is one account's."""

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import KEY, PASSWORD, Browser, problem
from nest_auth.permissions import held_by
from nest_vouch import notes
from test_access import World


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    return World(tmp_path_factory.mktemp("owner"))


def test_the_owner_writes_wherever_a_member_does(world):
    o = world.owner
    for room in ("taverna", "voievodate", "principate", "republici", "cancelaria", "cancelaria-voievodate"):
        assert "<textarea" in o.get(f"/discutii/{room}").text, room
        said = o.post(f"/discutii/{room}", body=f"Bun venit în {room}")
        assert said.status_code in (200, 303), (room, said.status_code)
        assert f"Bun venit în {room}" in o.get(f"/discutii/{room}").text
    for board in ("firul-povestii", "voievodate-ghiduri"):
        r = o.post(f"/forum/{board}/new", title=f"Un fir în {board}", body="vorbe")
        assert r.status_code == 303, board
    for shelf in ("voievodate", "principate", "republici", "playhub"):
        assert "<textarea" in o.get(f"/jocuri/{shelf}/propuneri/new").text, shelf
        idea, _topic = world.idea("comun" if shelf == "playhub" else shelf)
        assert o.post(f"/jocuri/{shelf}/propuneri/{idea.id}/support", on="1").status_code in (200, 303), shelf


def test_the_owner_has_the_same_problem_too(world):
    problem(world.app, (71, "Poarta nu se deschide", "Stă închisă ziua."))
    page = world.owner.get("/jocuri/voievodate/probleme/").text
    at = re.search(r'href="(/jocuri/voievodate/probleme/\d+/)', page)[1]
    assert "Poarta nu se deschide" in world.owner.get(at).text
    assert world.owner.post(at + "si-eu", on="1").status_code == 303


def test_the_owner_and_a_player_of_any_game_write_to_each_other(world):
    o, ana = world.owner, world.reader
    assert o.post(f"/mesaje/with/{ana.me()}", body="Bună ziua").status_code == 303
    assert ana.post(f"/mesaje/with/{o.me()}", body="Bună să fie").status_code == 303
    assert "Bună să fie" in o.get(f"/mesaje/with/{ana.me()}").text


def test_the_owners_name_is_nobody_elses(world):
    o = world.owner
    assert o.post("/cont/account/name", name="Scriitorul").status_code == 400  # a player's already
    assert o.post("/cont/account/name", name="Voievodul").status_code == 303
    b = Browser(world.app)
    state = parse_qs(urlsplit(b.get("/intra/start/voievodate-alfa", 303).headers["location"]).query)["state"][0]
    assert b.get(f"/intra/back?t={notes.make(KEY, iss='voievodate-alfa', aud='playhub', sub='Z' * 43, state=state)}", 303)
    for name in ("Voievodul", "voievodul"):
        assert b.post("/intra/name", name=name).status_code == 400
    assert b.post("/intra/name", name="Vodă").status_code == 303


def test_the_owner_comes_in_from_a_game_with_the_same_account(world):
    """Linked once, with the panel open: from then on the game leads into this account, its rights asleep until the panel's step."""
    o = Browser(world.app).team(email="una@example.ro", name="Ștefana")
    page = o.get("/eu").text
    assert 'href="/cont/panel"' in page and 'href="/cont/account"' in page  # the panel's own step is found from here
    assert "/intra/linked" in page and "Leagă-ți contul dintr-un joc" in page and "Șterge contul meu" not in page
    state = parse_qs(urlsplit(o.get("/intra/start/voievodate-alfa", 303).headers["location"]).query)["state"][0]
    note = notes.make(KEY, iss="voievodate-alfa", aud="playhub", sub="M" * 43, state=state)
    assert o.get(f"/intra/back?t={note}", 303).headers["location"] == "/intra/link"
    assert o.post("/intra/link", answer="yes").status_code == 303
    assert "Leagă-ți contul dintr-un joc" not in o.get("/eu").text
    there = Browser(world.app).player("M", "alt nume", role="keeper")  # (it has its name: none is asked)
    assert there.me() == o.me() and "Ștefana" in there.get("/").text
    assert held_by(o.db, o.me()) == {("admin", "")}  # what the game says of its owner makes them nothing else here
    assert there.get("/admin/", 303).headers["location"].startswith("/cont/panel?")
    assert there.post("/cont/panel/password", new="alta parola lunga", again="alta parola lunga").status_code in (303, 403, 404)
    there.get("/admin/", 303)
    assert there.post("/discutii/taverna", body="Din joc").status_code in (200, 303)
    assert there.post("/cont/panel", password=PASSWORD).status_code == 303 and there.get("/admin/")


def test_the_forum_has_a_line_of_its_own_in_the_panels_menu(app):
    """Its sections were behind "Camere și forum", where nobody looked for them."""
    owner = Browser(app).team("alta@example.ro", "Paznica")
    owner.post("/cont/panel", password=PASSWORD)
    page = owner.get("/admin/").text
    lines = [re.sub(r"<[^>]+>|\s+", " ", x).strip() for x in re.findall(r'<a [^>]*href="/admin/playhub-team/forum"[^>]*>(.*?)</a>', page, re.S)]
    assert lines and all(x == "Forum" for x in lines)
    assert owner.get("/admin/forum/", 303).headers["location"] == "/admin/playhub-team/forum"  # the forum's own list, by the one by game
    assert 'href="/admin/playhub-team/forum/istoria-noastra"' in owner.get("/admin/playhub-team/forum").text
    assert 'href="/admin/forum/boards/istoria-noastra"' in owner.get("/admin/playhub-team/forum/istoria-noastra").text
