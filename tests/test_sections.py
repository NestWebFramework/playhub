"""The forum's sections as the owner keeps them: who sees one, those added, those every game has; and that nothing written is opened to more people."""

import json
import re

import pytest
from conftest import Browser, make, seeded
from nest_forum import service as forum
from test_site import words

AT = "/admin/playhub-team/forum"
PASSWORD = "o-parola-destul-de-lunga"


@pytest.fixture
def house(tmp_path):
    """The site, its owner, a player of Voievodate, a member with no game open yet, a visitor."""
    app = seeded(make(tmp_path / "ws"))
    owner = Browser(app).team()
    return owner, Browser(app).player("a", "Vulturul"), Browser(app)


def save(b, slug, status=303, **said):
    page = b.get(f"{AT}/{slug}").text
    form = {"title": re.search(r'name="title"[^>]*value="([^"]*)"', page)[1] if 'name="title"' in page else "", "about": re.search(r'name="about"[^>]*value="([^"]*)"', page)[1],
            "who": re.search(r'name="who" value="(\w+)" checked', page)[1], "starts": "all"} | said  # fmt: skip
    r = b.post(f"{AT}/{slug}", **form)
    assert r.status_code == status, r.text[:300]
    return r


def add(b, zone, **said):
    r = b.post(f"{AT}/zona/{zone}/noua", **({"title": "Negustori", "about": "Cine ce vinde.", "who": "members", "starts": "all"} | said))
    assert r.status_code == 303, r.text[:300]
    return r.headers["location"].split("#")[1]


def test_the_owner_closes_a_section_to_visitors_and_opens_it_again_while_nobody_wrote(house):
    owner, player, visitor = house
    visitor.get("/forum/voievodate-ghiduri/")
    save(owner, "voievodate-ghiduri", who="members")
    visitor.get("/forum/voievodate-ghiduri/", 404)
    assert "voievodate-ghiduri" not in visitor.get("/sitemap.xml").text and player.get("/forum/voievodate-ghiduri/")
    save(owner, "voievodate-ghiduri", who="public")
    visitor.get("/forum/voievodate-ghiduri/")


def test_what_is_written_is_never_opened_to_more_people(house):
    owner, player, visitor = house
    topic = player.post("/forum/voievodate-intrebari/new", title="Cum fac foc?", body="Am surcele.").headers["location"]
    page = owner.get(f"{AT}/voievodate-intrebari").text
    assert re.search(r'value="public" disabled', page) and not re.search(r'value="(members|players|team)"[^>]* disabled', page)
    for who in ("public",):  # nor by a form made by hand
        assert "cine a scris acolo a știut cine îl citește" in words(save(owner, "voievodate-intrebari", 400, who=who).text)
    assert visitor.c.get(topic).status_code == 404
    visitor.get("/forum/voievodate-intrebari/", 404)
    # narrower at any time; and back to what it was, for nobody has written since
    save(owner, "voievodate-intrebari", who="team")
    player.get("/forum/voievodate-intrebari/", 404)
    save(owner, "voievodate-intrebari", who="members")
    assert "Cum fac foc?" in player.get("/forum/voievodate-intrebari/").text


def test_back_is_refused_once_somebody_wrote_in_the_narrower_one(house):
    owner, player, _visitor = house
    save(owner, "voievodate-ghiduri", who="team")
    assert owner.post("/forum/voievodate-ghiduri/new", title="Între noi", body="Taină.").status_code == 303
    save(owner, "voievodate-ghiduri", 400, who="public")
    save(owner, "voievodate-ghiduri", 400, who="members")
    player.get("/forum/voievodate-ghiduri/", 404)
    assert "Între noi" not in player.get("/forum/recent").text


def test_one_made_by_the_owner_is_seen_by_those_chosen(house):
    owner, player, visitor = house
    slug = add(owner, "voievodate")
    assert slug == "voievodate-negustori" and player.get(f"/forum/{slug}/") and visitor.get(f"/forum/{slug}/", 404)
    page = player.get("/jocuri/voievodate/forum/").text
    assert page.index("voievodate-caut-jucatori") < page.index(slug) and slug not in player.get("/forum/").text
    assert player.post(f"/forum/{slug}/new", title="Vând sare", body="Două ocale.").status_code == 303
    public = add(owner, "comun", title="Cărți", who="public", starts="team")
    assert visitor.get(f"/forum/{public}/") and public in visitor.get("/forum/").text
    assert player.post(f"/forum/{public}/new", title="Eu", body="da").status_code in (403, 404)
    hidden = add(owner, "voievodate", title="Sfat", who="team")
    player.get(f"/forum/{hidden}/", 404)
    assert "Sfat" not in player.get("/jocuri/voievodate/forum/").text


def test_an_address_used_before_brings_back_nothing_of_the_old_one(house):
    owner, player, visitor = house
    slug = add(owner, "comun", title="Cărți", who="public")
    owner.get(f"/admin/forum/boards/{slug}/delete")
    b = forum.board(owner.db, slug)
    forum.delete_board(owner.db, b.id)
    assert add(owner, "comun", title="Cărți", who="team") == slug
    visitor.get(f"/forum/{slug}/", 404)
    player.get(f"/forum/{slug}/", 404)


def test_the_five_of_a_game_are_neither_moved_nor_deleted(house):
    owner = house[0]
    for slug in ("voievodate-intrebari", "voievodate-caut-jucatori"):
        page = owner.get(f"{AT}/{slug}").text
        assert "nu se șterge și nu se mută" in words(page) and "/delete" not in page and "/archive" not in page
        assert owner.post(f"/admin/forum/boards/{slug}/archive", archived="1").status_code == 409
        assert owner.post(f"/admin/forum/boards/{slug}/delete", sure="1").status_code == 409
        assert owner.post(f"{AT}/{slug}/muta", way="up").status_code == 404
    page = owner.get(AT).text
    assert page.count("/muta") == 4  # the common ones move


def test_those_added_move_among_themselves_and_the_common_ones_too(house):
    owner, player, _visitor = house
    one, two = add(owner, "voievodate", title="Unu"), add(owner, "voievodate", title="Doi")
    order = lambda: [x for x in re.findall(r'href="/forum/([\w-]+)/"', player.get("/jocuri/voievodate/forum/").text) if x in (one, two)]  # noqa: E731
    assert order() == [one, two]
    assert owner.post(f"{AT}/{two}/muta", way="up").status_code == 303 and order() == [two, one]
    owner.post(f"{AT}/{two}/muta", way="up")  # the first already
    assert order() == [two, one]
    common = lambda: re.findall(r'<b dir="auto">([^<]+)</b></a>', player.get("/forum/").text)[:4]  # noqa: E731
    was = common()
    slug = re.search(rf'id="([\w-]+)"><div><b dir="auto">{was[1]}</b>', owner.get(AT).text)[1]
    owner.post(f"{AT}/{slug}/muta", way="up")
    assert common() == [was[1], was[0], *was[2:]]


def test_only_the_owner_has_these_pages(house):
    owner, player, _visitor = house
    keeper = Browser(owner.app).player("k", "Pârcălabul")
    keeper.helps("keeper", "game:voievodate")
    for b in (player, keeper):
        for road in (AT, f"{AT}/voievodate-intrebari", f"{AT}/zona/voievodate/noua"):
            assert b.c.get(road, follow_redirects=False).status_code in (303, 403, 404), road
        assert b.post(f"{AT}/voievodate-intrebari", title="X", about="", who="team", starts="all").status_code in (303, 403, 404)
        assert b.post(f"{AT}/zona/comun/noua", title="X", about="", who="public", starts="all").status_code in (303, 403, 404)
    assert "Întrebări" in words(player.get("/jocuri/voievodate/forum/").text)


def test_bad_names_places_and_words(house):
    owner, player, _visitor = house
    owner.get(f"{AT}/nu-exista", 404)
    owner.get(f"{AT}/zona/alt-joc/noua", 404)
    r = owner.post(f"{AT}/zona/comun/noua", title="  ", about="", who="members", starts="all")
    assert r.status_code == 400 and "O secțiune are nevoie de un nume." in words(r.text)
    slug = add(owner, "comun", title='<img src=x onerror=alert(1)>"', about="<script>x</script>", who="nimic")
    page = owner.get(AT).text + owner.get(f"{AT}/{slug}").text + owner.get("/forum/").text
    assert "<img src=x" not in page and "<script>x" not in page
    player.get(f"/forum/{slug}/", 404)  # who sees it was not said rightly: the team


def test_another_worker_hears_of_the_choice(house, tmp_path):
    owner, _player, _visitor = house
    other = Browser(make(tmp_path / "ws"))
    other.get("/forum/voievodate-ghiduri/")
    save(owner, "voievodate-ghiduri", who="members")
    other.get("/forum/voievodate-ghiduri/", 404)
    kept = json.loads((tmp_path / "ws" / "playhub-sections.json").read_text(encoding="utf-8"))
    assert kept["voievodate-ghiduri"]["who"] == "members"


def test_the_history_tells_it(house):
    owner = house[0]
    save(owner, "voievodate-ghiduri", who="members")
    add(owner, "voievodate")
    said = words(owner.get("/admin/playhub-team/istoric?ce=forum").text)
    assert "A schimbat o secțiune" in said and "A făcut o secțiune" in said


def test_marked_words_are_bold_everywhere_and_never_html(house):
    _owner, player, visitor = house
    typed = "*tare* și _încet_ <b>nu</b> *<img src=x>*"
    topic = player.post("/forum/voievodate-ghiduri/new", title="Scris", body=typed).headers["location"]
    player.post("/discutii/taverna", body=typed)
    for page in (visitor.get(topic).text, player.get("/discutii/taverna").text):
        assert "<strong>tare</strong>" in page and "<em>încet</em>" in page and "<strong>&lt;img src=x&gt;</strong>" in page
        assert "<img src=x>" not in page and "&lt;b&gt;nu&lt;/b&gt;" in page
    assert "Vulturul: tare și încet" in words(player.get("/discutii/").text)  # in a line of a list, the words alone
