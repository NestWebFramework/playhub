"""A person's page and the small card: only what is written there and chosen, and only as far as this reader may read; whether
one is shown as being here; the newcomer's first words. (The names are invented.)"""

import re

import pytest
from conftest import Browser, make, seeded
from fastapi import Request
from fastapi.responses import HTMLResponse
from nest_chat import service as chat
from nest_forum import service as forum
from sqlalchemy import text
from test_site import words

from nest import render

FREE = chat.Limits(per_minute=10**6)


def say(b, room, name, body, *, at=None):
    number = b.me()
    m = chat.say(b.db, f"hub.{room}", f"u{number}", name, body, user_id=number, limits=FREE)
    if at is not None:
        with b.db.session() as s, s.begin():
            s.execute(text("UPDATE chat_message SET created_at = :t WHERE id = :i"), {"t": at, "i": m["id"]})
    return m["id"]


@pytest.fixture(scope="module")
def people(tmp_path_factory):
    app = seeded(make(tmp_path_factory.mktemp("people")))
    out = {n: Browser(app).player(i, n) for i, n in enumerate(("Voica", "Toader", "Ilinca"), 2)}
    say(out["Voica"], "taverna", "Voica", "Eu aduc vinul :)")
    say(out["Voica"], "voievodate", "Voica", "Ne-am întors de la târg.")
    t, _p = forum.start_topic(app.state.nest.bindings.get("nest.db"), forum.board(out["Voica"].db, "istoria-noastra"), out["Voica"].me(), "De unde vine jupân?", "O întrebare veche.")
    forum.reply(out["Voica"].db, t.id, out["Voica"].me(), "> Toader (/forum/p/1):\n> cuvintele altuia\n\nȘi răspunsul meu.")
    return out


def page(b, who, status=200, **headers):
    return b.get(f"/membri/{who.me()}/", status, **headers).text


def test_a_page_says_only_what_is_written_here_and_by_day(people):
    seen = page(people["Toader"], people["Voica"])
    said = words(seen)
    assert "Și răspunsul meu." in said and "cuvintele altuia" not in said
    assert "Eu aduc vinul 🙂" not in said and "O întrebare veche." in said and "Ne-am întors de la târg." in said  # the three latest
    assert "De unde vine jupân?" in said and re.search(r"aici din \w+ 20\d\d", said) and "Mesaj privat" in said
    body = seen.split("<main", 1)[1].split("</main>")[0]
    assert not re.search(r"\d\d:\d\d", body) and "@" not in body and "datetime" not in body
    assert "joacă" not in said  # chosen by nobody yet
    people["Voica"].post("/eu/semne", joc="voievodate")
    assert "joacă Voievodate" in words(page(people["Toader"], people["Voica"]))
    english = words(people["Toader"].get(f"/en/membri/{people['Voica'].me()}/").text)
    assert "plays Voievodate" in english and "Wrote of late" in english


def test_the_latest_words_are_those_this_reader_may_read(people, tmp_path):
    app = seeded(make(tmp_path, NEST_PLAYHUB__VOUCH__KEYS=f"voievodate-alfa={'k' * 40}, principate={'k' * 40}",
                      NEST_PLAYHUB__VOUCH__VOUCH_FROM="voievodate-alfa | Voievodate | https://v.example/ask | on; principate | Principate | https://p.example/ask | on"))
    voica, player, other = Browser(app).player(2, "Voica"), Browser(app).player(3, "Toader"), Browser(app).player(4, "Costin", world="principate")
    say(voica, "taverna", "Voica", "Pentru toți.")
    say(voica, "voievodate", "Voica", "Numai pentru jucători.")
    say(voica, "cancelaria", "Voica", "Numai pentru echipă.")
    assert "Numai pentru jucători." in page(player, voica) and "echipă." not in page(player, voica)
    told = page(other, voica)
    assert "Pentru toți." in told and "Numai pentru" not in told
    assert "Numai pentru" not in page(other, voica, **{"x-nest-embed": "card"})


def test_nobody_is_there_for_a_visitor_and_the_same_is_said_of_one_who_never_was(people):
    visitor, me = people["Voica"].another(), people["Ilinca"]
    assert "Voica" not in page(visitor, people["Voica"], 404)
    for n in (987654, 10**12):
        assert "987654" not in words(me.get(f"/membri/{n}/", 404).text)
    never = words(me.get("/membri/987654/", 404).text)
    with me.db.session() as s, s.begin():  # closed; without a name
        s.execute(text("INSERT INTO auth_user (name, roles, active, created_at) VALUES ('Închis', '', false, '2026-12-01'), ('', '', true, '2026-12-01')"))
        ids = s.execute(text("SELECT id FROM auth_user WHERE name IN ('Închis', '')")).scalars().all()
    assert len(ids) >= 2 and all(words(me.get(f"/membri/{i}/", 404).text) == never for i in ids)
    assert visitor.post(f"/membri/{me.me()}/blocheaza").status_code == 404


def test_blocking_from_the_page_and_nothing_tells_the_other(people):
    ilinca, toader = people["Ilinca"], people["Toader"]
    say(toader, "taverna", "Toader", "Ultimul cuvânt.")
    ask = page(ilinca, toader)
    assert "Nu mai vezi ce scrie Toader, nici în camere, nici la clopoțel. Toader nu îți mai poate scrie în privat și nu află nimic." in words(ask)
    before = page(toader, ilinca)
    r = ilinca.post(f"/membri/{toader.me()}/blocheaza")
    assert r.status_code == 303 and r.headers["location"] == "/discutii/blocked" and "Toader" in ilinca.get("/discutii/blocked").text
    never = ilinca.get("/membri/987654/", 404).text
    assert words(page(ilinca, toader, 404)) == words(never) and "Ultimul cuvânt" not in ilinca.get("/").text
    strip = lambda t: re.sub(r'(csrf[^>]*|nonce="[^"]*")', "", t.split("<main", 1)[1])  # noqa: E731
    assert strip(page(toader, ilinca)) == strip(before)  # the other sees the page as before
    nest = ilinca.nest
    assert nest.gather("people.blocked", ilinca.me()) and toader.me() in set().union(*nest.gather("people.blocked", ilinca.me()))
    both = {"i": ilinca.me(), "o": toader.me()}
    with ilinca.db.session() as s:  # and in the private messages
        assert s.scalar(text("SELECT count(*) FROM messages_block WHERE user_id = :i AND blocked_id = :o"), both) == 1
    ilinca.post("/discutii/blocked", who=toader.me())
    page(ilinca, toader)
    assert ilinca.post(f"/membri/{ilinca.me()}/blocheaza").status_code == 404  # not oneself


def test_a_member_s_page_wears_their_icon(people):
    seen = page(people["Toader"], people["Voica"])
    band, face = seen.split('class="shirt"')[1].split("</svg>")[0], seen.split('class="named">')[1].split("</svg>")[0]
    assert re.search(r' d="([^"]+)"', band)[1] == re.search(r' d="([^"]+)"', face)[1]
    assert re.search(r'fill="(#[0-9a-f]{6})"', band)[1] == re.search(r'fill="(#[0-9a-f]{6})"', face)[1] and " style=" not in seen


def test_the_small_card_is_the_same_page_shorter(people):
    card = page(people["Toader"], people["Voica"], **{"x-nest-embed": "card"})
    assert "<html" not in card and card.count("<li>") == 2 and "Vezi pagina" in card and "Blochează: Voica" in card and "place.css" in card
    whole = page(people["Toader"], people["Voica"])
    assert "pcard" not in whole and "<style" not in card and " style=" not in card + whole
    mine = page(people["Voica"], people["Voica"])
    assert "Așa îți văd ceilalți pagina." in words(mine) and "Blochează" not in mine and "Mesaj privat" not in mine
    assert people["Voica"].nest.lookup("people.page", 7) == "/membri/7/"


def test_being_shown_here_is_one_s_own_choice_kept_told_and_forgotten(people, monkeypatch):
    b = people["Ilinca"]
    nest, me = b.nest, b.me()
    told = []
    nest._lookups.setdefault("people.unseen_changed", []).append(("test", told.append))
    # offered only where the rooms ask for it, for else one would be named there all the same
    if not nest.answered("hub.here"):
        assert 'name="arata"' not in b.get("/eu").text
        monkeypatch.setitem(nest._lookups, "hub.here", [("test", lambda room: ())])
    export = lambda: next(x for x in nest.gather("account.export", me) if "shown_when_here" in x)  # noqa: E731
    assert re.search(r'name="arata" value="da" checked', b.get("/eu").text) and nest.lookup("people.unseen", me) is None and export()["shown_when_here"]
    assert b.post("/eu/vazut").status_code == 303
    assert nest.lookup("people.unseen", me) is True and not export()["shown_when_here"] and 'value="da" checked' not in b.get("/eu").text
    b.post("/eu/vazut", arata="da")
    assert nest.lookup("people.unseen", me) is None and told == [{"user_id": me, "unseen": True}, {"user_id": me, "unseen": False}]
    b.post("/eu/vazut")
    nest.gather("account.forget", me, strict=True)
    with b.db.session() as s:
        assert s.scalar(text("SELECT count(*) FROM playhub_unseen")) == 0


def test_two_accounts_made_one_keep_the_more_private_choice(people):
    db = people["Voica"].db
    joined = lambda s, old, new: people["Voica"].nest.gather("account.join", {"s": s, "old": old, "new": new, "name": "Voica"}, strict=True)  # noqa: E731
    for old_hides, new_hides in ((True, False), (False, True), (True, True), (False, False)):
        with db.session() as s, s.begin():
            for number, hides in ((9970, old_hides), (9971, new_hides)):
                if hides:
                    s.execute(text("INSERT INTO playhub_unseen (user_id) VALUES (:i)"), {"i": number})
            joined(s, 9970, 9971)
            s.flush()
            left = s.execute(text("SELECT user_id FROM playhub_unseen")).scalars().all()
            assert left == ([9971] if old_hides or new_hides else []), (old_hides, new_hides)
            s.execute(text("DELETE FROM playhub_unseen"))


def test_a_newcomer_is_offered_a_beginning_until_they_say_something(people):
    app = people["Voica"].app
    b, old = Browser(app).player(9, "Neagu & <b>"), Browser(app).player(8, "Vechi")
    with b.db.session() as s:
        me, other = (s.scalar(text("SELECT id FROM auth_user WHERE name = :n"), {"n": n}) for n in ("Neagu & <b>", "Vechi"))

    def look(request: Request, room: str = "taverna"):  # as a room's page has it
        return render(request, "playhub-site/_welcome.html", room={"slug": room}, headers={"x-start": app.state.nest.module_state["playhub-site"]["shown"](request).start})

    app.router.add_api_route("/proba", look, response_class=HTMLResponse)
    app.router.routes.insert(0, app.router.routes.pop())
    said = b.get("/proba")
    assert said.headers["x-start"] == "/discutii/taverna" and "Bine ai venit, Neagu &amp; &lt;b&gt;" in said.text and "<b>" not in said.text
    links = re.findall(r'href="([^"]+)"[^>]*>([^<]+)</a>', said.text)
    assert [w.split("! ")[-1].split(", ")[-1] for _h, w in links] == ["Eu de unde încep?", "sunt Neagu &amp; &lt;b&gt;", "Am o întrebare"]
    assert "sunt Neagu &amp; &lt;b&gt;" in b.get(links[1][0]).text and "pleacă abia când apeși Trimite" in words(said.text)
    with b.db.session() as s:  # it only fills the box
        assert not s.scalar(text("SELECT count(*) FROM chat_message WHERE user_id = :i"), {"i": me})
    visitor = b.another().get("/proba")
    assert not b.get("/proba?room=anunturi").text.strip() and not visitor.text.strip() and visitor.headers["x-start"] == "/discutii/taverna"
    chat.say(b.db, "hub.taverna", f"u{me}", "Neagu", "Bună seara", user_id=me, limits=FREE)
    assert not b.get("/proba").text.strip()
    assert "Bine ai venit, Vechi" in old.get("/proba").text
    with b.db.session() as s, s.begin():
        s.execute(text("UPDATE auth_user SET created_at = '2026-01-01 00:00:00' WHERE id = :i"), {"i": other})
    assert not old.get("/proba").text.strip()


def test_the_step_of_the_name_has_its_two_sentences_ready(people):
    nest = people["Voica"].nest
    source = nest.templates.get_template("playhub-site/_name.html")
    assert {"lead", "end"} <= set(vars(source.make_module({"_": lambda s, **_k: s})))
