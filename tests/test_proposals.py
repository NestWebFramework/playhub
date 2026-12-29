"""The games' proposals on PlayHub: who sees them, a document for anyone, the word of a release, one's own words deleted."""

import re
from datetime import date

import pytest
from conftest import ADDRESS, Browser, make, propose, seeded
from nest_auth import icons_beside
from nest_proposals.files import QUIET
from test_site import words
from test_zones import BOTH, raise_up

FILE = b"<!doctype html><h1>Linia de la port</h1><script>parent.document.title='x'</script>"
AT = "/jocuri/principate/propuneri/"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("proposals"), **BOTH))


def document(b, title, publish=True, **more):
    b.get("/healthz")
    r = b.c.post(AT + "document", data={"csrf_token": b.c.cookies["nest_csrf"], "title": title, "then": "look", "reviews": "1", **more},
                 files={"file": ("linia.html", FILE, "text/html")})
    assert r.status_code == 303, words(r.text)[-300:]
    if publish:
        assert b.post(r.headers["location"] + "publish").status_code == 303
    return r.headers["location"]


def test_members_propose_and_a_visitor_does_not_know_of_it(app):
    one, other, visitor = Browser(app).player("a", "Vulturul"), Browser(app).player("b", "Barza", world="principate"), Browser(app)
    idea = propose(one, "Un pod peste râu", "Ar scurta drumul.", "principate")
    page = words(other.get(idea).text)
    assert "Idee de la Vulturul" in page and "azi" in page and "Propusă" in page and "Susțin" in page and "Pentru echipă" not in page
    assert "Membri" in page and 'href="/jocuri/principate/propuneri/" aria-current' in other.get(idea).text
    assert "susțin" in words(other.get(AT).text) and "Ce se întâmplă cu ideile" in words(other.get(AT + "board").text)
    assert "What becomes of the ideas" in other.get("/en" + AT + "board").text
    for road in (AT, AT + "board", AT + "new", idea):
        assert visitor.c.get(road).status_code in (303, 404), road
        assert "Un pod" not in visitor.c.get(road, follow_redirects=True).text
    for road in ("/", "/forum/", "/jocuri/principate/", "/sitemap.xml"):
        assert "Un pod" not in visitor.c.get(road).text and "/propuneri/" not in visitor.c.get(road).text, road
    # the forum's old address of the board, and the topic's, lead here; the forum lists no such board
    assert other.get("/forum/principate-propuneri/", 303).headers["location"] == AT
    assert "principate-propuneri" not in other.get("/forum/").text and "Un pod" in other.get("/forum/recent").text


def test_playhub_has_proposals_of_its_own(app):
    """The ideas for the site itself: every member's, in the common zone, moved along by PlayHub's keepers and no game's."""
    one, other, visitor, keeper = Browser(app).player("p", "Pupăza"), Browser(app).player("q", "Cinteza", world="principate"), Browser(app), Browser(app)
    keeper.player("r", "Sticletele").helps("keeper", "game:voievodate")
    at = "/jocuri/playhub/propuneri/"
    idea = propose(one, "Un calendar comun", "Să vedem sărbătorile tuturor.", "playhub")
    assert idea.startswith(at) and "Un calendar comun" in other.get(at).text and "Propuneri · PlayHub" in words(other.get(at).text)
    for road in ("/", "/forum/"):  # the ways to it, for whoever may read it
        assert f'href="{at}"' in other.get(road).text and f'href="/en{at}"' in other.get("/en" + road).text, road
        assert at not in visitor.get(road).text, road
    for road in (at, at + "new", idea):
        assert visitor.c.get(road).status_code in (303, 404) and "Un calendar" not in visitor.c.get(road, follow_redirects=True).text, road
    assert 'class="zone' not in other.get(at).text  # no game's band above it: the forum's, and the page says whose
    assert '<p class="muted"><a href="/forum/">Comunitate</a></p>' in other.get(at).text and re.search(r'href="/forum/" aria-current="page"', other.get(idea).text)
    assert '<p class="muted"><a href="/forum/">' not in other.get("/jocuri/voievodate/propuneri/").text
    assert keeper.post(idea + "step", step="seen").status_code == 404
    one.helps("keeper")
    assert one.post(idea + "step", step="seen").status_code == 303 and "Văzută" in words(other.get(idea).text)
    assert "Un calendar comun" not in other.get("/jocuri/voievodate/propuneri/").text


def test_a_draft_is_its_teams_and_a_document_for_anyone_is_read_without_an_account(app):
    team, player, keeper, visitor = Browser(app).team(), Browser(app).player("c", "Cucul"), Browser(app).player("d", "Dropia"), Browser(app)
    raise_up(keeper, "principate", "keeper"), raise_up(player, "principate")
    draft = document(team, "Linia de la port", publish=False, who="all")
    player.get(draft, 404), visitor.get(draft, 404), visitor.get(f"{draft}file/1", 404)
    assert player.post(draft + "publish").status_code == 404 and "Ciornă" in keeper.get(draft).text  # its keeper's: a moderator (the player here) neither reads nor moves
    assert team.post(draft + "publish").status_code == 303
    assert player.post(draft + "review", stars="4", body="Vorba unui jucător.").status_code == 303
    page = visitor.get(draft)
    assert "Linia de la port" in page.text and "Vorba unui" not in page.text and "Cucul" not in page.text
    assert """content="frame-src 'self'">""" in page.text.split("</head>")[0]  # (the news may frame a video; this page nothing else)
    file = visitor.get(f"{draft}file/1", **{"sec-fetch-dest": "iframe"})
    assert file.text.replace(QUIET, "") == FILE.decode() and file.headers["content-security-policy"].startswith("sandbox allow-scripts; default-src 'none'") and "set-cookie" not in file.headers
    assert visitor.get(f"{draft}file/1", 303, **{"sec-fetch-dest": "document"}).headers["location"] == draft
    assert f"{ADDRESS}{draft}" in visitor.get("/sitemap.xml").text
    assert 'href="/jocuri/principate/propuneri/"' in visitor.get("/jocuri/principate/").text  # its menu leads there now
    assert "Un pod" not in visitor.get(AT).text


def test_a_release_brings_a_proposal_and_its_news_say_whose(app, monkeypatch):
    from nest_releases import Release

    one, other, visitor = Browser(app).player("e", "Egreta"), Browser(app).player("f", "Fazanul"), Browser(app)
    idea = propose(one, "Felinare în târg", "Seara nu se vede.")
    number = int(idea.rstrip("/").rsplit("/", 1)[1])
    news = [Release("0.9", date(2026, 12, 25), "Felinarele", "S-a făcut lumină.", "", (), "Voievodate", "voievodate", "x", (number,))]
    told = type("Told", (), {"all": lambda self, name="": news if name in ("", "Voievodate") else []})()
    asked = app.state.nest.lookup
    monkeypatch.setattr(app.state.nest, "lookup", lambda name, *a: told if name == "releases.of" else asked(name, *a))
    assert app.state.nest.module_state["proposals"]["settle"]() == 1
    page = other.get(idea).text
    assert "E în joc, din Voievodate 0.9" in page and "A venit singură" in page and 'href="/jocuri/voievodate/noutati/#voievodate-0.9"' in page
    here = other.get("/jocuri/voievodate/noutati/").text
    assert f'href="{idea}"' in here and "propusă de Egreta" in here
    sign = icons_beside(app.state.nest, [one.me()])[one.me()]["path"]
    assert sign in here.split("Din propuneri")[1].split("propusă de")[0] and sign in page.split("Idee de la")[0]  # with their icon
    assert "Felinare în târg" not in visitor.get("/jocuri/voievodate/noutati/").text  # the members' alone
    # all one wrote deleted: the idea too, and what one supported counts no more once the account goes
    assert one.post("/eu/scrise", sure="da").status_code == 303
    other.get(idea, 404)
    assert "Egreta" not in other.get("/jocuri/voievodate/noutati/").text


def test_all_of_it_goes_with_the_account(app):
    from sqlalchemy import text

    one, other = Browser(app).player("g", "Graurul"), Browser(app).player("h", "Huhurezul")
    idea = propose(other, "O livadă la marginea satului")
    assert one.post(idea + "support", on="1").status_code == 303 and re.search(r"<b>1</b>\s*<span>susține", other.get("/jocuri/voievodate/propuneri/").text)
    mine = propose(one, "Stupi lângă pădure")
    me = one.me()
    assert one.post("/eu/cont", sure="da").status_code == 303
    other.get(mine, 404)
    with other.db.session() as s:
        for table in ("track_support", "proposals_review"):
            assert s.scalar(text(f"SELECT count(*) FROM {table} WHERE user_id = :n"), {"n": me}) == 0
        assert s.scalar(text("SELECT count(*) FROM proposals_proposal WHERE author_id = :n"), {"n": me}) == 0
