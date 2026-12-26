"""One who made two accounts, one from each game, makes them one: every place of PlayHub goes on with the one kept."""

import re

import pytest
from conftest import KEY, Browser, make, seeded
from nest_auth import AuditEntry, unjoined
from nest_auth.permissions import grant
from nest_chat import service as chat
from nest_forum import moderation
from nest_vouch import notes, service
from sqlalchemy import select, text


@pytest.fixture
def two(tmp_path):
    return seeded(make(tmp_path / "ws", NEST_PLAYHUB__VOUCH__KEYS=f"voievodate-alfa={KEY}, principate={KEY}",
                       NEST_PLAYHUB__VOUCH__VOUCH_FROM="voievodate-alfa | Voievodate | https://a.example/ask | on | the Alfa world; "
                                                       "principate | Principate | https://p.example/ask | on"))  # fmt: skip


@pytest.fixture
def pair(two):
    """The Vulturul of Voievodate and the Corbul of Principate, in two browsers."""
    return Browser(two).player("a", "Vulturul"), Browser(two).player("b", "Corbul", world="principate")


def words(html):
    return re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", html, flags=re.S))


def back(b, world="principate", number="b"):
    state = b.post("/intra/join", site=world, next="/eu").headers["location"].split("state=")[1]
    return b.c.get(f"/intra/back?t={notes.make(KEY, iss=world, aud='playhub', sub=number * 43, state=state)}")


def sure(b, **more):
    word = re.search(r'name="word" value="([^"]+)"', b.get("/intra/join/sure").text)[1]
    return b.post("/intra/join/sure", word=word, **{"answer": "yes", "both": "yes", **more})


def accounts(b):
    with b.db.session() as s:
        return s.scalar(text("SELECT count(*) FROM auth_user"))


def test_every_module_moves_its_part(two):
    """One added to PlayHub that keeps something of a member's and does not answer account.join takes the page away."""
    nest = two.state.nest
    assert unjoined(nest) == []
    assert {"auth", "chat", "hub", "forum", "vouch", "playhub-site"} - set(nest.answering("account.join")) == {"auth"}


def test_two_accounts_one_name(pair):
    v, c = pair
    for b, said in ((v, "Zboară sus"), (c, "Zboară jos")):
        assert b.post("/discutii/taverna", body=said).status_code in (200, 303)
        b.post("/eu/semne", joc=["voievodate", "principate"])
    topic = c.post("/forum/principate-propuneri/new", title="O gară", body="La Ploiești").headers["location"]
    assert "Mai am un cont aici" in v.get("/eu").text
    page = v.get("/intra/join").text
    assert "Ești în contul Vulturul" in words(page) and 'class="is-principate"' in page and 'class="is-voievodate"' in page
    assert back(v).headers["location"] == "/intra/join/sure"
    asked = words(v.get("/intra/join/sure").text)
    assert "Unim Corbul și Vulturul într-un singur cont?" in asked and "Cu contul tău din Principate, aici ești Corbul" in asked
    assert "numele Corbul timp de 180 de zile" in asked and "Make Corbul and Vulturul one account?" in v.get("/en/intra/join/sure").text
    assert "bifează căsuța" in sure(v, both="").text and accounts(v) == 2
    done = sure(v)
    assert done.status_code == 303 and done.headers["location"] == "/eu" and accounts(v) == 1
    c.get("/eu", 303)  # signed out there
    eu = words(v.get("/eu").text)
    assert "Voievodate" in eu and "Principate" in eu and len(service.identities(v.db, v.me())) == 2
    room, there = v.get("/discutii/taverna").text, v.get(topic).text
    assert "Zboară sus" in room and "Zboară jos" in room and "Corbul" not in room
    assert "Vulturul" in there and "Corbul" not in there
    # what was chosen to be shown beside the name that is gone is not shown beside this one
    me = v.me()
    with v.db.session() as s:
        assert [tuple(r) for r in s.execute(text("SELECT user_id, game FROM playhub_mark"))] == [(me, "voievodate")]
        row = s.scalar(select(AuditEntry).where(AuditEntry.action == "auth.join"))
        assert "Corbul" not in str(vars(row)) and "Vulturul" not in str(vars(row))
    # either game opens it, and nobody passes for the one gone
    assert "Vulturul" in v.another().player("b", "", world="principate").get("/eu").text
    with pytest.raises(AssertionError, match="(?i)nume"):
        v.another().player("d", "CORBUL")


@pytest.mark.parametrize("which", [0, 1])
def test_kept_from_writing_it_is_no_way_around(pair, which):
    v, _c = pair
    who = [v.me(), pair[1].me()][which]
    chat.mute(v.db, who, 24)
    moderation.mute(v.db, who, 24, None, scope="game:voievodate")
    assert back(v).status_code == 303 and sure(v).status_code == 303
    assert "te-a oprit din scris" in words(v.get("/eu").text) and chat.muted_until(v.db, v.me())
    assert v.post("/discutii/taverna", body="Tot eu").status_code in (400, 403)
    assert moderation.muted_until(v.db, v.me(), "game:voievodate")


@pytest.mark.parametrize("which", [0, 1])
def test_a_games_team_is_not_joined(pair, which):
    v = pair[0]
    assert back(v).status_code == 303
    grant(v.db, pair[which].me(), "moderator", "game:principate")
    r = sure(v)
    assert r.status_code == 403 and "doar echipa le poate uni" in r.text and accounts(v) == 2


def test_the_very_same_account(pair):
    r = back(pair[0], "voievodate-alfa", "a")
    assert r.status_code == 409 and "chiar contul în care ești" in r.text and "Nu s-a schimbat nimic" in r.text
