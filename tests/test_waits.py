"""The number of answers told to the game: asked once, after the first of them; only after a yes, and only the number."""

import re

import pytest
from conftest import ADDRESS, KEY, Browser, make, seeded
from nest_vouch import notes

ASKS = "Vrei să vezi și în joc când îți răspunde cineva?"


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    app = seeded(make(tmp_path_factory.mktemp("waits")))
    return Browser(app).player(1, "Ilinca"), Browser(app).player(2, "Vlad")


def told(b):
    """What the game's own server is answered."""
    r = b.another().c.get("/intra/waits", headers={notes.HEADER: notes.call(KEY, by="voievodate-alfa", to="playhub", path="/intra/waits")})
    assert r.status_code == 200, r.text
    return dict(line.split(" ") for line in r.text.splitlines())


def test_asked_once_after_an_answer_and_told_the_number_alone(two):
    ana, vlad = two
    assert ASKS not in ana.get("/").text and ASKS not in ana.get("/clopotel/").text  # nobody answered yet
    topic = ana.post("/forum/voievodate-intrebari/new", title="Cum fac foc?", body="Am surcele.").headers["location"]
    n = re.search(r"/t/(\d+)", topic)[1]
    vlad.post(f"/forum/t/{n}/reply", body="Cu cremene și amnar.")
    assert ASKS not in ana.get("/").text and "Arată-mi și în joc" not in ana.get("/eu").text  # the game does not ask for it yet
    assert told(ana) == {}  # not before a yes
    home = ana.get("/").text
    assert ASKS in home and "Jocul primește doar numărul" in home
    assert ana.post("/intra/waits", site="voievodate-alfa", answer="yes", next="/").headers["location"] == "/"
    assert told(ana) == {"1" * 43: "1"} and ASKS not in ana.get("/").text
    page = ana.get("/clopotel/").text  # read here: nothing waits any more
    assert ASKS not in page and "Vlad" in page and told(ana) == {}


def test_the_switch_on_one_s_own_page(two):
    ana, vlad = two
    mine = ana.get("/eu").text
    assert "Nu mai arăta în joc" in mine
    ana.post("/intra/waits", site="voievodate-alfa", answer="no", next="/eu")
    n = re.search(r"/t/(\d+)", ana.get("/forum/voievodate-intrebari/").text)[1]
    vlad.post(f"/forum/t/{n}/reply", body="Merge și cu iască.")
    assert told(ana) == {} and "Arată-mi și în joc" in ana.get("/eu").text and ASKS not in ana.get("/").text


def test_the_questions_stand_first_and_the_old_forum_is_shown(two):
    page = two[0].get("/forum/").text
    signs = re.search(r'<ul class="forum-signs-row">.*?</ul>', page, re.S)[0]
    assert signs.index("voievodate-intrebari") < signs.index("voievodate-ghiduri")
    group = re.search(r'id="group-voievodate">.*?</section>', page, re.S)[0]
    assert group.index("voievodate-intrebari") < group.index("voievodate-ghiduri")
    assert 'href="https://alfa.voievodate.ro/forum/"' in group and "Forumul vechi din joc" in group
    visitor = two[0].another()
    assert "Cum fac foc?" in visitor.get("/forum/voievodate-intrebari/").text  # anyone may read them
    assert ADDRESS


def test_the_privacy_page_says_it(two):
    assert "primește doar numărul" in two[0].get("/confidentialitate/").text
