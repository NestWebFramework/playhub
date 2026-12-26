"""What does not work in a game: read from the game's own site, shown to that game's players, and nothing of who wrote it."""

import json
import re
import sys
import textwrap
from datetime import date
from types import SimpleNamespace

import pytest
from conftest import KEY, Browser, make, seeded
from fastapi.testclient import TestClient
from nest_auth.sessions import create_user
from nest_forum import service as forum
from nest_releases import net
from sqlalchemy import text

from nest import create_app

LIST = "/jocuri/voievodate/probleme/"
CATEGORIES = {"targ": {"ro": "Târg și negoț", "en": "Market"}, "casa": {"ro": "Casă", "en": "House"}}


def told(number, title, **more):
    return {"id": number, "kind": "bug", "title": {"ro": title}, "category": "targ", "status": "new", "found_in": "0.232.11",
            "sent": "2026-12-20", "steps": {}, "answers": [], **more}  # fmt: skip


class Game:
    """The game's site, as this one hears it."""

    def __init__(self):
        self.issues, self.raw, self.asked, self.wrong = [], None, [], None

    def get(self, url, *, most, seconds, private=False, accept="", also=None, **_):
        self.asked.append((url, dict(also or {})))
        if self.wrong is not None:
            raise self.wrong
        body = self.raw if self.raw is not None else {"format": 1, "categories": CATEGORIES, "issues": self.issues, "next": 0}
        return SimpleNamespace(body=body if isinstance(body, bytes) else json.dumps(body).encode())


@pytest.fixture
def two(app, monkeypatch):
    """The site and the game it hears; what an earlier test told is taken back at the end."""
    game = Game()
    monkeypatch.setattr(net, "get", game.get)
    reader = app.state.nest.module_state["playhub-issues"]["reader"]
    game.round = reader.round
    yield game
    game.issues, game.raw, game.wrong = [], None, None
    reader.round()


def words(page):
    return " ".join(re.sub(r"<script.*?</script>|<[^>]+>", " ", page.text, flags=re.S).split())


def rows(page):
    return re.findall(r'<div class="track-what"><a href="([^"]+)"[^>]*>([^<]*)', page.text)


@pytest.fixture(scope="module")
def ana(app):
    return Browser(app).player(1, "Ana")


@pytest.fixture(scope="module")
def ion(app):
    return Browser(app).player(2, "Ion")


@pytest.fixture(scope="module")
def paznic(app):
    return Browser(app).team("paznic@example.ro", "Paznic")


def test_a_problem_is_listed_and_has_a_page_with_its_steps_its_answers_and_its_versions(two, ana):
    two.issues = [
        told(31, "Vânzătorii ajung târziu", text="Târgul se deschide la 7.\n\nNu e <b>nimeni</b>.", status="fixed", fixed_in="0.232.12",
             steps={"seen": "2026-12-21", "planned": "2026-12-22", "fixed": "2026-12-23"},
             answers=[{"day": "2026-12-23", "text": "Aveți dreptate."}]),
        told(32, "Câinele nu apare", category="casa", status="wontfix", reason="Doarme în cușcă."),
        told(33, "Tarabele sunt goale", status="duplicate", duplicate_of=31),
        told(34, "Lista sare la început", status="planned", steps={"planned": "2026-12-22"}),
    ]  # fmt: skip
    two.round()
    url, headers = two.asked[0]
    assert url.endswith("/jalbe/_feed/v1") and set(headers) == {"Nest-Vouch-Call"} and KEY not in str(two.asked)
    page = ana.get(LIST)
    assert {t for _, t in rows(page)} == {"Vânzătorii ajung târziu", "Câinele nu apare", "Lista sare la început"}  # not the same one twice
    said = words(page)
    assert "Reparată în 0.232.12" in said and "un răspuns" in said and "Târg și negoț" in said and "Jucători Voievodate" in said
    assert [t for _, t in rows(ana.get(LIST + "?pas=fixed"))] == ["Vânzătorii ajung târziu"]
    assert [t for _, t in rows(ana.get(LIST + "?pas=open"))] == ["Lista sare la început"]
    assert [t for _, t in rows(ana.get(LIST + "?unde=casa"))] == ["Câinele nu apare"]
    at = dict((t, h) for h, t in rows(page))
    one = ana.get(at["Vânzătorii ajung târziu"])
    said = words(one)
    for w in ("Trimisă", "Văzută", "În lucru", "Reparată", "Găsită în 0.232.11", "Reparată în 0.232.12", "Echipa Voievodate", "Aveți dreptate.",
              "Trimisă din joc, 20 dec"):  # fmt: skip
        assert w in said, w
    assert "<b>nimeni</b>" not in one.text and "&lt;b&gt;nimeni&lt;/b&gt;" in one.text
    assert "Doarme în cușcă." in words(ana.get(at["Câinele nu apare"]))


def test_only_the_players_of_that_game_know_of_them(two, app, ana):
    two.issues = [told(41, "Numai pentru jucători", text="Taina jucătorilor.")]
    two.round()
    ((href, _),) = rows(ana.get(LIST))
    topic = _topic(ana, href)
    nobody, other = Browser(app), Browser(app).player(3, "Străin", world="voievodate-alfa")
    with other.db.session() as s, s.begin():  # (one from no game at all: the link is taken away)
        s.execute(text("DELETE FROM vouch_identity WHERE sub = :s"), {"s": "3" * 43})
    for b in (nobody, other):
        for road in (LIST, href, f"/forum/t/{topic}/x"):
            assert b.c.get(road).status_code in (404, 303), road
            assert "Numai pentru" not in b.c.get(road, follow_redirects=True).text
        for road in ("/", "/forum/", "/jocuri/voievodate/", "/forum/latest", "/forum/search?q=Taina", "/cautare?q=jucătorilor", "/sitemap.xml"):
            r = b.c.get(road, follow_redirects=True)
            assert "Numai pentru jucători" not in r.text and "Taina jucătorilor" not in r.text and "/voievodate/probleme/" not in r.text, road
        assert b.post(href + "si-eu", on="1").status_code in (401, 404)
    ana.get("/jocuri/principate/probleme/", 404), ana.get("/jocuri/altul/probleme/", 404), ana.get(LIST + "99999/", 404)
    r = ana.get(f"/forum/t/{topic}/x", 303)  # the forum's own road leads to the problem's page
    assert r.headers["location"].split("#")[0].split("?")[0] == href


def _topic(b, href):
    with b.db.session() as s:
        return s.scalar(text("SELECT topic_id FROM playhub_issues_problem WHERE id = :i"), {"i": int(href.rstrip("/").rsplit("/", 1)[1])})


def test_i_have_it_too_once_each_followed_and_it_came_back(two, ana, ion, paznic):
    two.issues = [told(51, "Poarta nu se deschide"), told(52, "Mai puțini o pățesc")]
    two.round()
    at = {t: h for h, t in rows(ana.get(LIST))}["Poarta nu se deschide"]
    for _ in range(2):
        assert ana.post(at + "si-eu", on="1").status_code == 303
    ion.post(at + "si-eu", on="1")
    page = ana.get(LIST)
    assert rows(page)[0][1] == "Poarta nu se deschide" and "2 și tu" in words(page)
    ion.post(at + "si-eu", on="0")
    assert "Pățesc și eu · 1" in words(ion.get(at))
    assert "Mi se întâmplă din nou" not in words(ana.get(at))
    # followed: a new step is told
    ion.post(f"/forum/t/{_topic(ana, at)}/follow", on="1")
    two.issues[0].update(status="fixed", fixed_in="0.232.12")
    two.round()
    assert "Poarta nu se deschide" in ion.c.get("/forum/notices", follow_redirects=True).text
    assert "Mi se întâmplă din nou" in words(ana.get(at)) and "spune că" not in words(paznic.get(at))
    ana.post(at + "din-nou", on="1"), ana.post(at + "din-nou", on="1")
    assert "Un membru spune că i se întâmplă din nou." in words(paznic.get(at)) and "Un membru spune" not in words(ion.get(at))
    assert [t for _, t in rows(paznic.get(LIST + "?pas=again"))] == ["Poarta nu se deschide"]
    assert len(rows(ana.get(LIST + "?pas=again"))) == 2  # a word only the team's list knows
    # mended again, in another version: said anew or not at all
    two.issues[0].update(fixed_in="0.232.13")
    two.round()
    assert "Un membru spune" not in words(paznic.get(at))


def test_said_under_it_as_in_the_forum(two, ana, ion):
    two.issues = [told(61, "Se vede prost")]
    two.round()
    ((at, _),) = rows(ana.get(LIST))
    topic = _topic(ana, at)
    assert ion.post(f"/forum/t/{topic}/reply", body="La mine la fel.").status_code == 303
    page = ana.get(at)
    assert "La mine la fel." in page.text and "Ion" in words(page) and "un răspuns" in words(ana.get(LIST))
    ana.get("/forum/voievodate-probleme/", 303)
    assert ana.c.get("/forum/voievodate-probleme/new").status_code in (303, 404)  # nobody begins one here


def test_taken_back_in_the_game_it_goes_with_all_that_was_said_under_it(two, ana, ion, paznic):
    two.issues = [told(71, "O las să se vadă", text="Vorbele mele de jucător.", answers=[{"day": "2026-12-21", "text": "Vedem ce e."}]), told(72, "Rămâne")]
    two.round()
    at = {t: h for h, t in rows(ana.get(LIST))}["O las să se vadă"]
    topic = _topic(ana, at)
    ion.post(f"/forum/t/{topic}/reply", body="Am văzut și eu asta.")
    del two.issues[0]
    two.round()
    assert [t for _, t in rows(ana.get(LIST))] == ["Rămâne"]
    ana.get(at, 404), paznic.get(at, 404)
    for road in ("/forum/latest", "/forum/search?q=vorbele", "/forum/search?q=asta", "/"):
        said = ana.c.get(road, follow_redirects=True).text
        assert "O las să" not in said and "Vorbele mele" not in said and "văzut și eu" not in said, road
    kept = _everything(ana.db)
    assert "O las să" not in kept and "Vorbele mele" not in kept and "Vedem ce e" not in kept
    # and back, when its writer changes their mind again: the same page
    two.issues.insert(0, told(71, "O las să se vadă"))
    two.round()
    assert "văzut și eu" in ana.get(at).text


def _everything(db):
    with db.session() as s:
        tables = s.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table'")).all()
        out = []
        for t in tables:
            try:
                out.append(str(s.execute(text(f'SELECT * FROM "{t}"')).all()))
            except Exception:  # noqa: BLE001 - an index's own table, not to be read
                s.rollback()
        return "\n".join(out)


@pytest.mark.parametrize("raw", [
    b"", b"<html>", b"[" * 100000, {"format": 2, "issues": []}, {"format": 1}, {"format": 1, "issues": [{"title": "fără număr"}]},
    {"format": 1, "issues": [], "next": "x"}, {"format": 1, "issues": [], "next": 7},
])  # fmt: skip
def test_an_answer_that_is_none_changes_nothing(two, ana, raw):
    two.issues = [told(81, "Stă cum era")]
    two.round()
    two.raw = raw
    two.round()
    assert [t for _, t in rows(ana.get(LIST))] == ["Stă cum era"]


def test_a_game_that_is_away_and_one_that_says_odd_things(two, ana):
    two.issues = [told(91, "Stă cum era")]
    two.round()
    two.wrong = net.Refused("It does not answer.")
    two.round()
    assert [t for _, t in rows(ana.get(LIST))] == ["Stă cum era"]
    two.wrong = None
    two.issues = [
        told(91, "", status=["x"]),  # there, not to be read: what was known stays
        told(92, "Despre cineva", kind="abuse"),  # never, even if a game sent it
        told(93, "Un pod", kind="idea"),
        told(94, "Lungă " * 100, text="a" * 50000, found_in="<img src=x>", category="alta", fixed_in="9.9", reason="nu", answers=["x", {"day": 1}],
             user_name="NUMELE", place="LOCUL"),
    ]  # fmt: skip
    two.round()
    found = rows(ana.get(LIST))
    assert {t for _, t in found} >= {"Stă cum era"} and len(found) == 2
    kept = _everything(ana.db)
    for no in ("Despre cineva", "NUMELE", "LOCUL", "<img src=x>", "a" * 6001):
        assert no not in kept
    assert "Un pod" not in ana.get(LIST).text


def test_a_proposal_goes_to_where_proposals_are_kept(app):
    reader = sys.modules[type(app.state.nest.module_state["playhub-issues"]["reader"]).__module__]
    service = reader.service

    asked = []
    host = SimpleNamespace(answered=lambda name: True, lookup=lambda name, ask: asked.append((name, ask)))
    same = [told(4, "Tot un pod", kind="idea", status="duplicate", duplicate_of=5), told(7, "Alt pod", kind="idea", status="duplicate", duplicate_of=99)]
    raw = told(5, "Un pod", kind="idea", status="planned", text="Peste râu.", steps={"planned": "2026-12-22"})
    got = reader.page(json.dumps({"format": 1, "issues": [*same, raw, told(6, "", kind="idea")]}).encode())
    service._ideas(host, SimpleNamespace(site="w", game="voievodate"), [x for x in got.ones if x.kind == "idea"], got.broken)
    assert asked[0][0] == "proposals.withdraw" and set(asked[0][1]["keep"]) == {f"issues:w:{n}" for n in (4, 5, 6, 7)}
    assert asked[1][1] == {"key": "issues:w:5", "place": "voievodate", "title": {"ro": "Un pod"}, "text": "Peste râu.", "day": "2026-12-20",
                           "step": "progress", "since": "2026-12-22", "version": "", "reason": "", "answers": [], "same_as": ""}  # fmt: skip
    # one the same as another comes after it; one whose other is not shown comes on its own
    assert [(a["key"], a["step"], a["same_as"]) for _name, a in asked[2:]] == [("issues:w:4", "seen", "issues:w:5"), ("issues:w:7", "seen", "")]


def test_hidden_here_by_a_moderator_whatever_the_game_says(two, ana, paznic):
    two.issues = [told(101, "De ascuns")]
    two.round()
    ((at, _),) = rows(ana.get(LIST))
    assert ana.post(at + "ascunde", on="1").status_code == 404
    assert paznic.post(at + "ascunde", on="1", why="Arată cum se trișează").status_code == 303
    two.issues[0].update(status="seen", answers=[{"day": "2026-12-22", "text": "Da."}])
    two.round()
    ana.get(at, 404)
    assert "De ascuns" not in ana.get(LIST).text and "Ascunsă" in paznic.get(at).text
    with ana.db.session() as s:
        assert s.scalar(text("SELECT count(*) FROM auth_audit WHERE action = 'playhub-issues.hide'")) == 1
    paznic.post(at + "ascunde", on="0", why="Gata")
    ana.get(at)


def _count(b, what, **k):
    with b.db.session() as s:
        return s.scalar(text(f"SELECT count(*) FROM {what}"), k)


def test_a_hidden_one_is_named_nowhere_and_stays_hidden_when_sent_again(two, ana, ion, paznic):
    two.issues = [told(111, "Cu numele cuiva"), told(112, "Tot așa", status="duplicate", duplicate_of=111)]
    two.round()
    ((at, _),) = rows(ana.get(LIST))
    topic = _topic(ana, at)
    other = f"{LIST}{int(at.rstrip('/').rsplit('/', 1)[1]) + 1}/"
    assert "Cu numele cuiva" in ana.get(other).text
    before = _count(ana, "track_support")
    for road, on, off in ((at + "ascunde", {"on": "1"}, {"on": "0"}), (f"/forum/t/{topic}/moderate", {"action": "hide"}, {"action": "show"})):
        assert paznic.post(road, why="un nume", **on).status_code == 303
        ana.get(at, 404)
        assert "Cu numele cuiva" not in ana.get(other).text and "Ascunsă" in paznic.get(at).text  # nor on the page of the one like it
        assert ana.post(at + "si-eu", on="1").status_code == 404 and _count(ana, "track_support") == before
        # its writer makes it private, then lets it be seen again: what a moderator hid here is still hidden
        kept, two.issues = two.issues, []
        two.round()
        two.issues = kept
        two.round()
        ana.get(at, 404)
        assert paznic.post(road, why="gata", **off).status_code == 303
        ana.get(at)
        two.issues = []
        two.round()
        two.issues = kept
        two.round()
        ana.get(at)  # nobody hid it: seen again


def test_a_withdrawal_cut_short_is_done_to_its_end(two, app, ana, monkeypatch):
    two.issues = [told(121, "Vorbe luate înapoi", text="Un text luat înapoi")]
    two.round()
    ((at, _),) = rows(ana.get(LIST))
    service = sys.modules[type(app.state.nest.module_state["playhub-issues"]["reader"]).__module__].service
    two.issues = []
    monkeypatch.setattr(service.talk, "retitle", lambda *_a, **_k: 1 / 0)
    two.round()  # (the site is stopped just then, say)
    monkeypatch.undo()
    monkeypatch.setattr(net, "get", two.get)
    ana.get(at, 404)
    two.round()
    ana.get(at, 404)
    kept = _everything(ana.db)
    assert "Vorbe luate înapoi" not in kept and "Un text luat înapoi" not in kept


def test_a_game_that_would_fill_or_disturb_the_site(two, ana, ion, monkeypatch):
    from datetime import datetime, timedelta  # noqa: PLC0415

    today = date.today()
    two.issues = [told(131, "De azi", sent=str(today)), told(132, "Din viitor", sent="2199-01-01"), told(133, "Pași din viitor", steps={"seen": "2199-01-01"}, status="seen"),
                  told(134, "Fel ciudat", kind={"a": 1}), told(135, "Alt fel", kind=["bug"])]  # fmt: skip
    two.round()
    assert {t for _, t in rows(ana.get(LIST))} == {"De azi", "Pași din viitor"} and "2199-" not in _everything(ana.db)
    with ana.db.session() as s:  # nor first among the latest for the rest of the day
        assert datetime.fromisoformat(str(s.scalar(text("SELECT last_post_at FROM forum_topic WHERE title = 'De azi'")))) <= service_now() + timedelta(seconds=1)
    # one number told twice, in two ways: its followers are not told of it at each reading
    at = {t: h for h, t in rows(ana.get(LIST))}["De azi"]
    ion.post(f"/forum/t/{_topic(ana, at)}/follow", on="1")
    before = _count(ion, "forum_notice")
    two.issues = [told(131, "De azi", status="seen"), told(131, "De azi", status="planned")]
    for _ in range(3):
        two.round()
    assert _count(ion, "forum_notice") == before + 1
    # more than any game has: none of it
    two.issues = [told(n, f"Potop {n}") for n in range(1000, 1000 + 5001)]
    two.round()
    assert [t for _, t in rows(ana.get(LIST))] == ["De azi"] and _count(ana, "playhub_issues_problem WHERE title LIKE '%Potop%'") == 0


def test_it_came_back_pressed_twice_at_once(two, ana):
    import threading  # noqa: PLC0415

    two.issues = [told(141, "Iar nu merge", status="fixed", fixed_in="0.232.12")]
    two.round()
    ((at, _),) = rows(ana.get(LIST))
    before, token, cookies, codes = _count(ana, "playhub_issues_again"), ana.c.cookies["nest_csrf"], dict(ana.c.cookies.items()), []

    def press(what):
        c = Browser(ana.app).c
        c.cookies.update(cookies)
        codes.append(c.post(at + what, data={"csrf_token": token, "on": "1"}).status_code)

    threads = [threading.Thread(target=press, args=(w,)) for w in ("din-nou", "si-eu") * 4]
    [t.start() for t in threads], [t.join() for t in threads]
    assert codes == [303] * 8 and _count(ana, "playhub_issues_again") == before + 1
    assert _count(ana, "track_support WHERE item = :i", i=int(at.rstrip("/").rsplit("/", 1)[1])) == 1


def service_now():
    from datetime import UTC, datetime  # noqa: PLC0415

    return datetime.now(UTC).replace(tzinfo=None)


# --- the game's own module at the other end ---------------------------------------------------------

GAME = """
module: {name: game, id: test.app.game, type: application, version: 0.232.11}
application: {title: The Game, port: 8000, theme: base, languages: [ro, en]}
modules:
  - {name: admin, route: /admin}
  - {name: auth, route: /cont}
  - name: vouch
    route: /vouch
    config: {slug: voievodate-alfa, vouch_to: "playhub | PlayHub | https://playhub.ro/intra/back"}
  - name: issues
    route: /jalbe
    config: {min_seconds: 0, per_hour: 50, writer_choice: true, feed_to: playhub, categories: "targ = Târg",
             kinds: "bug = Ceva nu merge; idea = O propunere; abuse = O scriere care calcă regulile"}
bind:
  nest.db: {providers: [db-sqlite]}
"""
SECRETS = ("CONTUL", "PERSONAJUL", "LOCUL-LUI", "EROAREA", "PAGINA-LUI", "RASPUNS-PRIVAT", "NOTA-INTERNA", "ADAOSUL", "cineva@example.ro", "PAZNICUL-JOCULUI",
           "ISSUE-SECRET", "poza-lui", "DOAR-VOUA", "URAT-DESPRE")  # fmt: skip


def test_nothing_of_who_wrote_it_comes_from_the_game(tmp_path, monkeypatch):
    """Every private field of the game's report is filled; none is in the feed, on any page here, nor in any table here."""
    from nest_issues import board, service  # noqa: PLC0415
    from nest_issues.models import Issue  # noqa: PLC0415

    root = tmp_path / "game"
    root.mkdir()
    (root / "module.yml").write_text(textwrap.dedent(GAME), encoding="utf-8")
    there = create_app(root, environ={"NEST_APP_WORKSPACE": str(tmp_path / "ws"), "NEST_GAME__VOUCH__KEYS": f"playhub={KEY}"})
    db = there.state.nest.bindings.get("nest.db")
    uid = create_user(db, "cineva@example.ro", "correct horse battery", name="CONTUL").id
    context = {"character": "PERSONAJUL", "settlement": "LOCUL-LUI", "errors": ["EROAREA"], "page": "PAGINA-LUI", "version": "0.232.11"}

    def add(kind, body, **more):
        return service.add(db, kind=kind, body=body, context=context, page="/PAGINA-LUI", user_id=uid, user_name="PERSONAJUL", address="a",
                           allowed_kinds=["bug", "idea", "abuse"], max_length=4000, max_links=5, per_hour=50, **more)  # fmt: skip

    n = add("bug", "Fântâna nu se vede noaptea.", title="Fântâna nu se vede", share=True)
    add("bug", "DOAR-VOUA vă spun asta.")
    board.publish(db, add("abuse", "URAT-DESPRE mine a scris."), "URAT-DESPRE")
    board.publish(db, n, "Fântâna nu se vede", words=True)
    service.add_note(db, n, "ADAOSUL lui", staff=False, name="PERSONAJUL")
    service.add_note(db, n, "RASPUNS-PRIVAT", staff=True, name="PAZNICUL-JOCULUI")
    service.add_note(db, n, "NOTA-INTERNA", staff=True, name="PAZNICUL-JOCULUI", internal=True)
    with db.session() as s, s.begin():
        row = s.get(Issue, n)
        row.screenshot_key, row.github = "poza-lui", "https://github.com/ISSUE-SECRET"

    heard = []
    with TestClient(there) as game:

        def get(url, *, also=None, **_):
            r = game.get(url.split("://", 1)[1].partition("/")[1] + url.split("://", 1)[1].partition("/")[2], headers=also)
            if r.status_code != 200:
                raise net.Refused(str(r.status_code))
            heard.append(r.text)
            return SimpleNamespace(body=r.content)

        monkeypatch.setattr(net, "get", get)
        here = seeded(make(tmp_path / "here", NEST_PLAYHUB__PLAYHUB_ISSUES__PRIVATE_NETWORKS="true"))
        reader = here.state.nest.module_state["playhub-issues"]["reader"]
        reader.round()
        b, team = Browser(here).player(1, "Ana"), Browser(here).team()
        ((at, title),) = rows(b.get(LIST))
        assert title == "Fântâna nu se vede" and "noaptea" in b.get(at).text
        pages = [x.c.get(road, follow_redirects=True).text for x in (b, team, Browser(here)) for road in
                 (LIST, at, "/", "/forum/", "/forum/latest", "/jocuri/voievodate/", "/forum/search?q=fântâna", "/forum/feed.xml", "/admin/audit")]  # fmt: skip
        everything = "\n".join([*heard, *pages, _everything(b.db)])
        assert "noaptea" in heard[0]
        for secret in SECRETS:
            assert secret not in everything, secret
        # and private again: the next reading takes it from here
        from nest_issues import shown  # noqa: PLC0415

        shown.choose(db, n, uid, share=False)
        reader.round()
        assert rows(b.get(LIST)) == [] and "Fântâna" not in _everything(b.db)
        b.get(at, 404)


def test_the_news_of_a_version_says_what_it_mends(two, app, ana, monkeypatch):
    from nest_releases import Release  # noqa: PLC0415

    told_of = [Release(f"0.232.{n}", date(2026, 12, n), f"Ediția {n}", "", "", (), "Voievodate", "voievodate", "") for n in range(30, 9, -1)]
    nest, asked = app.state.nest, app.state.nest.lookup
    news = SimpleNamespace(all=lambda name="": told_of)
    monkeypatch.setattr(nest, "lookup", lambda name, *a: news if name == "releases.of" else asked(name, *a))
    two.issues = [told(111, "Reparat acum", status="fixed", fixed_in="0.232.12"), told(112, "Reparat cândva", status="fixed", fixed_in="0.1.0")]
    two.round()
    at = {t: h for h, t in rows(ana.get(LIST))}
    way = re.search(r'href="(/jocuri/voievodate/noutati/[^"]*)">Vezi noutatea', ana.get(at["Reparat acum"]).text)[1]
    page = ana.get(way.partition("#")[0]).text
    assert f'id="{way.partition("#")[2]}"' in page and f'<a href="{at["Reparat acum"]}" dir="auto">Reparat acum</a>' in page
    assert "Vezi noutatea" not in ana.get(at["Reparat cândva"]).text
    assert "Reparat acum" not in Browser(app).get(way.partition("#")[0]).text  # the news is for anyone, its problems are not


def test_a_release_that_names_a_problem_mends_it(two, app, ana, monkeypatch):
    """releases.yml, issues: the numbers they have here; until the game itself says more of them than that they are open."""
    from nest_releases import Release  # noqa: PLC0415

    two.issues = [told(121, "Numită de ediție", status="planned"), told(122, "Tot aceea", status="seen"), told(123, "Nu e greșeală", status="wontfix", reason="Așa e.")]
    two.round()
    at = {t: h for h, t in rows(ana.get(LIST))}
    numbers = tuple(int(h.rstrip("/").rsplit("/", 1)[1]) for h in at.values())
    nest, asked = app.state.nest, app.state.nest.lookup
    news = [Release("0.232.13", date(2026, 12, 24), "Ediția", "", "", (), "Voievodate", "voievodate", "", (), numbers)]
    monkeypatch.setattr(nest, "lookup", lambda name, *a: SimpleNamespace(all=lambda name="": news) if name == "releases.of" else asked(name, *a))
    two.round()
    page = words(ana.get(at["Numită de ediție"]))
    assert "Reparată în Voievodate 0.232.13" in page and "24 dec." in page.lower() and "Vezi noutatea" in page
    said = ana.get("/jocuri/voievodate/noutati/").text
    assert "Numită de ediție" in said and "Tot aceea" in said and "Nu e greșeală" not in said
    two.issues[0].update(status="fixed", fixed_in="0.232.14")  # the game's own word
    two.round()
    assert "Reparată în 0.232.14" in words(ana.get(LIST))
    news.clear()  # the release says it no more
    two.round()
    assert "Văzută" in words(ana.get(at["Tot aceea"])) and "Reparată în Voievodate" not in words(ana.get(at["Tot aceea"]))


def test_the_forum_has_no_other_road_to_them(app, ana):
    assert forum.board(ana.db, "voievodate-probleme").owner == "playhub-issues"
    for road in ("/forum/", "/forum/voievodate-caut-jucatori/new", "/forum/recent"):
        assert "voievodate-probleme" not in ana.get(road).text, road
