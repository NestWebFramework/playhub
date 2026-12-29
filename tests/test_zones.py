"""The games' zones: who reads each place, by every road to it; a game's own menu; the news by themselves; the marks; the
polls; and a workspace of before the zones."""

import json
import re

import pytest
from conftest import KEY, Browser, make, problem, propose, seeded, topic_of
from nest_chat import service as chat
from nest_forum import service as forum
from nest_vouch import service as vouch
from sqlalchemy import text
from test_site import words

BOTH = {"NEST_PLAYHUB__FORUM__POSTS_PER_MINUTE": "99", "NEST_PLAYHUB__CHAT__PER_MINUTE": "99",
        "NEST_PLAYHUB__VOUCH__KEYS": f"voievodate-alfa={KEY}, principate={KEY}", "NEST_PLAYHUB__VOUCH__VOUCH_FROM": (
    "voievodate-alfa | Voievodate | https://unu.example/playhub/ask | on; principate | Principate | https://doi.example/playhub/ask | on"),
        "NEST_PLAYHUB__VOUCH__ROLES_FROM": "voievodate-alfa | game:voievodate | keeper, moderator; principate | game:principate | keeper, moderator"}  # fmt: skip
SITES = "https://voievodate.example | Voievodate; https://principate.example | Principate"
ROOMS = {
    "anunturi": "public",
    "taverna": "members",
    "voievodate": "voievodate",
    "voievodate-ajutor": "voievodate",
    "voievodate-tara": "voievodate",
    "principate": "members",
    "principate-in-lucru": "members",
    "republici": "members",
    "cancelaria": "team",
    "cancelaria-voievodate": "team:voievodate",
    "cancelaria-principate": "team:principate",
}
BOARDS = {
    "istoria-noastra": "public",
    "voievodate-intrebari": "members",
    "voievodate-ghiduri": "public",
    "firul-povestii": "members",
    "despre-playhub": "members",
    "voievodate-caut-jucatori": "voievodate",
}
SEES = {
    "visitor": {"public"},
    "principate": {"public", "members"},
    "voievodate": {"public", "members", "voievodate"},
    "keeper": {"public", "members", "voievodate", "team:voievodate"},
    "team": {"public", "members", "voievodate", "team", "team:voievodate", "team:principate"},
}
ROOM = re.compile(r"/discutii/([a-z][a-z-]*)")
BOARD = re.compile(r"/forum/([a-z][a-z-]*)/")


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    """The site with two games to come in from, and somebody of each kind."""
    app = seeded(make(tmp_path_factory.mktemp("zones"), **BOTH))
    who = {
        "visitor": Browser(app),
        "voievodate": Browser(app).player("a", "Vulturul"),
        "principate": Browser(app).player("b", "Barza", world="principate"),
        "keeper": Browser(app).player("c", "Pârcălabul", world="principate"),
        "team": Browser(app).team(),
    }
    raise_up(who["keeper"], "voievodate")
    for slug in ROOMS:
        assert who["team"].post(f"/discutii/{slug}", body=f"rostit in {slug}.").status_code in (200, 303)
    who["topics"] = {}
    for slug in BOARDS:
        r = who["team"].post(f"/forum/{slug}/new", title=f"Titlu {slug}", body=f"cuvinte in {slug}")
        assert r.status_code == 303, (slug, r.status_code)
        who["topics"][slug] = r.headers["location"]
    who["ideas"] = {g: propose(who["team"], f"Titlu {g}-propuneri", "cuvinte propuse", g) for g in ("voievodate", "principate", "republici")}
    (who["problem"],) = problem(app, (1, "Titlu problema", "cuvinte in problema"))
    return who


def raise_up(b, game, role="moderator"):
    b.helps(role, f"game:{game}")


@pytest.mark.parametrize("who", SEES)
def test_a_room_is_there_only_for_those_who_read_it(two, who):
    b, sees = two[who], SEES[who]
    listed, home = b.get("/discutii/").text, b.get("/").text
    for slug, level in ROOMS.items():
        may = level in sees
        b.get(f"/discutii/{slug}", 200 if may else 404)
        assert b.c.get(f"/discutii/{slug}", headers={"accept": "application/json"}).status_code == (200 if may else 404), slug
        assert (slug in ROOM.findall(listed)) is may, (slug, who)
        assert (f"rostit in {slug}." in words(listed)) is may, (slug, who)
        assert may or f"rostit in {slug}." not in home
        said = b.post(f"/discutii/{slug}", body=f"rostit in {slug}.").status_code
        assert (said in (200, 303)) is (may and who != "visitor" and (slug != "anunturi" or who == "team")), (slug, said)


@pytest.mark.parametrize("who", SEES)
def test_a_board_is_there_only_for_those_who_read_it(two, who):
    b, sees = two[who], SEES[who]
    roads = {p: b.get(p).text for p in ("/forum/", "/jocuri/voievodate/forum/", "/forum/recent", "/forum/search?q=cuvinte", "/", "/sitemap.xml")}
    for slug, level in BOARDS.items():
        may, topic = level in sees, two["topics"][slug]
        b.get(f"/forum/{slug}/", 200 if may else 404)
        assert b.c.get(topic, follow_redirects=True).status_code == (200 if may else 404), slug
        for road, page in roads.items():
            assert may or (slug not in BOARD.findall(page) and f"Titlu {slug}" not in page), (slug, who, road)
        own, other = ("/jocuri/voievodate/forum/", "/forum/") if slug.startswith("voievodate-") else ("/forum/", "/jocuri/voievodate/forum/")
        assert (slug in BOARD.findall(roads[own])) is may and slug not in BOARD.findall(roads[other]), (slug, who)
        assert (f"Titlu {slug}" in roads["/forum/recent"]) is may
        sent = b.post(f"/forum/{slug}/new", title=f"Titlu {slug}", body="cuvinte").status_code
        assert (sent == 303) is (may and who != "visitor"), (slug, sent)


@pytest.mark.parametrize("who", SEES)
def test_a_games_problems_are_there_only_for_its_players(two, who):
    b, may = two[who], "voievodate" in SEES[who]
    for road in ("/jocuri/voievodate/probleme/", two["problem"]):
        assert ("Titlu problema" in b.get(road, 200 if may else 404).text) is may
    for road in ("/forum/", "/forum/recent", "/forum/search?q=cuvinte", "/", "/sitemap.xml", "/jocuri/voievodate/", "/jocuri/voievodate/forum/", "/forum/voievodate-probleme/"):
        page = b.c.get(road, follow_redirects=True).text
        assert may or ("Titlu problema" not in page and "/voievodate/probleme/" not in page.replace("next=/jocuri/voievodate/probleme/", "")), road
    assert ("Titlu problema" in b.get("/forum/search?q=problema").text) is may


def test_search_engines_are_told_of_the_public_places_alone(two):
    found = two["team"].get("/sitemap.xml").text + two["visitor"].get("/sitemap.xml").text
    assert "/jocuri/voievodate/" in found or "/regulile-casei/" in found
    for slug, level in BOARDS.items():
        assert level == "public" or f"/forum/{slug}/" not in found


def test_each_place_says_who_reads_it(two):
    team = two["team"]
    for page, said in (("/discutii/anunturi", "Public"), ("/discutii/taverna", "Membri"), ("/discutii/voievodate", "Jucători Voievodate"),
                       ("/discutii/cancelaria-principate", "Echipa Principate"), ("/discutii/cancelaria", "Echipa PlayHub"),
                       ("/forum/voievodate-ghiduri/", "Public"), ("/jocuri/voievodate/probleme/", "Jucători Voievodate")):  # fmt: skip
        assert re.search(rf'class="place place-\w+">.*?</svg> {said}</span>', team.get(page).text), page
    assert "Poate citi oricine, și fără cont." in words(two["voievodate"].get("/forum/voievodate-ghiduri/new").text)
    # a game not open yet says beforehand that its room will close
    assert "Când se deschide Principate" in words(two["principate"].get("/discutii/principate").text)
    assert "Când se deschide" not in words(two["voievodate"].get("/discutii/voievodate").text)


def test_a_member_without_the_game_learns_that_it_has_places_and_no_more(two):
    for page in ("/jocuri/voievodate/", "/discutii/", "/jocuri/voievodate/forum/"):
        said = two["principate"].get(page).text
        assert words(said).count("Voievodate are și locuri numai pentru jucătorii lui.") == 1, page
        assert ("Probleme" not in words(said) or page.endswith("/forum/")) and "/voievodate/probleme/" not in said and "Titlu problema" not in said
        assert "numai pentru jucătorii lui" not in two["voievodate"].get(page).text
        assert "numai pentru jucătorii lui" not in two["visitor"].get(page).text


def test_a_visitor_sees_names_and_nothing_else_of_people(two):
    topic = two["voievodate"].post("/forum/voievodate-ghiduri/new", title="Ghid", body="iată").headers["location"]
    page = two["visitor"].get(topic).text
    assert "Vulturul" in page and "/forum/u/" not in page and "forum-mark" not in page
    assert "hub-here" not in two["visitor"].get("/discutii/anunturi").text


def test_a_game_taken_off_closes_its_places_at_once(two):
    b = Browser(two["visitor"].app).player("e", "Lișița")
    vouch.link(b.db, "principate", "x" * 43, b.me())
    b.get("/discutii/voievodate")
    game = next(i.id for i in vouch.identities(b.db, b.me()) if i.iss == "voievodate-alfa")
    assert b.post("/intra/unlink", identity=game).status_code == 303
    b.get("/discutii/voievodate", 404)
    b.get("/jocuri/voievodate/probleme/", 404)


def test_a_games_moderator_has_rights_in_that_game_alone(two):
    keeper, player = two["keeper"], two["voievodate"]
    player.post("/discutii/voievodate", body="de ascuns")
    line = chat.history(player.db, "hub.voievodate", limit=1)[0]["id"]
    assert "Pentru moderatori" in words(keeper.get(f"/discutii/voievodate/m/{line}").text)
    player.post("/discutii/taverna", body="in taverna")
    there = chat.history(player.db, "hub.taverna", limit=1)[0]["id"]
    assert "Pentru moderatori" not in words(keeper.get(f"/discutii/taverna/m/{there}").text)
    keeper.get("/discutii/cancelaria-principate", 404)
    # kept from writing by the game's moderator: in the game's zone, rooms and forum alike, and nowhere else
    other = Browser(keeper.app).player("f", "Gaița")
    other.post("/discutii/voievodate", body="gălăgie")
    line = chat.history(other.db, "hub.voievodate", limit=1)[0]["id"]
    assert keeper.post(f"/discutii/voievodate/m/{line}", do="mute", hours="24", why="liniște").status_code in (200, 303)
    assert other.post("/discutii/voievodate", body="iar").status_code in (400, 403)
    assert other.post("/jocuri/voievodate/propuneri/new", title="Iar o idee", body="iar", anyway="1").status_code in (400, 403)
    assert other.post("/discutii/taverna", body="dincolo").status_code in (200, 303)
    assert other.post("/jocuri/principate/propuneri/new", title="Dincolo", body="da", anyway="1").status_code == 303
    page = words(other.get("/eu").text)
    assert "Un moderator de la Voievodate te-a oprit din scris acolo" in page
    assert other.post("/eu/cont", sure="da").status_code == 409  # nor does one begin afresh


# --- a zone's ways --------------------------------------------------------------------------------


def links(page):
    return re.findall(r'<a\b[^>]*href="([^"]+)"', page[page.index('id="main"') : page.index("</main>")])


@pytest.mark.parametrize("who", ["visitor", "voievodate", "principate", "team"])
@pytest.mark.parametrize("game", ["voievodate", "principate", "republici"])
def test_a_link_on_a_games_page_stays_in_the_game(two, who, game):
    others = {"voievodate", "principate", "republici"} - {game}
    for page in (f"/jocuri/{game}/", f"/jocuri/{game}/noutati/", f"/jocuri/{game}/forum/"):
        html = two[who].get(page).text
        menu = re.search(r'<nav class="zone".*?</nav>', html, re.S)[0]
        for href in (*links(html), *re.findall(r'href="([^"]+)"', menu)):
            allowed = href.startswith(("https://", "/intra/")) or game in href or href.startswith("/forum/t/") or href[0] in "?#" or href == "/forum/search"
            assert allowed and not any(o in href for o in others), (page, href)
    # and in its room, board and topic (a visitor has none of them)
    for page in () if who == "visitor" else (f"/discutii/{game}", f"/jocuri/{game}/propuneri/", two["ideas"][game]):
        if who == "principate" and page == "/discutii/voievodate":
            continue
        for href in links(two[who].get(page).text):
            assert not any(o in href for o in others), (page, href)


def test_a_game_in_the_works_leads_to_its_proposals(two):
    way = 'class="button" href="/jocuri/principate/propuneri/">Propuneri</a>'
    assert way in two["voievodate"].get("/jocuri/principate/").text and way not in two["visitor"].get("/jocuri/principate/").text
    assert 'class="button" href="/jocuri/voievodate/propuneri/"' not in two["voievodate"].get("/jocuri/voievodate/").text


def test_where_only_members_have_written_a_visitor_is_not_told_that_nobody_has(tmp_path):
    app = seeded(make(tmp_path))
    Browser(app).player("a", "Vulturul").post("/discutii/taverna", body="Bună!")
    page = Browser(app).get("/").text
    assert "Nu a scris încă nimeni nimic" not in page and "Restul se vede după ce intri" in page


def test_a_games_menu_and_colour_are_on_every_page_of_its_zone(two):
    b, topic = two["voievodate"], two["problem"]
    for page in ("/jocuri/voievodate/", "/jocuri/voievodate/noutati/", "/jocuri/voievodate/forum/", "/discutii/voievodate", "/forum/voievodate-caut-jucatori/",
                 "/forum/voievodate-caut-jucatori/new", "/jocuri/voievodate/propuneri/", "/jocuri/voievodate/propuneri/new", two["ideas"]["voievodate"], topic):  # fmt: skip
        html = b.get(page).text
        assert re.search(r'<body class="[^"]*in-zone is-voievodate', html), page
        menu = re.search(r'<nav class="zone".*?</nav>', html, re.S)[0]
        for name in ("Noutăți", "Discuții", "Forum", "Întrebări", "Propuneri", "Probleme", "Ghiduri și povești", "Caut jucători"):
            assert menu.count(f">{name}</a>") == 2, (page, name)
        assert "Cancelaria" not in menu
    menu = re.search(r'<nav class="zone".*?</nav>', b.get("/jocuri/principate/").text, re.S)[0]
    assert re.findall(r">([^<>]+)</a></li>", menu)[:4] == ["Noutăți", "Discuții", "Forum", "Propuneri"] and "Probleme" not in menu
    for page in ("/", "/discutii/taverna", "/forum/", "/forum/firul-povestii/", "/eu"):
        assert 'class="zone"' not in b.get(page).text, page
    assert 'class="zone"' not in b.get("/discutii/cancelaria-voievodate", 404).text


FIVE = ["Întrebări", "Ghiduri și povești", "Propuneri", "Probleme", "Caut jucători"]


def test_each_game_s_forum_has_the_same_five_sections_in_the_same_order(two):
    for who, b in ((w, two[w]) for w in SEES):
        for game in ("voievodate", "principate", "republici"):
            rows = re.findall(r'<li class="fo-row.*?</li>', b.get(f"/jocuri/{game}/forum/").text, re.S)
            assert [re.search(r"<b[^>]*>(.*?)</b>", r)[1] for r in rows][:5] == FIVE, (who, game)
            assert sum("Se deschide odată cu jocul" in r for r in rows) == (0 if game == "voievodate" else 4), (who, game)
    assert two["team"].get("/jocuri/alt-joc/forum/", 404)


def test_the_common_forum_has_no_game_s_section_and_leads_to_each_game_s(two):
    page = two["team"].get("/forum/").text
    main = page[page.index('id="main"') : page.index("</main>")]
    assert not re.search(r"/forum/(voievodate|principate|republici)-", main) and not re.search(r"/jocuri/\w+/(propuneri|probleme)/", main.replace("/jocuri/playhub/propuneri/", ""))
    assert re.findall(r'class="fo-game is-(\w+)" href="/jocuri/(\w+)/forum/"', main) == [(g, g) for g in ("voievodate", "principate", "republici")]
    assert "Titlu voievodate-ghiduri" not in main and "Titlu istoria-noastra" in main  # what is talked about here, here alone


def test_a_game_s_topic_leads_back_to_its_own_forum(two):
    page = two["team"].get(two["topics"]["voievodate-ghiduri"]).text
    assert 'aria-current="page"' in page and re.search(r'href="/jocuri/" aria-current="page"', page) and not re.search(r'href="/forum/" aria-current="page"', page)
    assert "/jocuri/voievodate/forum/" in page
    assert re.search(r'href="/forum/" aria-current="page"', two["team"].get(two["topics"]["istoria-noastra"]).text)


def test_the_rooms_have_four_groups(two):
    team = two["team"]
    assert re.findall(r"<h2[^>]*>(PlayHub|Voievodate|Principate|Republici)</h2>", team.get("/discutii/").text) == [
        "PlayHub", "Voievodate", "Principate", "Republici"]  # fmt: skip


# --- the levels' table --------------------------------------------------------------------------


def site_with(tmp_path, change, **environ):
    """The application with its games.yml changed."""
    import shutil

    from paths import APPLICATION

    from nest import create_app

    copy = tmp_path / "app"
    if not copy.exists():
        shutil.copytree(APPLICATION, copy, ignore=shutil.ignore_patterns(".git", "tests", ".venv", "__pycache__"))
    said = (APPLICATION / "games.yml").read_text(encoding="utf-8")
    (copy / "games.yml").write_text(change(said), encoding="utf-8")
    return create_app(copy, environ={
        "NEST_APP_WORKSPACE": str(tmp_path / "ws"), "NEST_ENV": "production", "NEST_MIGRATE": "auto", "NEST_SECRET_KEY": "p" * 60,
        "NEST_PLAYHUB__PLAYHUB_SITE__ASK_WORLDS": "false", **BOTH, **environ})  # fmt: skip


def test_a_level_nobody_knows_stops_the_start_and_a_place_without_one_is_the_teams(tmp_path):
    with pytest.raises(Exception, match="there is no level 'membri'"):
        site_with(tmp_path, lambda s: s.replace('"hub:taverna", level: members', '"hub:taverna", level: membri'))
    app = seeded(site_with(tmp_path, lambda s: re.sub(r'  - \{at: "hub:taverna".*\n', "", s)))
    Browser(app).player("a", "Vulturul").get("/discutii/taverna", 404)
    Browser(app).team().get("/discutii/taverna")


def test_a_game_that_opens_closes_its_rooms_to_its_players(tmp_path):
    before = Browser(seeded(site_with(tmp_path, str))).player("a", "Vulturul")
    before.post("/discutii/principate", body="spus dinainte")
    before.get("/jocuri/principate/probleme/", 404)
    app = seeded(site_with(tmp_path, lambda s: s.replace("playable: false", "playable: true", 1)))
    after = Browser(app).player("a", "Vulturul")
    after.get("/discutii/principate", 404)
    theirs = Browser(app).player("b", "Barza", world="principate")
    assert "spus dinainte" in theirs.get("/discutii/principate").text
    theirs.get("/jocuri/principate/probleme/"), theirs.get("/forum/principate-caut-jucatori/")  # the boards of a game one can play come by themselves
    # and it is not opened again to all over what was written there
    again = Browser(seeded(site_with(tmp_path, str))).player("a", "Vulturul")
    again.get("/discutii/principate", 404)


def test_a_place_is_never_opened_over_what_was_written_there(tmp_path):
    team = Browser(seeded(site_with(tmp_path, str))).team()
    team.post("/discutii/cancelaria", body="între noi")
    app = seeded(site_with(tmp_path, lambda s: s.replace('"hub:cancelaria", level: team', '"hub:cancelaria", level: public')))
    Browser(app).get("/discutii/cancelaria", 404)


# --- marks -------------------------------------------------------------------------------------


def test_the_marks_are_ones_own_choice_and_go_with_the_game_and_the_account(two):
    b, other = Browser(two["visitor"].app).player("g", "Ciuful"), two["principate"]
    vouch.link(b.db, "principate", "y" * 43, b.me())
    topic = propose(b, "Semne", "da")
    assert "forum-mark" not in other.get(topic).text
    assert b.post("/eu/semne", joc=["principate", "voievodate", "republici", "altceva"]).status_code == 303
    page = other.get(topic).text
    assert [m for m in re.findall(r'forum-c-(\w+)" role="img" aria-label="\w+"', page)] == ["voievodate", "principate"]
    b.post("/discutii/taverna", body="semne in taverna")
    assert 'hub-c-voievodate" role="img" aria-label="Voievodate"' in other.get("/discutii/taverna").text
    game = next(i.id for i in vouch.identities(b.db, b.me()) if i.iss == "principate")
    b.post("/intra/unlink", identity=game)
    assert "forum-c-principate" not in re.sub(r'<nav class="zone".*?</nav>', "", other.get(topic).text, flags=re.S)
    assert b.post("/eu/semne").status_code == 303 and "forum-mark" not in other.get(topic).text
    b.post("/eu/semne", joc="voievodate")
    me = b.me()
    assert b.post("/eu/cont", sure="da").status_code == 303
    with b.db.session() as s:
        assert s.scalar(text("SELECT count(*) FROM playhub_mark WHERE user_id = :n"), {"n": me}) == 0


# --- polls -------------------------------------------------------------------------------------


def test_a_poll_is_voted_on_the_games_page_and_shown_in_its_room(two):
    b, other = two["voievodate"], two["principate"]
    topic = propose(b, "Ce urmează", "Alegeți.")
    assert b.post(f"{topic}poll", poll_question="Ce vrei întâi?", poll_choices="Moară\nPod").status_code == 404  # the team's to ask
    assert two["team"].post(f"{topic}poll", poll_question="Ce vrei întâi?", poll_choices="Moară\nPod").status_code == 303
    page = b.get("/jocuri/voievodate/").text
    assert "Părerea ta" in page and "Ce vrei întâi?" in page and "Părerea ta" not in b.get("/").text
    assert "Ce vrei întâi?" not in b.get("/jocuri/principate/").text and "Ce vrei" not in two["visitor"].get("/jocuri/voievodate/").text
    option = re.search(r'name="option" value="(\d+)"', page)[1]
    number = topic_of(b, topic)
    r = b.post(f"/forum/t/{number}/vote", option=option, back="/jocuri/voievodate/")
    assert r.status_code == 303 and r.headers["location"] == "/jocuri/voievodate/"
    assert "alegerea ta" in b.get("/jocuri/voievodate/").text
    # sent to the game's room, with its address in the writing box; there it is a card
    to = re.search(r'href="(/discutii/voievodate\?say=[^"]+)"', b.get(topic).text)[1]
    said = re.search(r"<textarea[^>]*>([^<]+)</textarea>", b.get(to).text)[1]
    assert said == f"https://playhub.ro/forum/t/{number}/"
    b.post("/discutii/voievodate", body=said)
    card = re.search(r'<a class="hub-card[^>]*>.*?</a>', b.get("/discutii/voievodate").text, re.S)[0]
    assert "Ce vrei întâi?" in card and "Votează" in card
    # one who may not write in that room is not sent there
    assert "/discutii/voievodate?say=" not in other.get(topic).text


def test_a_poll_tells_nothing_where_some_could_not_open_it(two):
    b = two["voievodate"]
    topic = b.post("/forum/voievodate-caut-jucatori/new", title="Ascuns", body="da", poll="1", poll_question="Întrebare ascunsă?", poll_options="A\nB").headers["location"]
    b.post("/discutii/taverna", body=f"https://playhub.ro{topic}")
    page = b.get("/discutii/taverna").text
    assert topic in page and "Întrebare ascunsă?" not in page


# --- the news ----------------------------------------------------------------------------------

FEED = {
    "format": 1,
    "name": "Orice",
    "releases": [
        {"version": "2.0", "date": "2099-01-02", "title": {"ro": "Târgul <b>mare</b>", "en": "The great fair"},
         "text": {"ro": "Un rând.\n\nAl doilea.", "en": "One.\n\nTwo."}, "pictures": [
             {"src": "https://voievodate.example/a.png", "thumb": "https://voievodate.example/a.png", "caption": {"ro": "Târgul, iarna"}}]},
        {"version": "1.9", "date": "2020-01-02", "title": {"ro": "Demult"}}]}  # fmt: skip


@pytest.fixture
def told(two, monkeypatch):
    """The games' releases as the module gives them, once read."""
    from datetime import date

    from nest_releases import Picture, Release

    def release(r):
        pictures = tuple(Picture("/_releases/a.webp", "/_releases/a-s.webp", p["caption"]["ro"]) for p in r.get("pictures", ()))
        return Release(r["version"], date.fromisoformat(r["date"]), r["title"]["ro"], (r.get("text") or {}).get("ro", ""), "",
                       pictures, "Voievodate", "voievodate", "https://voievodate.example/releases.json")  # fmt: skip

    class Told:
        def all(self, name=""):
            return [release(r) for r in FEED["releases"]]

    nest, asked = two["visitor"].nest, two["visitor"].nest.lookup
    monkeypatch.setattr(nest, "lookup", lambda name, *a: Told() if name == "releases.of" else asked(name, *a))


def test_a_release_and_the_teams_news_are_one_list_by_date(two, told):
    b = two["visitor"]
    page = b.get("/noutati/").text
    order = [words(page).index(t) for t in ("Târgul &lt;b&gt;mare&lt;/b&gt;", "PlayHub, un loc al jucătorilor", "Demult")]
    assert order == sorted(order) and "<b>mare</b>" not in page
    shot = re.search(r'<li><a href="/_releases/a.webp"><img class="shot"[^>]*></a><span dir="auto">Târgul, iarna</span></li>', page)[0]
    assert 'width="1600" height="900"' in shot and 'alt="Târgul, iarna"' in shot
    assert page.count('class="said"') >= 3
    # on the game's own page only its own; on another's nothing of it
    here = b.get("/jocuri/voievodate/noutati/").text
    assert "Demult" in here and "un loc al jucătorilor" not in here
    assert "Demult" not in b.get("/jocuri/principate/noutati/").text
    home = b.get("/").text
    assert 'class="leaf pictured is-voievodate" href="/jocuri/voievodate/noutati/#voievodate-2.0"' in home and 'loading="lazy"' in home


# --- a workspace of before ---------------------------------------------------------------------


def test_a_workspace_of_before_the_zones_shows_the_new_structure(tmp_path):
    app = make(tmp_path / "ws")
    db = app.state.nest.bindings.get("nest.db")
    note = tmp_path / "ws" / "playhub-site.json"
    for old in ("propuneri", "ghiduri-si-povesti", "caut-jucatori"):
        forum.ensure_board(db, old.title(), slug=old)
    from nest_auth.sessions import create_user

    ana = create_user(db, "ana@example.ro", "a-long-passphrase-9", name="Ana").id
    for board, title in (("propuneri", "Principate: o gară"), ("propuneri", "O moară"), ("ghiduri-si-povesti", "Republici și eu"),
                         ("caut-jucatori", "Vecini")):  # fmt: skip
        forum.start_topic(db, forum.board(db, board), ana, title, "vorbe")
    note.write_text(json.dumps(["pagina", "noutate", "boards"]), encoding="utf-8")
    with db.session() as s, s.begin():  # (written days ago)
        s.execute(text("UPDATE forum_topic SET created_at = '2026-12-01 10:00:00'"))
    seeded(app)
    b = Browser(app).player("a", "Vulturul")
    for board, title in (("principate-propuneri", "Principate: o gară"), ("voievodate-propuneri", "O moară"),
                         ("republici-propuneri", "Republici și eu"), ("voievodate-caut-jucatori", "Vecini")):  # fmt: skip
        assert title in b.c.get(f"/forum/{board}/", follow_redirects=True).text, board
    assert forum.board(db, "propuneri") is None and forum.board(db, "caut-jucatori") is None
    # done once: a board the team makes under the old name later stays
    forum.ensure_board(db, "Propuneri", slug="propuneri")
    seeded(app)
    assert forum.board(db, "propuneri") is not None


def test_a_draft_nobody_touched_follows_its_file(tmp_path):
    from nest_content import EntryData
    from nest_content import service as content

    app = seeded(make(tmp_path / "ws"))
    db, registry = app.state.nest.bindings.get("nest.db"), app.state.nest.module_state["content"]["types"]
    index = app.state.nest.bindings.get("nest.search")

    def write(slug, body, by=None):
        e = content.entry_by_path(db, f"/{slug}/")
        content.save_entry(db, index, registry, EntryData(type="pagina", title=e.title, slug=slug, body=body, status="published",
                                                          author_id=by), existing_id=e.id)  # fmt: skip

    write("regulile-casei", '<p class="draft">vechi</p>')
    write("confidentialitate", '<p class="draft">al echipei</p>', by=1)
    note = tmp_path / "ws" / "playhub-site.json"  # as a site of before has it: without what was last put in place of each page
    note.write_text(json.dumps([x for x in json.loads(note.read_text(encoding="utf-8")) if not x.startswith("pagina:")]), encoding="utf-8")
    seeded(app)
    b = Browser(app)
    assert "Ce credem" in b.get("/regulile-casei/").text and "What we believe" in b.get("/en/regulile-casei/").text
    assert "al echipei" in b.get("/confidentialitate/").text
