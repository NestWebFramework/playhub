"""The bell: the answers, the names and the evenings of all the modules on one page, only what this member may read now, in one
number asked with the messages'; what one looked at is no longer new. And the pages it leads through: a member's from the forum's."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from conftest import THREE, Browser, make, seeded
from nest_chat import service as chat
from nest_forum import service as forum
from nest_meetings import service as meetings
from sqlalchemy import text
from test_site import words


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("bell"), NEST_PLAYHUB__FORUM__POSTS_PER_MINUTE="99", **THREE))


@pytest.fixture(scope="module")
def three(app):
    """Ana plays Voievodate, Barbu too, Costea Principate; and each one's number."""
    out = [Browser(app).player("a", "Ana"), Browser(app).player("b", "Barbu"), Browser(app).player("c", "Costea", "principate")]
    for b in out:
        b.id = b.me()
    return out


def last(b):
    with b.db.session() as s:
        return s.scalar(text("SELECT max(id) FROM chat_message"))


def say(b, body, room="taverna", **more):
    assert b.post(f"/discutii/{room}", body=body, **more).headers["location"].startswith(f"/discutii/{room}")
    return last(b)


def asked(b):
    return b.get("/mesaje/unread", accept="application/json").json()


def rows(b, at="/clopotel/"):
    """(what a row says, its address, whether it is new)."""
    found = re.findall(r'(?s)<li><a class="(note[^"]*)" href="([^"]+)">(.*?)</a></li>', b.get(at).text)
    return [(words(said).strip(), href.replace("&amp;", "&"), " fresh" in classes) for classes, href, said in found]


def test_an_empty_bell_says_what_it_is_for(three):
    page = three[2].get("/clopotel/")
    assert "Nimic nou deocamdată" in page.text and rows(three[2]) == [] and page.headers["cache-control"] == "no-store"
    assert "Nothing new for now" in three[2].get("/en/clopotel/").text
    assert asked(three[2]) == {"unread": 0, "bell": 0}


def test_a_visitor_has_none(app):
    guest = Browser(app)
    assert guest.get("/clopotel/", 303).headers["location"].startswith("/intra/")
    assert guest.c.get("/mesaje/unread", headers={"accept": "application/json"}).status_code in (303, 401)
    assert "/clopotel/" not in guest.get("/").text


def test_what_every_module_tells_stands_in_one_list_and_is_new_once(three):
    ana, barbu, costea = three
    first = say(ana, "Cine vine la moară?")
    second = say(barbu, "Vin eu, spre seară", reply_to=first)
    topic, _post = forum.start_topic(ana.db, forum.board(ana.db, "istoria-noastra"), ana.id, "Moara veche", "<p>vorbe</p>")
    ana.post(f"/forum/t/{topic.id}/follow", on="1")
    assert barbu.post(f"/forum/t/{topic.id}/reply", body="Mai este și azi.").status_code in (200, 303)
    assert barbu.post("/mesaje/with/" + str(ana.id), body="numai pentru tine").status_code == 303
    now = datetime.now(UTC).replace(tzinfo=None)
    n = meetings.make(ana.db, "members", {"ro": "Seara de povești"}, {}, starts=now + timedelta(minutes=5), minutes=60)
    ana.post(f"/intalniri/{n}/come", on="1")
    with ana.db.session() as s, s.begin():  # (the hour has come)
        s.execute(text("UPDATE meetings_meeting SET starts_at = :t"), {"t": now - timedelta(seconds=5)})
    told = asked(ana)
    assert told["unread"] == 1 and told["bell"] >= 3
    assert re.search(rf'href="/clopotel/"[^>]*>.*?<b>{told["bell"]}</b>', ana.get("/").text, re.S)  # the same number on the page
    found = rows(ana)
    assert sum(new for _said, _href, new in found) == told["bell"]
    by_module = {word: next((x for x in found if word in x[1]), None) for word in ("/discutii/taverna", "/forum/", "/intalniri/")}
    assert all(by_module.values()), found
    assert "Barbu" in by_module["/discutii/taverna"][0] and "Vin eu, spre seară" in by_module["/discutii/taverna"][0] and str(second) in by_module["/discutii/taverna"][1]
    assert "Barbu" in by_module["/forum/"][0] and "Moara veche" in by_module["/forum/"][0]
    assert "Seara de povești" in by_module["/intalniri/"][0]
    for _said, href, _new in found:  # each leads to what it tells of
        r = ana.c.get(href, headers={"accept": "text/html"}, follow_redirects=True)
        assert r.status_code == 200, href
    assert f'id="m-{second}"' in ana.get(by_module["/discutii/taverna"][1].partition("#")[0]).text
    # looked at once: the same rows, none new
    assert asked(ana) == {"unread": 1, "bell": 0} and [x[:2] for x in rows(ana)] == [(said.removeprefix("Nou: "), href) for said, href, _new in found] and not any(x[2] for x in rows(ana))
    assert "numai pentru tine" not in ana.get("/clopotel/").text  # the private messages have a place of their own
    assert rows(costea) == []


def test_the_newest_first(three):
    ana, barbu, _ = three
    for body in ("întâi", "apoi", "la urmă"):
        say(barbu, body, reply_to=say(ana, f"zic {body}"))
    found = [said for said, href, _new in rows(ana) if "/discutii/" in href]
    assert ["la urmă" in found[0], "apoi" in found[1], "întâi" in found[2]] == [True] * 3, found


def test_got_ready_by_the_browser_it_was_not_looked_at(three):
    ana, barbu, _ = three
    ana.get("/clopotel/")
    say(barbu, "încă una", reply_to=say(ana, "vorba mea"))
    ana.get("/clopotel/", **{"sec-purpose": "prefetch;prerender"})
    assert asked(ana)["bell"] == 1
    ana.get("/clopotel/")
    assert asked(ana)["bell"] == 0


def test_reactions_ring_nothing_and_stand_in_a_quiet_line(three):
    ana, barbu, costea = three
    line = say(ana, "Am terminat acoperișul")
    ana.get("/clopotel/")
    for b in (barbu, costea):
        assert b.post(f"/discutii/taverna/m/{line}", do="sign", sign="like", on="1").status_code == 303
    assert asked(ana)["bell"] == 0
    soft = re.search(r'(?s)<a class="note[^"]* soft".*?</a>', ana.get("/clopotel/").text)[0]
    assert "2 reacții" in words(soft) and "fresh" not in soft and "Barbu" not in soft


def test_only_what_one_may_read_and_of_nobody_blocked(three):
    ana, barbu, costea = three
    line = say(barbu, "zidul cetății", "voievodate")
    say(ana, "taina cetății", "voievodate", reply_to=line)
    assert "taina cetății" in str(rows(barbu))
    with ana.db.session() as s, s.begin():  # told to one who plays another game: by a room they may not read
        s.execute(text("INSERT INTO hub_notice (user_id, message_id, kind, at) VALUES (:u, :m, 'answer', :t)"), {"u": costea.id, "m": last(ana), "t": datetime.now(UTC).replace(tzinfo=None).isoformat(" ")})
    assert asked(costea)["bell"] == 0 and "cetății" not in costea.get("/clopotel/").text
    assert barbu.post(f"/membri/{ana.id}/blocheaza").status_code == 303
    assert "taina cetății" not in barbu.get("/clopotel/").text and "Ana" not in str(rows(barbu))
    chat.block(ana.db, barbu.id, f"u{ana.id}", False)


def test_the_number_is_asked_once_in_a_request(three, monkeypatch):
    ana, real, told = three[0], three[0].nest.gather, []
    monkeypatch.setattr(ana.nest, "gather", lambda name, *a, **k: (told.append(name), real(name, *a, **k))[1])
    ana.get("/")
    assert told.count("bell.count") == 1


def test_the_forums_page_of_a_member_leads_to_the_one_of_all_places(three, app):
    ana, barbu, _ = three
    assert barbu.get(f"/forum/u/{ana.id}", 302).headers["location"] == f"/membri/{ana.id}/"
    assert barbu.get(f"/en/forum/u/{ana.id}", 302).headers["location"] == f"/en/membri/{ana.id}/"
    guest = Browser(app)
    assert guest.c.get(f"/forum/u/{ana.id}", headers={"accept": "text/html"}).status_code == 404
    assert barbu.c.get("/forum/u/999999", headers={"accept": "text/html"}).status_code == 404
