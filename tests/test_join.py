"""One who made two accounts, one from each game, makes them one: every place of PlayHub goes on with the one kept."""

import re

import pytest
from conftest import KEY, Browser, make, problem, propose, seeded, topic_of
from nest_auth import AuditEntry, entrust, unjoined
from nest_auth.permissions import held_by
from nest_chat import service as chat
from nest_forum import moderation
from nest_track import service as track
from nest_vouch import notes, service
from sqlalchemy import select, text


@pytest.fixture
def two(tmp_path):
    return seeded(make(tmp_path / "ws", NEST_PLAYHUB__VOUCH__KEYS=f"voievodate-alfa={KEY}, principate={KEY}",
                       NEST_PLAYHUB__VOUCH__VOUCH_FROM="voievodate-alfa | Voievodate | https://a.example/ask | on | the Alfa world; "
                                                       "principate | Principate | https://p.example/ask | on",
                       NEST_PLAYHUB__VOUCH__ROLES_FROM="voievodate-alfa | game:voievodate | moderator; principate | game:principate | moderator"))  # fmt: skip


@pytest.fixture
def pair(two):
    """The Vulturul of Voievodate and the Corbul of Principate, in two browsers."""
    return Browser(two).player("a", "Vulturul"), Browser(two).player("b", "Corbul", world="principate")


def words(html):
    return re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", html, flags=re.S))


def back(b, world="principate", number="b", role=""):
    state = b.post("/intra/join", site=world, next="/eu").headers["location"].split("state=")[1]
    return b.c.get(f"/intra/back?t={notes.make(KEY, iss=world, aud='playhub', sub=number * 43, state=state, role=role)}")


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
    assert {"auth", "avatars", "chat", "hub", "forum", "messages", "vouch", "track", "proposals", "playhub-site", "playhub-issues"} - set(nest.answering("account.join")) == {"auth"}


def test_two_accounts_one_name(pair):
    v, c = pair
    for b, said in ((v, "Zboară sus"), (c, "Zboară jos")):
        assert b.post("/discutii/taverna", body=said).status_code in (200, 303)
        b.post("/eu/semne", joc=["voievodate", "principate"])
    topic = propose(c, "O gară", "La Ploiești", "principate")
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


def test_the_private_messages_go_on(pair):
    v, c = pair
    m, rau = v.another().player("m", "Mierla"), v.another().player("r", "Raul", world="principate")
    ids = {b: b.me() for b in (v, c, m, rau)}
    c.post("/mesaje/settings", who="nobody")
    v.post("/mesaje/settings", who="anyone")
    for one, other, body in ((v, m, "De la Vulturul"), (m, v, "Bună, Vulturule"), (rau, v, "Bună și ție")):
        assert one.post(f"/mesaje/with/{ids[other]}", body=body).status_code == 303
    m.post("/mesaje/settings", who="anyone")
    assert c.post(f"/mesaje/with/{ids[m]}", body="De la Corbul").status_code == 303
    assert c.post(f"/mesaje/with/{ids[v]}", body="De la mine mie").status_code == 303
    c.post("/mesaje/block", user=ids[rau])
    assert back(v).status_code == 303
    assert "Dacă și-au scris între ele în privat, conversația aceea se șterge." in words(v.get("/intra/join/sure").text)
    assert sure(v).status_code == 303
    talk = words(m.get(f"/mesaje/with/{ids[v]}").text)
    assert "De la Vulturul" in talk and "De la Corbul" in talk and "Corbul" not in words(m.get("/mesaje/").text).replace("De la Corbul", "")
    listed = v.get("/mesaje/").text
    assert listed.count("talk-row") == 2 and "De la mine mie" not in listed
    # the one blocked by the account that is gone is blocked, there and in the rooms, and nobody new may write
    assert "Raul" in v.get("/mesaje/settings").text and f"u{ids[rau]}" in chat.blocked(v.db, ids[v])
    assert rau.post(f"/mesaje/with/{ids[v]}", body="Mai ești?").status_code == 400
    assert v.another().player("n", "Nour").post(f"/mesaje/with/{ids[v]}", body="Salut").status_code == 400
    assert m.post(f"/mesaje/with/{ids[v]}", body="Tot aici").status_code == 303


def test_the_proposals_and_the_problems_go_on(two, pair):
    """One person has one word on each thing, whichever of the two accounts gave it; the ideas are the kept one's."""
    v, c = pair
    m, team = v.another().player("m", "Mierla"), v.another().team()

    def number(page):
        return int(page.rstrip("/").rsplit("/", 1)[1])

    # one said by both, one by the other account alone (which had that game's too, once), one by nobody
    ours = problem(two, (1, "Câinele nu latră", "Tace."), (2, "Trenul nu oprește", "Trece."), (3, "Poarta nu se închide", "Rămâne deschisă."))
    with v.db.session() as s, s.begin():
        s.execute(text("UPDATE playhub_issues_problem SET step = 'fixed', fixed_in = '0.2'"))
    assert v.post(ours[0] + "si-eu", on="1").status_code == 303 and v.post(ours[0] + "din-nou", on="1").status_code == 303
    gone = c.me()
    for page in ours[:2]:
        track.support(c.db, "issues", number(page), gone)
        with c.db.session() as s, s.begin():
            s.execute(text("INSERT INTO playhub_issues_again (problem_id, user_id, version, at) VALUES (:p, :u, '0.2', '2026-12-26 12:00:00')"), {"p": number(page), "u": gone})
    hers, idea = propose(c, "O barcă pe Prut", game="principate"), propose(m, "Felinare la port", game="principate")
    for b, page in ((v, hers), (m, hers), (v, idea), (c, idea)):
        assert b.post(page + "support", on="1").status_code == 303
    assert c.post(f"/forum/t/{topic_of(c, idea)}/follow", on="1").status_code == 303
    assert team.post(idea + "step", step="seen").status_code == 303
    counted = track.supporters(v.db, "proposals", [number(hers), number(idea)])[0]
    assert counted == {number(hers): 2, number(idea): 2}
    assert back(v).status_code == 303 and sure(v).status_code == 303 and accounts(v) == 3
    page = words(v.get(hers).text)
    assert "Idee de la Vulturul" in page and "Corbul" not in page and "Susții" not in page  # nobody supports their own
    page = words(v.get(idea).text)
    assert "✓ Susții · 1" in page and "O urmărești" in page
    assert track.supporters(v.db, "proposals", [number(hers), number(idea)])[0] == {number(hers): 1, number(idea): 1}
    for page in ours[:2]:
        said = words(v.get(page).text)
        assert "O pățești și tu · 1" in said and "Ai spus că ți se întâmplă din nou" in said
        assert "Un membru spune că i se" in words(team.get(page).text)
    assert "Pățesc și eu" in words(v.get(ours[2]).text)


def test_an_invitation_into_the_team_waits_for_the_account_that_stays(two, pair):
    v, c = pair
    people = two.state.nest.module_state["playhub-team"]["people"]
    people.call(c.me(), {("keeper", "")}, 0, 7)
    assert back(v).status_code == 303 and sure(v).status_code == 303
    assert people.invitation(v.me()).held == "keeper" and "Ești chemat în echipă" in v.get("/eu").text


def test_a_letter_signed_goes_on_with_the_account(two, pair):
    from nest_contact import service as letters

    v, c = pair
    letters.add(v.db, name="Corbul", email="", topic="playhub", about="", body="o scrisoare", address="", allowed_topics=["playhub"], max_length=500,
                max_links=3, per_hour=9, user_id=c.me())  # fmt: skip
    assert back(v).status_code == 303 and sure(v).status_code == 303
    assert [m.name for m in letters.written_by(v.db, v.me())] == ["Vulturul"]


@pytest.mark.parametrize("which", [0, 1])
def test_a_keeper_of_playhub_is_not_joined(pair, which):
    v = pair[0]
    assert back(v).status_code == 303
    entrust(v.nest, v.db, pair[which].me(), {("keeper", "")})
    r = sure(v)
    assert r.status_code == 403 and "doar echipa le poate uni" in r.text and accounts(v) == 2


def test_a_role_from_a_game_does_not_keep_two_accounts_apart(pair):
    """It goes as they are made one, and is told again when they come in from that game."""
    v, c = pair
    c.helps("moderator", "game:principate")
    r = back(v)  # a session of the game too weak to tell the role shows nobody's helper: a stolen key's too
    assert r.status_code == 403 and "Principate nu ne-a spus acum ce rol are" in words(r.text) and accounts(v) == 2
    c.get("/admin/")
    assert back(v, role="moderator").status_code == 303 and sure(v).status_code == 303 and accounts(v) == 1
    assert held_by(v.db, v.me()) == set()
    v.get("/admin/", 404)
    v.player("b", "", world="principate", role="moderator")
    assert held_by(v.db, v.me()) == {("moderator", "game:principate")} and v.step().get("/admin/")


def test_a_helper_joins_accounts_only_with_the_panel_open(pair):
    v, c = pair
    v.helps("moderator", "game:voievodate")
    there = v.another().player("a", "")  # in by the game alone, on another device
    for r in (there.get("/intra/join"), there.post("/intra/join", site="principate")):
        assert "Deschide întâi panoul pe acest aparat" in words(r.text)
    assert "Alege jocul" in v.get("/intra/join").text


@pytest.mark.parametrize("bad", ["Corbul", "CORBUL.", "Corbúl", "C0rbul", "Cor-bul", "Vultúrul", "Vulturul\u200b", "Vu\u2223turul", "Vultur\u05e1l"])
def test_two_persons_never_have_one_name(pair, bad):
    """Neither the name kept nor the one left, however it is written."""
    v = pair[0]
    assert back(v).status_code == 303 and sure(v).status_code == 303
    with pytest.raises(AssertionError, match="(?i)nume"):
        v.another().player("d", bad)
    assert v.post("/intra/name", name="Corbul").status_code == 303  # (its owner may go back to it)


def test_the_very_same_account(pair):
    r = back(pair[0], "voievodate-alfa", "a")
    assert r.status_code == 409 and "chiar contul în care ești" in r.text and "Nu s-a schimbat nimic" in r.text
