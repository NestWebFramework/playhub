"""A member's home: who wrote, the talk by the fire, the next meeting, the question of the week, the forum, the games. A
visitor's is as it was. (The names are invented.)"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from conftest import Browser, make, seeded
from nest_chat import service as chat
from nest_forum import community
from nest_forum import service as forum
from nest_hub import keeping
from nest_meetings import service as meetings
from sqlalchemy import event, text
from test_people import say
from test_site import words

NOW = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
ago = lambda **k: NOW - timedelta(**k)  # noqa: E731


@pytest.fixture
def three(tmp_path):
    app = seeded(make(tmp_path))
    return [Browser(app).player(n, name) for n, name in enumerate(("Ilinca", "Toader", "Voica"), 2)]


def main(b, address="/"):
    return b.get(address).text.split("<main", 1)[1].split("</main>")[0]


def test_a_visitor_s_home_is_the_one_there_was(three):
    say(three[1], "taverna", "Toader", "Numai între noi.")
    home = three[0].another().get("/").text
    assert "place.css" not in home and "Jocuri din istoria noastră" in home and "Toader" not in home and 'class="hello"' not in home


def test_the_forum_says_so_while_no_topic_is_public(three):
    page = main(three[0].another(), "/forum/")
    assert "Se discută acum" in page and "Încă nu există subiecte." in page and "/forum/recent" not in page


def test_an_empty_house_is_warm_and_counts_nothing(three):
    said = words(main(three[0]))
    assert "Jocurile" in said and "Joacă" in said
    assert "Ilinca" in said and "E liniște deocamdată." in said and "Focul e aprins" in said and "Intră și tu" in said
    assert not re.search(r"(?<![\d.])0(?![\d.])", said.split("Ce e nou")[0]) and "%" not in said


def test_who_wrote_leads_to_the_word_itself_and_a_blocked_one_is_nowhere(three):
    ilinca, toader, voica = three
    first = say(toader, "taverna", "Toader", "Cine mai are sare?")
    last = say(voica, "voievodate", "Voica", "Eu nu.")
    home = main(ilinca)
    folk = home.split('class="folk')[1].split("</ul>")[0]
    assert folk.index("Voica") < folk.index("Toader") and f"#m-{first}" in folk and f"#m-{last}" in folk and "Ilinca" not in folk
    assert "Voievodate" in folk and "Taverna" in folk and "Au scris azi" in words(home)
    assert "Toader așteaptă un răspuns." in words(home) and "Răspunde" in words(home)
    t, _p = forum.start_topic(toader.db, forum.board(toader.db, "istoria-noastra"), toader.me(), "Un plug greu", "Cât de greu?")
    assert "Toader a început subiectul" in words(main(ilinca))
    ilinca.post(f"/membri/{toader.me()}/blocheaza")
    assert "Toader" not in main(ilinca) and "Un plug greu" not in main(ilinca) and "sare" not in main(ilinca) and "Voica" in main(ilinca)


def test_a_topic_whose_writer_is_gone_stands_without_a_name(three):
    ilinca, toader, _voica = three
    t, _p = forum.start_topic(toader.db, forum.board(toader.db, "istoria-noastra"), toader.me(), "Un plug greu", "Cât de greu?")
    with ilinca.db.session() as s, s.begin():
        s.execute(text("UPDATE forum_topic SET last_author_id = 0 WHERE id = :i"), {"i": t.id})
        s.execute(text("UPDATE forum_post SET author_id = 0 WHERE topic_id = :i"), {"i": t.id})
    said = words(main(ilinca))
    assert "Un plug greu azi · Istoria noastră" in said and "Toader a" not in said


def test_an_answer_that_was_hidden_is_nobody_s(three):
    """The topic's row still has its writer as the last one: the home says who began it, or who wrote the last answer one can read."""
    ilinca, toader, voica = three
    db = ilinca.db
    t, _p = forum.start_topic(db, forum.board(db, "istoria-noastra"), voica.me(), "Un plug greu", "Cât de greu?")
    first = forum.reply(db, t.id, toader.me(), "Cât un bou.")
    assert "Toader a răspuns" in words(main(ilinca))
    forum.hide_post(db, first.id, True)
    said = words(main(ilinca))
    assert "Voica a început subiectul" in said and "Toader" not in said
    forum.reply(db, t.id, ilinca.me(), "Cât doi.")
    second = forum.reply(db, t.id, toader.me(), "Ba cât trei.")
    forum.hide_post(db, second.id, True)
    said = words(main(ilinca))
    assert "Ai răspuns" in said and "Toader" not in said


def test_one_whose_account_was_closed_has_the_name_the_rooms_say(three):
    ilinca, toader, voica = three
    asked = say(voica, "taverna", "Voica", "Cine mai are sare?")
    chat.say(toader.db, "hub.taverna", f"u{toader.me()}", "Toader", "Eu.", user_id=toader.me(), reply_to=asked, limits=chat.Limits(replies=True))
    with ilinca.db.session() as s, s.begin():
        s.execute(text("UPDATE auth_user SET name = 'Nume Nou', active = :no WHERE name = 'Voica'"), {"no": False})
    home, room = main(ilinca), ilinca.get("/discutii/taverna").text
    assert "Voica" not in room and "Nume Nou" in room
    assert "Voica" not in home and home.count("Nume Nou") >= 2 and "/membri/4/" not in home  # (the line and the quote)


def test_one_who_wrote_is_one_and_the_hour_is_not_mistaken(three):
    ilinca, toader, voica = three
    quiet = words(main(ilinca))
    assert "Lasă tu o vorbă: cine vine o găsește." in quiet and "bună seara: cine" not in quiet
    assert "Prima vorbă poate fi a ta." in quiet and "primul" not in quiet.split("Pe forum")[0]
    m = say(toader, "taverna", "Toader", "Pe mâine.")
    assert "A scris azi:" in words(main(ilinca)) and "They wrote" not in words(main(ilinca, "/en/")) and "Wrote today:" in words(main(ilinca, "/en/"))
    with toader.db.session() as s, s.begin():
        s.execute(text("UPDATE chat_message SET created_at = :t WHERE id = :i"), {"t": ago(days=6), "i": m})
    assert "Cine a scris ultima dată:" in words(main(ilinca))
    say(voica, "taverna", "Voica", "Pe curând.", at=ago(days=5))
    assert "Ultimii care au scris:" in words(main(ilinca))


def test_the_talk_wears_the_look_of_taverna(three):
    """The same tokens as the room (playhub.css): each line and each quote says whose colour it has, and the head is in the bubble."""
    ilinca, toader, voica = three
    asked = say(voica, "taverna", "Voica", "Cine mai are sare?")
    chat.say(toader.db, "hub.taverna", f"u{toader.me()}", "Toader", "Eu.", user_id=toader.me(), reply_to=asked, limits=chat.Limits(replies=True))
    home = main(ilinca)
    fire = home.split('class="in by-fire on-ground"')[1].split("</section>")[0]
    inks = [re.search(r'<rect[^>]*fill="(#[0-9a-f]{6})"', li)[1] for li in fire.split("<li")[1:]]
    assert re.findall(r'<li[^>]* data-ink="(#[0-9a-f]{6})"', fire) == inks
    assert re.search(r'class="quoted"[^>]* data-ink="([^"]+)"', fire)[1] == inks[0]
    assert re.search(r'<a class="line"[^>]*><span class="who">', fire) and "<style" not in home and " style=" not in home


def test_quiet_days_say_who_was_last_and_when(three):
    ilinca, toader, _voica = three
    say(toader, "taverna", "Toader", "Pe mâine.", at=ago(days=6))
    said = words(main(ilinca))
    assert "Cine a scris ultima dată:" in said and "Ultima vorbă:" in said and "așteaptă" not in said and "Pe mâine." in said


def test_only_the_rooms_one_may_read(three):
    ilinca, _toader, voica = three
    say(voica, "cancelaria", "Voica", "Vorbă de echipă?")
    home = main(ilinca)
    assert "Voica" not in home and "echipă" not in home and "Cancelaria" not in home


def test_who_is_by_the_fire_but_never_one_who_hides(three):
    ilinca, toader, voica = three
    for b in three:
        b.get("/discutii/taverna")
    assert "2 la vorbă acum" in words(main(ilinca)) and "Voica" in here(ilinca)
    assert 'action="/eu/vazut"' in voica.get("/eu").text
    voica.post("/eu/vazut")
    assert "Toader e aici acum" in words(main(ilinca)) and "Voica" not in main(ilinca)
    voica.get("/discutii/taverna")  # nor does a page opened after it tell of her; the others' lists neither
    assert "Voica" not in here(ilinca) and "Toader" in here(ilinca) and "Voica" not in main(ilinca)
    voica.post("/eu/vazut", arata="da")
    voica.get("/discutii/taverna")
    assert "Voica" in here(ilinca)
    ilinca.post(f"/membri/{toader.me()}/blocheaza")
    assert "Toader" not in here(ilinca) and "Voica e aici acum" in words(main(ilinca))


def here(b):
    """Those a room lists as being in it."""
    return b.get("/discutii/taverna").text.partition('class="hub-here')[2].partition("</aside>")[0]


def test_the_question_of_the_week_shows_its_answers_once_one_has_answered(three):
    ilinca, toader, _voica = three
    db = ilinca.db
    t, _p = forum.start_topic(db, forum.board(db, "istoria-noastra"), toader.me(), "Iarna", "Ce pregătiți?")
    community.open_poll(db, t.id, "Ce pregătești întâi pentru iarnă?", ["Lemne", "Carne"], datetime.now(UTC).replace(tzinfo=None) + timedelta(days=5))
    home = main(ilinca)
    assert "Întrebarea săptămânii" in home and "<progress" not in home and "Răspunsul tău poate fi primul." in words(home)
    option = re.search(r'name="option" value="(\d+)"', home)[1]
    back = re.search(r'name="back" value="([^"]+)"', main(ilinca, "/en/"))[1]
    assert back == "/en/#intrebare" and 'id="intrebare"' in home  # and one comes back to it, not to the top of the page
    assert ilinca.post(f"/forum/t/{t.id}/vote", option=option, back="/#intrebare").headers["location"] == "/#intrebare"
    home = main(ilinca)
    assert "<progress" in home and "1 răspuns până acum" in words(home) and "%" not in home


def test_the_next_meeting_stands_there_when_somebody_answers_for_it(three):
    ilinca = three[0]
    assert "Următoarea întâlnire" not in main(ilinca)
    n = meetings.make(ilinca.db, "members", {"ro": "Seară în Tavernă", "en": "An evening at the inn"}, starts=NOW + timedelta(days=3), minutes=60, place="/discutii/taverna")
    home = main(ilinca)
    assert "Următoarea întâlnire" in home and "Seară în Tavernă" in home and "Vin și eu" in home and "Următoarea" not in three[0].another().get("/").text
    r = three[1].post(f"/intalniri/{n}/come", on="1", next="/")
    assert (r.status_code, r.headers["location"]) == (303, f"/#meet-{n}") or r.headers["location"] == "/"
    assert "Va veni: Toader" in words(main(ilinca)) and "Vii și tu" in main(three[1])
    assert "The next meeting" in main(ilinca, "/en/") and "An evening at the inn" in main(ilinca, "/en/")


def counted(app, ask):
    n = []
    engine = app.state.nest.bindings.get("nest.db").engine()
    mark = lambda *_a: n.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", mark)
    try:
        assert ask().status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", mark)
    return len(n)


def test_no_more_questions_for_two_thousand_messages_in_thirty_rooms(three):
    ilinca, toader, voica = three
    db, nest = ilinca.db, ilinca.nest
    spaces = [s.key for s in keeping.spaces(nest)]
    made = [keeping.make(nest, spaces[n % 2], {"ro": f"Camera {n}", "en": f"Room {n}"}).slug for n in range(30 - sum(len(s.rooms) for s in keeping.spaces(nest)))]
    rooms = [r.slug for s in keeping.spaces(nest) for r in s.rooms]
    assert made and len(rooms) >= 30

    def fill(n):
        with db.session() as s, s.begin():
            for i in range(n):
                who, name = ((toader.me_, "Toader"), (voica.me_, "Voica"))[i % 2]
                s.execute(text("INSERT INTO chat_message (room, speaker, name, user_id, body, created_at, hidden, version, first) VALUES (:r, :s, :n, :u, :b, :t, false, 0, false)"),
                          {"r": f"hub.{rooms[i % len(rooms)]}", "s": f"u{who}", "n": name, "u": who, "b": f"vorba {i}", "t": ago(minutes=n - i)})  # fmt: skip

    toader.me_, voica.me_ = toader.me(), voica.me()
    asks = {"home": lambda: ilinca.c.get("/"), "person": lambda: ilinca.c.get(f"/membri/{toader.me_}/"), "visitor": lambda: ilinca.another().c.get("/")}
    fill(200)
    [ask() for ask in asks.values()]
    few = {k: counted(ilinca.app, ask) for k, ask in asks.items()}
    fill(1800)
    many = {k: counted(ilinca.app, ask) for k, ask in asks.items()}
    print("queries", few, many)
    assert many == few and many["home"] <= 60 and many["person"] <= 60
