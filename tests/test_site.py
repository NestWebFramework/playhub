"""PlayHub's pages: what a visitor and a player see, coming in with a game's account, and what one can delete."""

import json
import re
import socket
import threading
import time
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta

import pytest
from conftest import KEY, Browser, make, propose, seeded, tables, topic_of
from nest_auth import icons_beside
from nest_auth.sessions import create_user
from nest_chat import service as chat
from nest_chat.models import ChatMessage, ChatReport
from nest_vouch import notes, service
from paths import APPLICATION
from sqlalchemy import inspect, select, text, update

PAGES = ["/", "/jocuri/", "/jocuri/voievodate/", "/jocuri/voievodate/noutati/", "/jocuri/principate/", "/jocuri/principate/noutati/",
         "/jocuri/republici/", "/jocuri/republici/noutati/", "/noutati/", "/noutati/s-a-deschis-playhub/", "/regulile-casei/",
         "/confidentialitate/", "/scrie-ne/", "/discutii/", "/discutii/anunturi", "/forum/", "/jocuri/voievodate/forum/", "/jocuri/principate/forum/", "/forum/istoria-noastra/", "/forum/voievodate-ghiduri/",
         "/intra/", "/cont/login"]  # fmt: skip
MEMBERS = ["/discutii/taverna", "/discutii/voievodate", "/discutii/principate", "/forum/firul-povestii/", "/jocuri/voievodate/propuneri/", "/jocuri/principate/propuneri/board",
           "/jocuri/voievodate/probleme/", "/forum/voievodate-caut-jucatori/", "/forum/voievodate-intrebari/"]  # fmt: skip


def words(html):
    return re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", html, flags=re.S))


@pytest.mark.parametrize("page", PAGES)
def test_every_page_in_both_languages(site, page):
    ro, en = site.get(page), site.get("/en" + page)
    assert '<html lang="ro">' in ro.text and '<html lang="en">' in en.text
    assert "style-src 'self'" in ro.headers["content-security-policy"]
    # nothing from another site: no picture, font, style or script
    assert not re.findall(r'(?:src|srcset|action)="https?://', ro.text)
    assert not re.findall(r'<link rel="(?:stylesheet|preload|icon)"[^>]*href="https?://', ro.text)
    assert " style=" not in ro.text  # (the policy refuses them)


def test_the_pages_say_where_they_are_and_nothing_is_left_in_english(site):
    for page in PAGES:
        said = words(site.get(page).text)
        for english in (
            "Come in",
            "In the works",
            "The world",
            "Skip to",
            "House rules",
            "Your page",
            "Nothing yet",
            "today",
            "repl",
        ):
            assert english not in said, (page, english)
    assert "Alfa" in site.get("/").text and "Principate" in site.get("/en/").text


def test_a_visitor_reads_and_is_sent_to_the_games_to_come_in(site):
    home = site.get("/").text
    assert 'href="/intra/"' in home and "/cont/login" not in home
    rooms = site.get("/discutii/").text
    assert "Anunțuri" in rooms and "/discutii/taverna" not in rooms
    for page in MEMBERS:  # what a visitor may not see is as a page that never was, but for the way in
        gone = site.get(page, 404).text
        assert f'href="/intra/?next={page}"' in gone
        assert words(gone) == words(site.get("/discutii/nu-exista" if "discutii" in page else "/forum/nu-exista/", 404).text)
    for board in ("voievodate-probleme", "nu-exista"):  # asked to come in before anything is said of it
        assert site.get(f"/forum/{board}/new", 303).headers["location"].startswith("/intra/?next=")
    assert site.get("/eu", 303).headers["location"].startswith("/intra/?next=")
    assert site.get("/admin/", 303).headers["location"].startswith("/cont/login")  # the team's own door
    ways = site.get("/intra/?next=/eu").text
    assert (
        'href="/intra/start/voievodate-alfa?next=/eu"' in ways
        and "start/principate" not in ways
        and "start/republici" not in ways
    )
    assert site.get("/cont/register", site.c.get("/cont/register").status_code).status_code in (403, 404)


def test_the_texts_are_the_approved_ones(site):
    for page, ro, en in (
        ("/regulile-casei/", "Crimele trecutului nu se laudă și nu se neagă.", "neither praised nor denied"),
        ("/confidentialitate/", "alegând „Datele mele”", "choosing “My data”"),
    ):
        said, english = site.get(page).text, site.get("/en" + page).text
        assert ro in words(said) and 'class="draft"' not in said and 'href="/scrie-ne/' in said
        assert en in words(english) and 'class="draft"' not in english and 'href="/en/scrie-ne/' in english


def test_a_page_nobody_changed_follows_its_file_and_one_changed_in_the_panel_never_does(tmp_path):
    """An upgrade brings a page's new words; what was written in the admin panel stays, even after its author is gone."""
    from nest_content import service as content

    site = Browser(seeded(make(tmp_path)))
    note, rules, privacy = tmp_path / "playhub-site.json", "/regulile-casei/", "/confidentialitate/"

    def older(path, body, *, ours):  # as an older version put it there (its print noted), or as somebody wrote it since
        import hashlib

        e = content.entry_by_path(site.db, path)
        with site.db.session() as s, s.begin():
            s.execute(text("UPDATE content_entry SET body = :b WHERE id = :i"), {"b": body, "i": e.id})
        if ours:
            note.write_text(json.dumps([*json.loads(note.read_text()), f"pagina:{path.strip('/')}:{hashlib.sha256(body.encode()).hexdigest()[:16]}"]))
        return e.id

    older(rules, "<p>Un text mai vechi.</p>", ours=True)
    number = older(privacy, "<p>Scris în panou.</p>", ours=False)
    seeded(site.app)
    assert "Crimele trecutului" in site.get(rules).text and "Un text mai vechi" not in site.get(rules).text
    assert "Scris în panou" in site.get(privacy).text
    # a site of before the prints were noted: whose name is on it says
    create_user(site.db, "redactor@example.ro", "correct horse battery")
    note.write_text(json.dumps([d for d in json.loads(note.read_text()) if not d.startswith("pagina:")]))
    with site.db.session() as s, s.begin():
        s.execute(text("UPDATE content_entry SET author_id = (SELECT max(id) FROM auth_user) WHERE id = :i"), {"i": number})
    seeded(site.app)
    assert "Scris în panou" in site.get(privacy).text
    with site.db.session() as s, s.begin():
        s.execute(text("UPDATE content_entry SET author_id = NULL WHERE id = :i"), {"i": number})
    seeded(site.app)
    assert "un singur lucru" in site.get(privacy).text and "ce rol ai acolo" in site.get(privacy).text


def test_who_answers_is_said_at_the_end_of_the_privacy_page(app, tmp_path):
    said = words(Browser(app).get("/confidentialitate/").text)
    assert "De PlayHub răspunde: Echipa PlayHub . Ne poți scrie prin pagina Scrie-ne ." in said
    assert "answers for PlayHub: The PlayHub team ." in words(Browser(app).get("/en/confidentialitate/").text)
    assert "răspunde:" not in Browser(app).get("/regulile-casei/").text
    panel = words(Browser(app).team("panou@example.ro", "Panou").get("/admin/").text)
    assert "nu ajunge pe niciun e-mail: PlayHub, Voievodate" in panel and "Cine răspunde de PlayHub" not in panel
    nobody = Browser(seeded(make(tmp_path / "a", NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE=" ")))
    assert "răspunde:" not in nobody.get("/confidentialitate/").text  # nothing false: not said
    assert "setarea „Cine răspunde de PlayHub” e goală" in words(nobody.team().get("/admin/").text)
    all_said = Browser(seeded(make(
        tmp_path / "b", NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE="Asociația <b>X", NEST_PLAYHUB__CONTACT__FORWARD_TO="a@example.org",
        NEST_SMTP_URL="smtp://mail.example.org", NEST_MAIL_FROM="PlayHub <b@example.org>")))  # fmt: skip
    assert "răspunde: Asociația &lt;b&gt;X ." in words(all_said.get("/confidentialitate/").text)
    assert "o copie ajunge" in words(all_said.get("/scrie-ne/").text) and "example.org" not in all_said.get("/scrie-ne/").text
    assert "Mai e de completat" not in all_said.team().get("/admin/").text


def write(b, body, at="/scrie-ne/", **data):
    """A message by the form (the wait before it may be sent, passed; the browser's work, done)."""
    from nest_contact import check
    from nest_contact import service as letters

    page = b.get(at).text
    stamp = letters.stamp(b.nest.secret, time.time() - 60)
    bits = int(re.search(r'data-bits="(\d+)"', page)[1])
    work = next(str(n) for n in range(10**8) if check.worked(stamp, str(n), bits))
    return b.post(at, body=body, stamp=stamp, **{"topic": "playhub", "work": work, **data})


def test_the_form_to_write_to_us(site):
    page = site.get("/scrie-ne/").text
    assert re.findall(r'type="radio" name="topic" value="([^"]+)"', page) == [
        "playhub", "voievodate", "principate", "republici", "datele-mele", "ajut"]  # fmt: skip
    said = words(page)
    for word in ("Despre ce e vorba?", "Datele mele", "Vreau să ajut", "Fără ea citim mesajul, dar nu îți putem răspunde", "180 de zile"):
        assert word in said, word
    assert "numele meu" not in said and "o copie" not in said  # a visitor has none here; no mail is set
    assert 'value="datele-mele" checked' in site.get("/scrie-ne/?topic=datele-mele").text
    assert "I want to help" in words(site.get("/en/scrie-ne/").text) and 'href="/scrie-ne/"' in site.get("/").text
    sent = write(site, "Ce știți despre mine?", topic="datele-mele", email="cineva@example.ro")
    assert sent.status_code == 303 and "mesajul a ajuns" in site.get(sent.headers["location"]).text
    again = write(site, "scurt")
    assert again.status_code == 400 and "Scrie puțin mai mult" in again.text and ">scurt</textarea>" in again.text


def test_without_scripts_a_question_any_player_answers(tmp_path):
    """Each question in both languages, answered as people write it."""
    from nest_contact import check
    from nest_contact import service as letters

    settings = (app := seeded(make(tmp_path))).state.nest.module_state["contact"]["settings"]
    assert settings.get("check") is True and settings.get("mail_most_a_day") == 20 and check.problems(settings) == []
    among = dict(check.questions(settings.get("check_questions")))
    said = {"Marea Unire": ("1918", "1 Decembrie 1918", "in 1918", "în anul 1918."), "„cel Mare”": ("ştefan", "Stefan cel Mare", "Stephen the Great"),
            "în 1600": ("mihai viteazul", "MIHAI VITEAZU", "Michael the Brave"), "în 1859": ("cuza", "Al. I. Cuza", "Alexandru Ioan Cuza", "domnitorul Cuza")}  # fmt: skip
    assert len(among) == len(said)
    for part, answers in said.items():
        ((question, right),) = [(q, a) for q, a in among.items() if part in q]
        assert all(check.plain(a) in right for a in answers), question
        english = app.state.nest.catalogs.translator("en").gettext(question)
        assert english != question and "=" not in english
    one = Browser(app)
    page = one.get("/scrie-ne/").text
    asked = re.search(r"scrie un om: <strong>([^<]*)", page)[1]
    r = write(one, "Nu merge butonul din pagina jocului.", work="", answer="nu știu")
    assert r.status_code == 400 and "Nu acesta e răspunsul" in r.text and ">Nu merge butonul din pagina jocului.</textarea>" in r.text and asked in among
    stamp = letters.stamp(app.state.nest.secret, time.time() - 60)
    right = min(check.asked(app.state.nest.secret, stamp, list(among.items()))[1])
    assert one.post("/scrie-ne/", topic="playhub", body="Nu merge butonul din pagina jocului.", stamp=stamp, answer=right).status_code == 303
    assert "Which prince" in (en := one.get("/en/scrie-ne/").text) or "In what year" in en


def test_who_is_kept_from_writing_writes_to_us_and_each_team_reads_its_own(tmp_path):
    from nest_contact import service as letters

    app = seeded(make(tmp_path, NEST_PLAYHUB__CONTACT__PER_HOUR="20"))
    one = Browser(app).player("k", "Oprita")
    me = one.me()
    chat.mute(one.db, me, 24)
    assert "Crezi că s-a greșit? Scrie-ne" in words(one.get("/eu").text)
    assert "Trimite și numele meu de aici: Oprita" in words(one.get("/scrie-ne/").text)
    assert write(one, "O vorbă fără nume.", topic="voievodate").status_code == 303
    assert write(one, "Cred că s-a greșit.", at="/en/scrie-ne/", sign="1").headers["location"] == "/en/scrie-ne/?trimis=1"
    write(one, "Ce știți despre mine?", topic="datele-mele", sign="1")
    write(one, "Despre gări.", topic="principate")
    kept = {m.topic: m for m in letters.listing(one.db)}
    assert {t: (m.name, m.user_id) for t, m in kept.items()} == {
        "voievodate": ("", None), "playhub": ("Oprita", me), "datele-mele": ("Oprita", me), "principate": ("", None)}  # fmt: skip

    def reads(b):
        return {t for t, m in kept.items() if b.c.get(f"/admin/contact/{m.id}").status_code == 200}

    matrix = app.state.nest.module_state["auth"]["matrix"]
    matrix.set(one.db, "moderator", "contact.manage", True, None)
    keeper = Browser(app).player("g", "Pârcălabul")
    assert reads(keeper) == set()
    keeper.helps("moderator", "game:voievodate")
    assert reads(keeper) == {"voievodate"} and reads(Browser(app).team()) == set(kept)

    assert one.post("/eu/scrise", sure="da").status_code == 303  # what one signed goes with all one wrote
    assert {m.topic for m in letters.listing(one.db, status="")} == {"voievodate", "principate"}


def test_a_player_comes_in_with_a_game_and_talks(app):
    one = Browser(app).player("a", "Vulturul", next="/discutii/taverna")
    assert one.landed == "/discutii/taverna"
    assert one.post("/discutii/taverna", body="Bună <b>seara</b>!").status_code in (200, 303)
    assert "Bună &lt;b&gt;seara&lt;/b&gt;!" in one.get("/discutii/taverna").text
    assert "seara" in one.get("/").text and "seara" not in Browser(app).get("/").text  # a visitor may not read there
    # the announcements are the team's
    assert one.post("/discutii/anunturi", body="Eu!").status_code in (403, 404)
    boss = Browser(app).team()
    assert boss.post("/discutii/anunturi", body="Lumea s-a deschis.").status_code in (200, 303)
    assert "Lumea s-a deschis." in Browser(app).get("/").text
    # the same number again is the same account, and a name is one's own
    assert "Vulturul" in one.another().player("a", "Altul").get("/eu").text
    with pytest.raises(AssertionError, match="(?i)nume"):
        one.another().player("b", "vulturul")
    with pytest.raises(AssertionError, match="(?i)nume"):
        one.another().player("c", "Echipa PlayHub")


def test_a_note_is_good_once_here_and_signed(app):
    b = Browser(app)
    begun = b.get("/intra/start/voievodate-alfa", 303).headers["location"]
    assert begun.startswith("https://alfa.voievodate.ro/playhub/ask?to=playhub&state=")
    state = begun.split("state=")[1]
    for key, more in (("x" * 40, {}), (KEY, {"aud": "club"}), (KEY, {"iss": "principate"}), (KEY, {"state": "s" * 43})):
        note = notes.make(key, **{"iss": "voievodate-alfa", "aud": "playhub", "sub": "z" * 43, "state": state, **more})
        assert b.c.get(f"/intra/back?t={note}").status_code == 403
    b.get("/intra/start/principate", b.c.get("/intra/start/principate").status_code)
    assert b.c.get("/intra/start/principate").status_code in (403, 404)  # in the works


def test_the_ways_back_stay_on_the_site(app):
    for bad in ("https://rau.example/", "//rau.example", "/\\rau.example"):
        assert "rau.example" not in Browser(app).player("d", "Cocorul", next=bad).landed


def test_everything_i_wrote_deleted(app):
    one, two = Browser(app).player("f", "Graurul"), Browser(app).player("g", "Pițigoiul")
    one.post("/discutii/taverna", body="cuvinte de sters")
    alone = propose(one, "Subiect singur", "singur")
    shared = propose(one, "Subiect cu oaspeți", "al meu")
    assert two.post(f"/forum/t/{topic_of(two, shared)}/reply", body="al meu, al doilea").status_code in (200, 303)
    # not without the tick, not without the form's own token
    assert one.post("/eu/scrise").status_code == 400 and "cuvinte de sters" in one.get("/discutii/taverna").text
    assert one.c.post("/eu/scrise", data={"sure": "da"}).status_code == 403
    assert one.post("/eu/scrise", sure="da").status_code == 303
    assert "cuvinte de sters" not in two.get("/discutii/taverna").text
    one.get(alone, 404)
    left = two.get(shared, two.c.get(shared).status_code)
    if left.status_code in (301, 303):
        left = two.get(left.headers["location"])
    assert "al doilea" in left.text and "Subiect cu oaspeți" not in left.text and "Graurul" not in left.text
    assert "Graurul" in one.get("/eu").text  # still in


def test_the_account_deleted_leaves_nothing(app):
    one = Browser(app).player("h", "Mierla")
    one.post("/discutii/taverna", body="urma mierlei")
    number = one.me()
    assert one.post("/eu/cont").status_code == 400
    gone = one.post("/eu/cont", sure="da")
    assert gone.status_code == 303 and gone.headers["location"] == "/"
    one.get("/eu", 303)
    with one.db.session() as s:
        for table in tables(s):
            columns = [c["name"] for c in inspect(s.connection()).get_columns(table)]
            rows = [json.dumps([str(v) for v in r], ensure_ascii=False) for r in s.execute(text(f'SELECT * FROM "{table}"'))]
            assert not any("Mierla" in r or "urma mierlei" in r or "h" * 43 in r for r in rows), table
            if "user_id" in columns and table != "auth_audit":  # (the log keeps numbers: they mean nothing now)
                assert not s.scalar(text(f'SELECT count(*) FROM "{table}" WHERE user_id = :n'), {"n": number}), table
    # the game's account begins afresh, under another name if it likes
    assert "Sticletele" in one.another().player("h", "Sticletele").get("/eu").text


def test_one_kept_from_writing_does_not_begin_afresh(app):
    one = Browser(app).player("i", "Corbul")
    chat.mute(one.db, one.me(), 24)
    page = one.get("/eu").text
    assert "te-a oprit din scris" in page and 'action="/eu/cont"' not in page
    # the word was given in the rooms: it holds on the forum too
    assert one.post("/jocuri/voievodate/propuneri/new", title="Tot scriu", body="aici", anyway="1").status_code in (400, 403)
    assert one.post("/eu/cont", sure="da").status_code == 409 and "Corbul" in one.get("/eu").text
    assert one.post("/eu/scrise", sure="da").status_code == 303


def test_a_report_not_judged_holds_the_deleting(app):
    one, other = Browser(app).player("q", "Gaita"), Browser(app).player("r", "Mierla")
    one.post("/discutii/taverna", body="vorba semnalata")
    me = one.me()
    with one.db.session() as s:
        said = s.scalar(select(ChatMessage.id).where(ChatMessage.user_id == me))
    assert chat.report(one.db, said, other.me())
    page = one.get("/eu").text
    assert "mai are de judecat o raportare" in page and 'action="/eu/cont"' not in page and 'action="/eu/scrise"' not in page
    for way in ("/eu/cont", "/eu/scrise"):
        assert one.post(way, sure="da").status_code == 409
    assert "Gaita" in one.get("/eu").text and "vorba semnalata" in other.get("/discutii/taverna").text
    assert 'action="/eu/cont"' in other.get("/eu").text  # not the one who reported
    with one.db.session() as s, s.begin():  # nobody judged it for a month: no longer held back
        s.execute(update(ChatReport).where(ChatReport.message_id == said).values(created_at=datetime.now() - timedelta(days=32)))
    assert 'action="/eu/cont"' in one.get("/eu").text
    with one.db.session() as s, s.begin():
        s.execute(update(ChatReport).where(ChatReport.message_id == said).values(created_at=datetime.now(), resolved=True))
    assert one.post("/eu/cont", sure="da").status_code == 303


def test_a_name_given_up_is_nobody_elses(app):
    one, other = Browser(app).player("v", "Botgrosul"), Browser(app).player("w", "Scatiul")
    assert one.post("/intra/name", name="Pitulicea").status_code == 303
    assert other.post("/intra/name", name="Botgroșul").status_code == 400
    assert one.post("/intra/name", name="Botgrosul").status_code == 303  # its owner takes it back
    assert other.post("/intra/name", name="Pitulicea").status_code == 400


def test_one_kept_from_writing_does_not_take_a_game_off(tmp_path):
    two = seeded(make(tmp_path, NEST_PLAYHUB__VOUCH__KEYS=f"voievodate-alfa={KEY}, doi={KEY}", NEST_PLAYHUB__VOUCH__VOUCH_FROM=(
        "voievodate-alfa | Voievodate | https://unu.example/playhub/ask | on; doi | Doi | https://doi.example/playhub/ask | on")))
    one = Browser(two).player("m", "Cioara")
    me = one.me()
    service.link(one.db, "doi", "n" * 43, me)
    second = service.identities(one.db, me)[1].id
    chat.mute(one.db, me, 24)
    r = one.post("/intra/unlink", identity=second)
    assert r.status_code == 409 and "hotărârea unui moderator" in r.text and len(service.identities(one.db, me)) == 2
    chat.unmute(one.db, me)
    assert one.post("/intra/unlink", identity=second).status_code == 303


def test_each_has_an_icon_of_their_own_and_may_take_another(app):
    one, two = Browser(app).player("s", "Ciocârlia"), Browser(app).player("t", "Pupăza")
    icons = {b: icons_beside(app.state.nest, [n := b.me()])[n]["path"] for b in (one, two)}
    assert icons[one] != icons[two]
    for page in ("/", "/eu", "/en/eu", "/forum/", "/discutii/taverna"):  # the menu, on every page
        assert icons[one] in one.get(page).text, page
    one.post("/discutii/taverna", body="cântă ciocârlia")
    assert icons[one] in two.get("/discutii/taverna").text
    guide = one.post("/forum/voievodate-ghiduri/new", title="Cum se cântă", body="Din zori.").headers["location"]
    visitor = one.another()
    assert icons[one] in visitor.get(guide).text  # a public place: beside the name
    assert icons[one] not in visitor.get("/").text and "/semn" not in visitor.get("/").text
    visitor.get("/semn/", 303)
    assert "Alt semn</button>" in one.get("/eu").text and "Another icon</button>" in one.get("/en/eu").text
    r = one.post("/semn/another", next="/eu")
    page = one.get("/eu").text
    assert r.headers["location"] == "/eu" and "Ai alt semn." in page and icons[one] not in page
    now = icons_beside(app.state.nest, [one.me()])[one.me()]["path"]
    assert now in visitor.get(guide).text and icons[one] not in visitor.get(guide).text


def test_one_kept_from_writing_keeps_their_icon(app):
    one = Browser(app).player("u", "Gaița")
    me = one.me()
    before = icons_beside(app.state.nest, [me])
    chat.mute(one.db, me, 24, scope="game:voievodate")  # in one game's places alone
    page = one.get("/eu").text
    assert "Alt semn</button>" not in page and "cât timp ești oprit din scris" in page
    one.post("/semn/another")
    assert icons_beside(app.state.nest, [me]) == before
    chat.unmute(one.db, me, "game:voievodate")
    one.post("/semn/another")
    assert icons_beside(app.state.nest, [me]) != before


def test_nobody_is_called_as_the_team(app):
    one = Browser(app).player("o", "Codobatura")
    for bad in ("PIayhub", "\u0435\u0441\u04bb\u0456\u0440\u0430", "Team PlayHub", "Adm1n", "V0ievodate"):
        assert one.post("/intra/name", name=bad).status_code == 400, bad


def test_the_team_is_looked_after_in_the_panel(app):
    boss = Browser(app).team("a-doua@example.ro", "Portarul")
    page = boss.get("/eu").text
    assert "/admin/" in page and 'action="/eu/cont"' not in page
    assert boss.post("/eu/cont", sure="da").status_code == 403
    boss.get("/admin/")



def test_two_games_one_name(tmp_path):
    two = seeded(make(tmp_path / "ws", NEST_PLAYHUB__VOUCH__KEYS=f"voievodate-alfa={KEY}, principate={KEY}",
                      NEST_PLAYHUB__VOUCH__VOUCH_FROM="voievodate-alfa | Voievodate | https://a.example/ask | on | the Alfa world; "
                                                      "principate | Principate | https://p.example/ask | on"))  # fmt: skip

    def arrive(b, world, number, how=""):
        state = b.get(f"/intra/start/{world}{how}", 303).headers["location"].split("state=")[1]
        return b.get(f"/intra/back?t={notes.make(KEY, iss=world, aud='playhub', sub=number * 43, state=state)}", 303).headers["location"]

    Browser(two).player("a", "Vulturul")
    b = Browser(two)
    assert arrive(b, "principate", "b") == "/intra/name"
    page = b.get("/intra/name").text
    assert "Am deja un nume aici" in page and "dacă legăm Principate de acel nume" in page
    assert 'href="/intra/start/voievodate-alfa?have=1"' in page and "start/principate" not in page
    assert "I already have a name here" in b.get("/en/intra/name").text
    # one without a name in the other game either: said, and the name is still to choose
    assert arrive(b, "voievodate-alfa", "c", "?have=1") == "/intra/name?known=no"
    assert "nu are încă un nume aici" in b.get("/intra/name?known=no").text
    assert arrive(b, "voievodate-alfa", "a", "?have=1") == "/intra/have"
    question = words(b.get("/intra/have").text)
    assert "Legăm Principate de numele Vulturul?" in question and "Cu contul tău din Voievodate, aici ești Vulturul" in question
    assert "Link Principate to the name Vulturul?" in b.get("/en/intra/have").text
    assert b.c.post("/intra/have", data={"answer": "yes"}).status_code == 403
    first = icons_beside(two.state.nest, [1, 2])
    chat.mute(b.db, 1, 24)  # kept from writing: the new game is no way around it
    assert b.post("/intra/have", answer="yes").status_code == 303
    eu = words(b.get("/eu").text)
    assert "Vulturul" in eu and "te-a oprit" in eu and "Principate" in eu
    assert len(service.identities(b.db, 1)) == 2
    with b.db.session() as s:
        assert s.scalar(text("SELECT count(*) FROM auth_user")) == 1
        # the name keeps its icon; the other account's is nobody's
        assert list(s.scalars(text("SELECT user_id FROM avatars_motif WHERE user_id IS NOT NULL"))) == [1]
    assert set(first) == {1, 2} and icons_beside(two.state.nest, [1, 2]) == {1: first[1]}


def test_one_open_world_offers_no_other(app):
    b = Browser(app)
    state = b.get("/intra/start/voievodate-alfa", 303).headers["location"].split("state=")[1]
    b.get(f"/intra/back?t={notes.make(KEY, iss='voievodate-alfa', aud='playhub', sub='y' * 43, state=state)}", 303)
    page = b.get("/intra/name").text
    assert "Cum să-ți spunem?" in page and "Am deja un nume" not in page


# --- the worlds ---------------------------------------------------------------------------------


def test_a_world_is_shown_as_it_says_it_is(site, monkeypatch):
    worlds = site.nest.module_state["playhub-site"]["worlds"]
    for said, shown in ((True, "Lumea Alfa e deschisă"), (False, "nu primește acum jucători noi"), (None, "Lumea Alfa")):
        monkeypatch.setitem(worlds.open, "voievodate", said)
        assert shown in site.get("/").text and "Joacă" in site.get("/").text


@pytest.mark.parametrize(("answer", "known"), [
    ('{"worlds": [{"mode": "live", "open": true}]}', True), ('{"worlds": [{"mode": "live", "open": false}]}', False),
    ('{"worlds": [{"mode": "test", "open": true}]}', False), ("<html>", None), ("[]", None), ('{"worlds": 3}', None), ('{"worlds": ["x"]}', None)])  # fmt: skip
def test_what_a_world_answers(site, answer, known):
    with world(f"HTTP/1.0 200 OK\r\n\r\n{answer}") as (url, _asked):
        assert ask(site, url) is known


def ask(site, url):
    return type(site.nest.module_state["playhub-site"]["worlds"])._one(url)


@contextmanager
def world(answer, then=lambda line: None):
    """A world that answers so, and then does something more: (its address, what it was asked)."""
    asked = []
    with socket.create_server(("127.0.0.1", 0)) as door:

        def serve():
            with suppress(OSError):
                while True:
                    line, _ = door.accept()
                    with line, suppress(OSError):
                        asked.append(line.recv(4096))
                        line.sendall(answer.encode())
                        then(line)

        threading.Thread(target=serve, daemon=True).start()
        yield f"http://127.0.0.1:{door.getsockname()[1]}/joc/status.json", asked


def test_a_world_that_sends_elsewhere_is_not_followed(site):
    good = 'HTTP/1.0 200 OK\r\n\r\n{"worlds": [{"open": true}]}'
    with world(good) as (inside, asked), world(f"HTTP/1.0 302 Found\r\nLocation: {inside}\r\n\r\n") as (url, _):
        assert ask(site, url) is None and asked == []


@pytest.mark.parametrize("begun", ["HTTP/1.0 200 OK\r\n\r\n", "HTTP/1.0 200 OK\r\nX: "])
def test_a_world_that_dribbles_is_hung_up_on(site, monkeypatch, begun):
    monkeypatch.setitem(type(site.nest.module_state["playhub-site"]["worlds"])._one.__globals__, "WHOLE", 0.5)

    def dribble(line):
        for _ in range(100):
            line.sendall(b" ")
            time.sleep(0.1)

    began = time.monotonic()
    with world(begun, dribble) as (url, _):
        assert ask(site, url) is None and time.monotonic() - began < 3


# --- the first start ----------------------------------------------------------------------------


def test_what_the_team_takes_away_does_not_come_back(tmp_path):
    app = seeded(make(tmp_path / "ws"))
    b = Browser(app)
    b.get("/regulile-casei/")
    with b.db.session() as s, s.begin():
        s.execute(text("DELETE FROM content_entry_text"))
        s.execute(text("DELETE FROM content_entry"))
        s.execute(text("DELETE FROM forum_board"))
    again = Browser(seeded(make(tmp_path / "ws")))
    again.get("/regulile-casei/", 404)
    again.get("/")
    again.get("/forum/")


def test_the_guides_pages_are_cards(app):
    one = Browser(app).player("j", "Cinteza")
    one.post("/discutii/voievodate", body="https://alfa.voievodate.ro/ghid/c/asezarea/dregatoriile-locului")
    page = one.get("/discutii/voievodate").text
    assert "Dregătoriile locului" in page and "din ghidul jocului Voievodate" in page
    titles = json.loads((APPLICATION / "guide.json").read_text(encoding="utf-8"))["voievodate"]
    assert len(titles) > 100


def test_the_boards_have_english_names_on_english_pages(site):
    en, ro = (words(site.get(f"{x}/forum/").text + site.get(f"{x}/jocuri/voievodate/forum/").text) for x in ("/en", ""))
    assert "Our history" in en and "The true history behind the games." in en and "Guides and stories" in en and "Istoria noastră" not in en
    assert "Istoria noastră" in ro and "Our history" not in ro
    assert "Our history" in site.get("/en/forum/istoria-noastra/").text
