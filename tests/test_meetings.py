"""The evenings: who sees one, who makes one and for whom, the next one on the home page, the panel's page of them. And what the
team reads beside its reports: the first words nobody answered, the words as they were reported, the line pinned in a room."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from conftest import THREE, Browser, make, seeded
from nest_meetings import service as meetings
from sqlalchemy import text
from test_site import words
from test_team import BUSY

PANEL = "/admin/playhub-team"
DAY = (datetime.now(UTC) + timedelta(days=3)).strftime("%Y-%m-%d")
FORM = {"title_ro": "Seara poveștilor", "title_en": "Story night", "words_ro": "Vino cu o poveste.", "day": DAY, "hour": "20:00", "minutes": "60"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("meetings"), **BUSY, **THREE))


@pytest.fixture(scope="module")
def people(app):
    out = {
        "ana": Browser(app).player("a", "Ana"),
        "costea": Browser(app).player("c", "Costea", "principate"),
        "keeper": Browser(app).player("k", "Vlaicu"),
        "of the game": Browser(app).player("g", "Neagoe"),
        "moderator": Browser(app).player("m", "Stoica"),
    }
    for b in out.values():
        b.id = b.me()
    out["keeper"].helps("keeper"), out["of the game"].helps("keeper", "game:voievodate"), out["moderator"].helps("moderator", "game:voievodate")
    return out


def code(b, address):
    return b.c.get(address, headers={"accept": "text/html"}).status_code


def offered(b):
    page = b.get("/intalniri/new").text
    choice = re.search(r'(?s)<select name="audience".*?</select>', page)
    return re.findall(r'<option value="([^"]+)"', choice[0]) if choice else re.findall(r'<input type="hidden" name="audience" value="([^"]+)"', page)


def test_each_makes_them_for_the_parts_they_look_after(people):
    assert offered(people["keeper"]) == ["members", "voievodate", "principate", "republici"]
    assert offered(people["of the game"]) == ["voievodate"]
    for one in ("ana", "costea", "moderator"):
        assert code(people[one], "/intalniri/new") == 404 and "/intalniri/new" not in people[one].get("/intalniri/").text
    refused = people["of the game"].post("/intalniri/new", audience="members", **FORM)
    assert refused.status_code == 400 and "Seara poveștilor" not in people["ana"].get("/intalniri/").text


def test_a_games_evening_is_its_players_alone(app, people):
    made = people["of the game"].post("/intalniri/new", audience="voievodate", **FORM)
    assert made.status_code == 303, words(made.text)[-500:]
    its = made.headers["location"]
    assert "Seara poveștilor" in people["ana"].get(its).text and "Seara poveștilor" in people["ana"].get("/intalniri/").text
    assert "Story night" in people["ana"].get("/en" + its).text
    for b in (people["costea"], Browser(app)):
        assert code(b, its) == 404 and "Seara poveștilor" not in b.get("/intalniri/").text and "Seara poveștilor" not in b.get("/").text
        assert b.post(f"{its}/come", on="1").status_code in (303, 401, 404)
    assert meetings.comers(app.state.nest.bindings.get("nest.db"), [int(its.rsplit("/", 1)[1])]).get(int(its.rsplit("/", 1)[1]), []) == []
    # its keeper and PlayHub's change it; a moderator, a member and another game's do not
    assert code(people["of the game"], its + "/edit") == code(people["keeper"], its + "/edit") == 200
    assert {code(people[x], its + "/edit") for x in ("moderator", "ana", "costea")} == {404}
    people["game's"] = its


def test_who_comes_is_said_to_the_members_with_a_way_to_each(people):
    its, ana = people["game's"], people["ana"]
    assert ana.post(f"{its}/come", on="1").headers["location"].startswith(its)
    page = ana.get(its).text
    assert "Vii și tu" in words(page)
    seen = people["moderator"].get(its).text
    assert f'href="/membri/{ana.id}/"' in seen and "Ana" in seen
    assert ana.post(f"{its}/come", on="0").status_code == 303
    assert "Vii și tu" not in words(ana.get(its).text) and f"/membri/{ana.id}/" not in people["moderator"].get(its).text.partition("<main")[2]


def test_the_panels_page_of_them_and_calling_one_off(people):
    its = people["game's"]
    for one in ("keeper", "of the game"):
        page = people[one].get(f"{PANEL}/intalniri").text
        assert its in page and "Întâlniri" in re.search(r'(?s)<nav class="admin-nav".*?</nav>', page)[0]
    assert code(people["moderator"], f"{PANEL}/intalniri") == 404
    assert people["ana"].post(f"{its}/cancel", on="1").status_code == 404
    assert people["of the game"].post(f"{its}/cancel", on="1").status_code == 303
    said = words(people["ana"].get(its).text)
    assert "nu se mai ține" in said.lower() or "anulat" in said.lower(), said[-600:]
    assert "Seara poveștilor" not in people["ana"].get("/").text  # the home tells of the next that is held
    history = words(people["keeper"].get(f"{PANEL}/istoric").text)
    assert "Neagoe" in history and "Seara poveștilor" in history


# --- the reports and the first words ----------------------------------------------------------------------


def last(b):
    with b.db.session() as s:
        return s.scalar(text("SELECT max(id) FROM chat_message"))


def test_a_message_corrected_is_judged_by_the_words_that_were_reported(people):
    ana, judge = people["ana"], people["moderator"]
    ana.post("/discutii/voievodate", body="vorba dintâi, urâtă")
    n = last(ana)
    assert people["of the game"].post(f"/discutii/voievodate/m/{n}", do="report", why="Jignire").status_code in (200, 303)
    page = judge.get(f"{PANEL}/sesizari/room/{n}").text
    seen = re.search(r'name="wording" value="([^"]*)"', page)[1]
    assert ana.post(f"/discutii/voievodate/m/{n}", do="edit", body="vorba îndreptată").status_code == 303
    # decided on a page opened before the correction: read again first
    r = judge.post(f"{PANEL}/sesizari/room/{n}", what="hide", why="regula 1", wording=seen)
    assert r.status_code == 409 and "corectat" in words(r.text)
    page = words(judge.get(f"{PANEL}/sesizari/room/{n}").text)
    assert "vorba dintâi, urâtă" in page and "vorba îndreptată" in page
    assert "vorba dintâi" not in ana.get("/discutii/voievodate").text  # the first wording is shown to nobody else
    seen = re.search(r'name="wording" value="([^"]*)"', judge.get(f"{PANEL}/sesizari/room/{n}").text)[1]
    assert judge.post(f"{PANEL}/sesizari/room/{n}", what="hide", why="regula 1", wording=seen).status_code == 303
    assert "vorba îndreptată" not in ana.get("/discutii/voievodate").text


def test_one_deleted_by_its_writer_still_waits_to_be_judged(people):
    costea, judge = people["costea"], people["keeper"]
    costea.post("/discutii/taverna", body="vorbă ștearsă la timp")
    n = last(costea)
    assert people["ana"].post(f"/discutii/taverna/m/{n}", do="report", why="Jignire").status_code in (200, 303)
    assert costea.post(f"/discutii/taverna/m/{n}", do="delete").status_code == 303
    assert "vorbă ștearsă" not in people["ana"].get("/discutii/taverna").text
    page = words(judge.get(f"{PANEL}/sesizari/room/{n}").text)
    assert "vorbă ștearsă la timp" in page and "șters" in page
    assert judge.post(f"{PANEL}/sesizari/room/{n}", what="nothing").status_code == 303
    assert "vorbă ștearsă" not in judge.get(f"{PANEL}/").text


def test_the_first_words_nobody_answered_stand_beside_the_reports(app, people):
    new = Browser(app).player("n", "Noulina")
    new.post("/discutii/voievodate", body="Bună seara, sunt nouă aici")
    n = last(new)
    for judge in ("keeper", "of the game", "moderator"):
        page = people[judge].get(f"{PANEL}/").text
        assert "Primele vorbe fără răspuns" in page and "sunt nouă aici" in page and re.search(rf"/discutii/voievodate\?[^\"]*{n}", page)
    people["ana"].post("/discutii/voievodate", body="Bine ai venit!", reply_to=str(n))
    assert "sunt nouă aici" not in people["keeper"].get(f"{PANEL}/").text


# --- the line pinned in a room ------------------------------------------------------------------------------


def test_a_line_pinned_in_a_room_by_whoever_keeps_it(people):
    fixed = f"{PANEL}/camere/voievodate/fixat"
    line = {"pinned_ro": "Diseară la opt, șezătoare", "pinned_en": "Tonight at eight", "pinned_to": "/intalniri/"}
    assert people["moderator"].post(fixed, **line).status_code == 404 and people["ana"].post(fixed, **line).status_code == 404
    assert people["of the game"].post(f"{PANEL}/camere/taverna/fixat", **line).status_code == 404
    r = people["of the game"].post(fixed, **{**line, "pinned_to": "https://alt.example/"})
    assert r.status_code == 400 and "Diseară la opt" in r.text and "Diseară la opt" not in people["ana"].get("/discutii/voievodate").text
    assert people["of the game"].post(fixed, **line).status_code == 303
    assert "Diseară la opt, șezătoare" in people["ana"].get("/discutii/voievodate").text and "Tonight at eight" in people["ana"].get("/en/discutii/voievodate").text
    assert "Diseară la opt" in people["of the game"].get(f"{PANEL}/camere").text
    assert people["of the game"].post(fixed, off="1").status_code == 303
    assert "Diseară la opt" not in people["ana"].get("/discutii/voievodate").text
    history = words(people["keeper"].get(f"{PANEL}/istoric").text)
    assert history.count("Neagoe") >= 3
