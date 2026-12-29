"""The rooms made in the panel ("Camere"): who reads each, by every road to it, as the rooms written in games.yml; who may make,
change, move and close them, and which stay open; a game that opens; the game's menu, and what stands on no one room."""

import json
import re
import sys
from datetime import datetime, timedelta

import pytest
from conftest import SILENT, THREE, TOLD, Browser, make, problem, seeded
from nest_auth.export import copy_of
from nest_auth.models import AuditEntry
from nest_chat import service as chat
from nest_forum import community
from nest_forum import service as forum
from nest_hub import RoomError, keeping
from nest_hub.models import HubRoom
from sqlalchemy import func, select
from test_site import words
from test_team import BUSY, _deeds, new, open_first, report  # noqa: F401 - (new: a fixture)
from test_zones import site_with

PANEL = "/admin/playhub-team"
ROOMS = f"{PANEL}/camere"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return made_open(seeded(make(tmp_path_factory.mktemp("rooms"), **BUSY, **THREE)))


def made_open(app):
    app.state.nest.broker.stream = lambda request, names: iter(("",))  # let to follow, a live page would never end
    return app


@pytest.fixture(scope="module")
def people(app):
    """Somebody of each kind. Voievodate can be played, Principate not yet."""
    one = lambda n, name, world, role="": Browser(app).player(n, name, world, role=role)  # noqa: E731
    who = {
        "visitor": Browser(app),
        "player": one("1", "Vulturul", "voievodate-alfa"),
        "other": one("2", "Barza", "principate"),
        "moderator": open_first(one("3", "Stoica", "voievodate-alfa", "moderator")),
        "editor": open_first(one("4", "Ilinca", "voievodate-alfa", "editor")),
        "game": open_first(one("5", "Neagoe", "voievodate-alfa", "keeper")),
        "game of the other": open_first(one("6", "Dochia", "principate", "keeper")),
        "keeper": one("7", "Vlaicu", "voievodate-alfa").helps("keeper"),
        "asleep": one("8", "Lișița", "voievodate-alfa", "keeper"),  # the game says so, the panel was not opened on this device
        "owner": Browser(app).team(name="Paznicul"),
    }
    for b in who.values():
        b.id = None if b is who["visitor"] else b.me()
    return who


def new_room(b, zone, title, who="space", status=303, **more):
    r = b.post(f"{ROOMS}/zona/{zone}/noua", title=title, who=who, **more)
    assert r.status_code == status, (r.status_code, words(r.text)[-400:])
    return r.headers["location"].partition("#")[2] if status == 303 else r.text


def said_in(nest, slug, text, user_id=None):
    return chat.say(nest.bindings.get("nest.db"), f"hub.{slug}", f"u{user_id or 0}", "Cineva", text, user_id=user_id, limits=chat.Limits(per_minute=9999))["id"]


def listed(page):
    return re.findall(r'data-room="([a-z0-9-]+)"', page)


def menu(page):
    """A game's own menu: {word: where it leads}, the word lit, and the one a phone shows."""
    nav = re.search(r'(?s)<nav class="zone".*?</nav>', page)[0]
    row = re.search(r'(?s)<ul class="zone-row">.*?</ul>', nav)[0]
    lit = re.findall(r'aria-current="page">([^<]+)<', row)
    return dict((w, h) for h, w in re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', row)), lit, re.search(r"<summary>([^<]*)</summary>", nav)[1]


# --- who reads a room made there ----------------------------------------------------------------------------

EVERYONE = {"player", "other", "moderator", "editor", "game", "game of the other", "keeper", "asleep", "owner"}
OF_THE_GAME = EVERYONE - {"other", "game of the other"}
READ_BY = {  # (zone, audience): who
    ("voievodate", "space"): OF_THE_GAME,
    ("voievodate", "team"): {"moderator", "game", "keeper", "owner"},
    ("principate", "space"): EVERYONE,  # nobody can play it yet: the members'
    ("principate", "team"): {"game of the other", "keeper", "owner"},
    ("comun", "space"): EVERYONE,
    ("comun", "team"): {"keeper", "owner"},
}


@pytest.fixture(scope="module")
def rooms(app, people):
    """One of each kind, with a message in each: its address, and the words written there."""
    out = {}
    for n, (zone, who) in enumerate(READ_BY):
        slug = new_room(people["owner"], zone, f"Iarna {n}", who, about=f"Despre zăpada {n}.")
        out[zone, who] = slug, said_in(app.state.nest, slug, f"rostit {n}", people["owner"].id)
    return out


@pytest.mark.parametrize("kind", READ_BY, ids=" ".join)
def test_a_made_room_is_there_only_for_those_who_read_it(app, people, rooms, kind):
    (slug, number), n = rooms[kind], list(READ_BY).index(kind)
    for who, b in people.items():
        may = who in READ_BY[kind]
        page = b.get(f"/discutii/{slug}", 200 if may else 404).text
        lines = b.c.get(f"/discutii/{slug}/lines")
        assert lines.status_code == (200 if may else 404) and (f"rostit {n}" in lines.text) is may, who
        rooms_page, home = b.get("/discutii/").text, b.get("/").text
        assert (slug in listed(rooms_page)) is may and (f"rostit {n}" in rooms_page) is may, who
        if not may:  # nor a word of it on any other page
            assert words(page) == words(b.get("/discutii/nu-exista", 404).text), who
            for road in ("/", "/jocuri/voievodate/", "/jocuri/principate/", "/discutii/taverna", "/forum/", "/forum/search?q=rostit", "/search?q=Iarna", "/sitemap.xml"):
                there = b.c.get(road).text
                assert slug not in there and f"Iarna {n}" not in there and f"rostit {n}" not in there, (who, road)
        assert (home.count(f"Iarna {n}") > 0) <= may
        live = b.c.get(f"/_nest/events?topic=hub.live.{slug}").status_code
        assert (live == 200) is may and live in (200, 403), (who, live)
        write = b.post(f"/discutii/{slug}", body=f"rostit {n}")
        assert (write.status_code == 303) is may, (who, write.status_code)
        talk = b.c.post(f"/chat/{app.state.nest.module_state['hub']['rooms'][slug].key}", data={"csrf_token": b.c.cookies["nest_csrf"], "body": "x"})
        assert talk.status_code in (401, 403, 404, 405), (who, talk.status_code)  # the chat has no pages of its own here
        if who != "visitor":
            assert b.c.get(f"/discutii/{slug}/m/{number}").status_code == (200 if may else 404), who
            assert may or b.post(f"/discutii/{slug}/m/{number}", do="report", why="x").status_code == 404
    label = {("voievodate", "space"): "Jucători Voievodate", ("voievodate", "team"): "Echipa Voievodate", ("principate", "space"): "Membri",
             ("principate", "team"): "Echipa Principate", ("comun", "space"): "Membri", ("comun", "team"): "Echipa PlayHub"}[kind]  # fmt: skip
    page = people["owner"].get(f"/discutii/{slug}").text
    assert re.search(rf'class="place place-\w+">.*?</svg> {label}</span>', page)
    assert ("Când se deschide Principate" in words(page)) is (kind == ("principate", "space"))


def test_the_name_of_a_teams_room_is_told_by_no_copy_and_no_address(app, people):
    slug, b = new_room(people["game of the other"], "principate", "Lansare în martie", "team"), Browser(app).player("k", "Pițigoiul")
    said_in(app.state.nest, slug, "între noi", people["game of the other"].id), b.get("/discutii/")  # (a first visit notes every room's end)
    read = lambda who: copy_of(app.state.nest, b.db, who)["hub"]["read_until_message"]  # noqa: E731
    theirs = read(b.me())
    assert "voievodate" in theirs and not {slug, "cancelaria", "cancelaria-voievodate", "cancelaria-principate"} & set(theirs)
    people["keeper"].get(f"/discutii/{slug}")
    assert slug in read(people["keeper"].id)
    # another zone's room of the same name has no number after its address
    assert new_room(people["game"], "voievodate", "Lansare în martie") == "voievodate-lansare-in-martie"


def test_what_is_reported_in_one_waits_for_its_own_team(app, people, rooms, new):  # noqa: F811
    for zone, judges in (("voievodate", {"moderator", "game", "keeper", "owner"}), ("principate", {"game of the other", "keeper", "owner"}), ("comun", {"keeper", "owner"})):
        slug, _n = rooms[zone, "space"]
        bad = said_in(app.state.nest, slug, "vorba rea", new().id)
        report(new(), bad)
        for who, b in people.items():
            page = b.c.get(f"{PANEL}/").text
            assert (f"/sesizari/room/{bad}" in page) is (who in judges), (zone, who)
            assert (b.c.get(f"{PANEL}/sesizari/room/{bad}").status_code == 200) is (who in judges), (zone, who)
        assert people["owner"].post(f"{PANEL}/sesizari/room/{bad}", what="hide", why="regula 1").status_code == 303


def test_a_games_moderator_judges_and_stops_in_its_made_rooms_alone(app, people, rooms, new):  # noqa: F811
    m, b = people["moderator"], new()
    here, there = said_in(app.state.nest, rooms["voievodate", "space"][0], "galagie", b.id), said_in(app.state.nest, rooms["principate", "space"][0], "galagie", b.id)
    assert "Pentru moderatori" in words(m.get(f"/discutii/{rooms['voievodate', 'space'][0]}/m/{here}").text)
    assert m.post(f"/discutii/{rooms['principate', 'space'][0]}/m/{there}", do="hide", why="x").status_code == 403
    assert m.post(f"/discutii/{rooms['voievodate', 'space'][0]}/m/{here}", do="mute", hours="24", why="x").status_code == 200
    for slug, may in ((rooms["voievodate", "space"][0], False), ("voievodate-ajutor", False), (rooms["principate", "space"][0], True), ("taverna", True)):
        assert (b.post(f"/discutii/{slug}", body="iar eu").status_code == 303) is may, slug
    # and beside a name, "echipă" stands in that game's rooms alone
    staff = app.state.nest.lookup("place.team", f"hub:{rooms['voievodate', 'space'][0]}")
    assert m.id in staff and m.id not in app.state.nest.lookup("place.team", f"hub:{rooms['principate', 'space'][0]}")


def test_a_game_taken_off_closes_its_made_rooms_at_once(app, rooms):
    from nest_vouch import service as vouch

    b = Browser(app).player("9", "Gaița")
    slug = rooms["voievodate", "space"][0]
    vouch.link(b.db, "principate", "x" * 43, b.me()), b.get(f"/discutii/{slug}")
    assert b.post("/intra/unlink", identity=next(i.id for i in vouch.identities(b.db, b.me()) if i.iss == "voievodate-alfa")).status_code == 303
    b.get(f"/discutii/{slug}", 404)


# --- the panel's page -------------------------------------------------------------------------------------------


def test_each_keeper_finds_their_own_zones_and_the_others_do_not_exist(people, rooms):
    titles = lambda b: re.findall(r"<h2>([^<]+)</h2>", b.get(ROOMS).text)  # noqa: E731
    assert titles(people["owner"]) == titles(people["keeper"]) == ["Voievodate", "Principate", "Republici", "Zona comună"]
    assert titles(people["game"]) == ["Voievodate"] and titles(people["game of the other"]) == ["Principate"]
    for who in ("moderator", "editor", "player", "other"):
        b = people[who]
        for road in (ROOMS, f"{ROOMS}/zona/voievodate/noua", f"{ROOMS}/voievodate-ajutor"):
            b.get(road, 404)
        assert "/camere" not in b.c.get("/admin/").text, who
    b, there = people["game"], rooms["principate", "team"][0]
    page = b.get(ROOMS).text
    assert "Principate" not in page and "taverna" not in page and "Cancelaria PlayHub" not in page
    lost = words(b.get(f"{ROOMS}/nu-exista", 404).text)
    before = b.nest.module_state["hub"]["spaces"]
    for slug in (there, rooms["comun", "space"][0], "principate", "taverna", "anunturi", "cancelaria"):
        assert words(b.get(f"{ROOMS}/{slug}", 404).text) == lost, slug
        for act, form in (("", {"title": "Alt nume"}), ("/muta", {"way": "up"}), ("/inchide", {}), ("/deschide", {})):
            assert b.post(f"{ROOMS}/{slug}{act}", **form).status_code == 404, (slug, act)
    for zone in ("principate", "republici", "comun", "playhub", "altceva"):
        b.get(f"{ROOMS}/zona/{zone}/noua", 404)
        assert b.post(f"{ROOMS}/zona/{zone}/noua", title="Strecurată", who="space").status_code == 404, zone
    assert b.nest.module_state["hub"]["spaces"] == before


def test_who_reads_is_said_by_the_zone_and_by_nothing_else_of_the_form(people):
    b = people["game"]
    told = {"title": "Fără ocolișuri", "who": "space", "space": "playhub", "zone": "", "level": "public", "read": "everyone", "audience": "team", "slug": "taverna"}
    slug = b.post(f"{ROOMS}/zona/voievodate/noua", **told).headers["location"].partition("#")[2]
    levels = b.nest.module_state["playhub-site"]["levels"]
    assert slug == "voievodate-fara-ocolisuri" and (levels.level(f"hub:{slug}"), levels.zone(f"hub:{slug}")) == ("game:voievodate", "voievodate")
    b.post(f"{ROOMS}/{slug}", title="Fără ocolișuri", who="team", audience="team")  # nor is it changed later
    assert levels.level(f"hub:{slug}") == "game:voievodate"
    refused = new_room(b, "voievodate", "Pentru cine", "public", 400)
    assert "Alege cine citește camera." in refused and 'value="Pentru cine"' in refused


def test_a_room_is_said_in_both_languages_and_what_is_typed_is_only_text(people):
    b = people["keeper"]
    evil = '<img src=x onerror="alert(1)">'
    slug = new_room(b, "voievodate", f"Ar\u202edeal\u200b\u0007 {evil}", about=f"Pentru {evil} toți", title_en="Transylvania", about_en="For those who live there.")
    assert re.fullmatch(r"[a-z0-9-]+", slug)
    for road in (ROOMS, f"{ROOMS}/{slug}", f"/discutii/{slug}", "/discutii/", f"{PANEL}/istoric?ce=camere"):
        page = b.get(road).text
        assert "<img src=x" not in page and "Ardeal &lt;img" in page and not re.search("[\u202a-\u202e\u2066-\u2069\u200b\x07]", page), road
    english = people["player"].get(f"/en/discutii/{slug}").text
    assert "Transylvania" in english and "For those who live there." in english and "Ardeal" not in english
    form = b.get(f"{ROOMS}/{slug}").text
    assert 'value="Transylvania"' in form and "Jucători Voievodate" in form and 'name="who"' not in form


def test_a_refusal_is_said_in_words_and_what_was_typed_stays(people):
    b = people["game"]
    with b.db.session() as s:
        before = s.scalar(select(func.count(HubRoom.slug))), s.scalar(select(func.count(AuditEntry.id)))
    for form, why in (({"title": " "}, "Dă camerei un nume."), ({"title": "a" * 41}, "Numele e prea lung (cel mult 40 de caractere)."),
                      ({"title": "Bine", "title_en": "b" * 41}, "Numele e prea lung"), ({"title": "Bine", "about": "c" * 101}, "Descrierea e prea lungă")):  # fmt: skip
        page = new_room(b, "voievodate", form.pop("title"), "team", 400, about=form.pop("about", "Câteva <cuvinte>"), **form)
        assert why in page and re.search(r'value="team" checked', page), why
        assert "c" * 101 in page if "Descrierea" in why else "Câteva &lt;cuvinte&gt;" in page
    with b.db.session() as s:  # nothing made, and nothing in the log, which is not deleted
        assert (s.scalar(select(func.count(HubRoom.slug))), s.scalar(select(func.count(AuditEntry.id)))) == before
    page = new_room(b, "voievodate", "întrebări și AJUTOR", "space", 400)
    assert "Aici este deja o cameră cu numele acesta." in page and 'value="întrebări și AJUTOR"' in page
    r = b.post(f"{ROOMS}/voievodate-tara", title="Discuții generale", about="Altele")
    assert r.status_code == 400 and "Aici este deja o cameră" in r.text and 'value="Altele"' in r.text and "<h1 dir=\"auto\">Obște și țară</h1>" in r.text
    assert "nu s-a făcut" in _deeds(b, "?ce=camere")


def test_nothing_is_done_without_the_forms_own_token(people):
    b = people["owner"]
    spaces = b.nest.module_state["hub"]["spaces"]
    for road, form in ((f"{ROOMS}/zona/voievodate/noua", {"title": "Furișată", "who": "space"}), (f"{ROOMS}/voievodate-ajutor", {"title": "Alta"}),
                       (f"{ROOMS}/voievodate-ajutor/muta", {"way": "up"}), (f"{ROOMS}/voievodate-ajutor/inchide", {}), (f"{ROOMS}/voievodate-ajutor/deschide", {})):  # fmt: skip
        assert b.c.post(road, data=form).status_code == 403, road
    assert b.nest.module_state["hub"]["spaces"] == spaces


# --- moved, closed, opened again ----------------------------------------------------------------------------------


@pytest.fixture
def fresh(tmp_path):
    """The site as it is updated, and its owner."""
    app = made_open(seeded(make(tmp_path / "ws", **BUSY, **THREE)))
    return app, Browser(app).team(name="Paznicul"), Browser(app).player("a", "Vulturul")


DAY = r"\d{1,2} (?:ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|septembrie|octombrie|noiembrie|decembrie)(?: \d{4})?"


def article(page, slug):
    return re.search(rf'(?s)<article [^>]*id="{slug}".*?</article>', page)[0]


def test_the_list_says_what_was_drawn(fresh):
    app, owner, player = fresh
    page = owner.get(ROOMS).text
    assert re.findall(r'<article [^>]*id="([a-z-]+)"', page) == ["voievodate", "voievodate-ajutor", "voievodate-tara", "cancelaria-voievodate",
        "principate", "principate-in-lucru", "cancelaria-principate", "republici", "cancelaria-republici", "anunturi", "taverna", "cancelaria"]  # fmt: skip
    arrows = lambda slug: ["disabled" not in x for x in re.findall(r'<button[^>]*name="way"[^>]*>', article(owner.get(ROOMS).text, slug))]  # noqa: E731
    assert (arrows("voievodate"), arrows("voievodate-ajutor"), arrows("voievodate-tara")) == ([False, True], [True, True], [True, False])
    assert arrows("cancelaria-voievodate") == arrows("republici") == arrows("cancelaria") == []  # one alone goes nowhere
    # read aloud, each says which room it is of, and of which game
    for told in ("Schimbă: Voievodate · Discuții generale", "Mai jos: Principate · Discuții generale", "Cameră nouă în Republici", "Cameră nouă în zona comună", "Schimbă: Taverna"):
        assert page.count(f'aria-label="{told}"') == 1, told
    assert 'role="group" aria-labelledby="english"' in owner.get(f"{ROOMS}/taverna").text
    assert "Nescris încă" in article(page, "taverna")
    said_in(app.state.nest, "taverna", "azi")
    assert "Scris azi" in article(owner.get(ROOMS).text, "taverna")
    from sqlalchemy import text

    for days, told in ((1, "Scris ieri"), (3, "Scris acum 3 zile"), (20, "Scris acum 20 de zile")):
        with owner.db.session() as s, s.begin():
            s.execute(text("UPDATE chat_message SET created_at = :at WHERE room = 'hub.taverna'"), {"at": (chat.utcnow() - timedelta(days=days)).isoformat(" ")})
        assert told in article(owner.get(ROOMS).text, "taverna"), told
    assert owner.post(f"{ROOMS}/voievodate-tara/muta", way="up").status_code == 303
    assert listed(player.get("/discutii/").text)[2:5] == ["voievodate", "voievodate-tara", "voievodate-ajutor"]
    assert owner.post(f"{ROOMS}/voievodate/muta", way="up").status_code == 303 and owner.post(f"{ROOMS}/voievodate/muta", way="aside").status_code == 400
    # the page of one is of its zone, in its colour
    for road, colour, game in ((f"{ROOMS}/voievodate-ajutor", "voievodate", "Voievodate"), (f"{ROOMS}/principate", "principate", "Principate"), (f"{ROOMS}/taverna", "playhub", "Zona comună")):
        page = owner.get(road).text
        assert f'<form class="team-stack team-narrow is-{colour}"' in page and f'<span class="tag is-{colour}">{game}</span>' in page, road
    assert '<form class="team-stack team-narrow is-voievodate"' in owner.get(f"{ROOMS}/zona/voievodate/noua").text
    # the team's stay last, whatever is made
    slug = new_room(owner, "voievodate", "Ardeal")
    assert [r for r in re.findall(r'id="([a-z-]+)"', owner.get(ROOMS).text) if r in (slug, "cancelaria-voievodate")] == [slug, "cancelaria-voievodate"]
    for form in ({"title": "Ardealul", "about": ""}, {"title": "Ardealul", "about": "Peste munți."}):
        assert owner.post(f"{ROOMS}/{slug}", **form).status_code == 303
    assert "Ardealul" in player.get(f"/discutii/{slug}").text and "Peste munți." in player.get(f"/discutii/{slug}").text


def test_today_and_yesterday_are_the_days_here(fresh, monkeypatch):
    from sqlalchemy import text

    app, owner, _player = fresh
    kept = sys.modules[type(app.state.nest.module_state["playhub-team"]["people"]).__module__.replace(".people", ".rooms")]
    said_in(app.state.nest, "taverna", "noaptea")

    class Noon(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 7, 15, 12, tzinfo=kept.HERE)

    monkeypatch.setattr(kept, "datetime", Noon)
    for at, told in (("2026-07-14 21:30:00", "Scris azi"), ("2026-07-14 20:59:00", "Scris ieri"), ("2026-07-13 20:59:00", "Scris acum 2 zile")):  # (UTC)
        with owner.db.session() as s, s.begin():
            s.execute(text("UPDATE chat_message SET created_at = :at WHERE room = 'hub.taverna'"), {"at": at})
        assert told in article(owner.get(ROOMS).text, "taverna"), at


def test_which_rooms_are_never_closed(fresh):
    app, owner, _player = fresh
    team, spare = new_room(owner, "voievodate", "Numai echipa", "team"), new_room(owner, "comun", "Povești")
    button = lambda slug: "Închide camera" in owner.get(f"{ROOMS}/{slug}").text  # noqa: E731
    always, last = "Camera aceasta rămâne mereu deschisă.", "Ultima cameră deschisă de aici nu se poate închide."
    for slug, why in (("anunturi", always), ("cancelaria", always), ("cancelaria-voievodate", always), (team, always), ("republici", last)):
        assert not button(slug), slug
        r = owner.post(f"{ROOMS}/{slug}/inchide")
        assert r.status_code == 400 and why in r.text, slug
    # the tavern, only while the members have another to write in: Anunțuri is the team's word
    assert button("taverna") and button(spare)
    assert owner.post(f"{ROOMS}/{spare}/inchide").status_code == 303 and not button("taverna")
    assert last in owner.post(f"{ROOMS}/taverna/inchide").text
    with pytest.raises(RoomError):  # decided where the room is closed: of two closings at once the second finds it so
        keeping.close(app.state.nest, "taverna")
    assert owner.get("/discutii/taverna").text.count("<textarea")


def test_a_closed_room_is_read_not_written_in_then_opened_again_or_gone(fresh):
    app, owner, player = fresh
    nest, db = app.state.nest, owner.db
    slug = new_room(owner, "voievodate", "Sărbători", title_en="Holidays")
    player.post(f"/discutii/{slug}", body="La mulți ani!")
    assert "Rămâne în listă încă 90 de zile" in (ask := owner.get(f"{ROOMS}/{slug}").text) and "se șterge, ca în orice cameră, la 90 de zile după ce a fost scris" in ask
    face = f'href="/discutii/{slug}?around='  # on the others' home, who wrote leads to where they did
    assert face in owner.get("/").text and "La mulți ani!" in player.get("/jocuri/voievodate/").text
    assert owner.post(f"{ROOMS}/{slug}/inchide").status_code == 303
    page = player.get(f"/discutii/{slug}").text
    assert "La mulți ani!" in page and "Camera e închisă." in page and "<textarea" not in page
    assert face not in owner.get("/").text and "La mulți ani!" not in player.get("/jocuri/voievodate/").text  # nobody talks there now
    assert "La mulți ani!" in player.get("/discutii/").text
    assert player.post(f"/discutii/{slug}", body="încă un rând").status_code == 403 and "încă un rând" not in player.get(f"/discutii/{slug}").text
    assert player.c.post(f"/discutii/{slug}", data={"csrf_token": player.c.cookies["nest_csrf"], "body": "x"}, headers={"accept": "application/json"}).status_code == 403
    row = article(owner.get(ROOMS).text, slug)
    assert "Închisă azi. Se mai poate deschide până pe " in words(row) and 'aria-label="Deschide din nou: Voievodate · Sărbători"' in row and "Schimbă" not in row
    with db.session() as s, s.begin():
        s.get(HubRoom, slug).closed_at -= timedelta(days=5)
    nest.module_state["hub"]["catalogue"].look()
    row = words(article(owner.get(ROOMS).text, slug))
    until = re.search(rf"Închisă pe {DAY}\. Se mai poate deschide până pe ({DAY})\. ", row)  # the month in full: its short name has a full stop of its own
    assert until and f"Rămâne în listă până pe {until[1]}, iar" in words(player.get(f"/discutii/{slug}").text), row
    for road, form in (("", {"title": "Alt nume"}), ("/muta", {"way": "up"}), ("/inchide", {})):
        assert owner.post(f"{ROOMS}/{slug}{road}", **form).status_code == 303
    assert owner.get(f"{ROOMS}/{slug}", 303).headers["location"].endswith(f"/camere#{slug}") and "Sărbători" in owner.get(ROOMS).text
    assert owner.post(f"{ROOMS}/{slug}/deschide").status_code == 303 and player.post(f"/discutii/{slug}", body="din nou").status_code == 303
    # 90 days after
    assert owner.post(f"{ROOMS}/{slug}/inchide").status_code == 303
    bad = said_in(nest, slug, "vorba veche", player.me())
    report(Browser(app).player("b", "Barza"), bad)
    assert f"/sesizari/room/{bad}" in owner.get(f"{PANEL}/").text
    with db.session() as s, s.begin():
        s.get(HubRoom, slug).closed_at -= timedelta(days=91)
    nest.module_state["hub"]["catalogue"].look()
    for b in (owner, player):
        for road in (f"/discutii/{slug}", f"/discutii/{slug}/lines"):
            b.get(road, 404)
        assert b.c.get(f"/_nest/events?topic=hub.live.{slug}").status_code == 403
        assert slug not in b.get("/discutii/").text and slug not in b.get("/").text
    assert slug not in owner.get(ROOMS).text and owner.post(f"{ROOMS}/{slug}/deschide").status_code == 404
    assert f"/sesizari/room/{bad}" not in owner.get(f"{PANEL}/").text
    assert new_room(owner, "voievodate", "Sărbători") == f"{slug}-2"  # an address is given once


# --- the game's menu, a poll's room, the home page ---------------------------------------------------------------


def test_the_games_word_for_its_rooms_is_lit_in_each_and_leads_to_the_first(fresh):
    app, owner, player = fresh
    slug, team = new_room(owner, "voievodate", "Moldova"), new_room(owner, "voievodate", "La sfat", "team")
    for room in ("voievodate", "voievodate-ajutor", "voievodate-tara", slug):
        ways, lit, phone = menu(player.get(f"/discutii/{room}").text)
        assert (ways["Discuții"], lit, phone) == ("/discutii/voievodate", ["Discuții"], "Discuții"), room
        assert menu(player.get(f"/en/discutii/{room}").text)[1:] == (["Discussions"], "Discussions")
    assert menu(owner.get(f"/discutii/{team}").text)[1] == ["Discuții"]
    assert menu(owner.get("/discutii/cancelaria-voievodate").text)[1:] == (["Cancelaria"], "Cancelaria")
    assert menu(player.get("/jocuri/voievodate/").text)[1] == []
    # moved, or closed: the next
    owner.post(f"{ROOMS}/voievodate/muta", way="down")
    assert menu(player.get("/jocuri/voievodate/").text)[0]["Discuții"] == "/discutii/voievodate-ajutor"
    for room in ("voievodate-ajutor", "voievodate"):
        assert owner.post(f"{ROOMS}/{room}/inchide").status_code == 303
    assert menu(player.get("/discutii/voievodate").text)[:2] == ({**menu(player.get("/jocuri/voievodate/").text)[0]}, ["Discuții"])
    assert menu(player.get("/discutii/voievodate").text)[0]["Discuții"] == "/discutii/voievodate-tara"
    # that a game has places for its players stands on no one room either
    other = Browser(app).player("b", "Barza", world="principate")
    for page in ("/jocuri/voievodate/", "/discutii/", "/jocuri/voievodate/forum/"):
        assert "Voievodate are și locuri numai pentru jucătorii lui." in words(other.get(page).text), page
        assert "numai pentru jucătorii lui" not in player.get(page).text, page
    assert "Discuții" not in menu(other.get("/jocuri/voievodate/").text)[0]


def test_a_poll_is_sent_to_the_first_room_its_players_write_in(fresh):
    _app, owner, player = fresh

    def sent(slug):
        topic = forum.start_topic(owner.db, forum.board(owner.db, slug), player.me(), "Ce urmează", "<p>vorbe</p>")[0]
        community.open_poll(owner.db, topic.id, "Moară sau pod?", ["Moară", "Pod"])
        found = re.search(r'href="/discutii/([a-z-]+)\?say=', player.get(f"/forum/t/{topic.id}/{topic.slug}").text)
        return found and found[1]

    assert (sent("voievodate-caut-jucatori"), sent("firul-povestii")) == ("voievodate", "taverna")
    owner.post(f"{ROOMS}/voievodate/inchide")
    assert sent("voievodate-caut-jucatori") == "voievodate-ajutor"
    new_room(owner, "comun", "Povești"), owner.post(f"{ROOMS}/taverna/inchide")
    assert sent("firul-povestii") == "playhub-povesti"


def test_the_games_name_comes_before_its_rooms_only_away_from_it(fresh):
    _app, owner, player = fresh
    slug = new_room(owner, "voievodate", "Moldova", title_en="Moldavia")
    player.post("/discutii/voievodate", body="unu"), player.post(f"/discutii/{slug}", body="doi"), player.post("/discutii/taverna", body="trei")
    titles = lambda page: re.findall(r'<a class="leaf[^>]*href="/(?:en/)?discutii/[^>]*><span><b dir="auto">([^<]+)</b>', page)  # noqa: E731
    assert titles(player.get("/jocuri/voievodate/").text) == ["Moldova", "Discuții generale"]
    assert titles(player.get("/en/jocuri/voievodate/").text) == ["Moldavia", "General talk"]
    # on a member's home, who wrote stands with the room's name, or the game's
    where = lambda page: re.findall(r'<b dir="auto">Vulturul</b><small>([^<]+)</small>', page)  # noqa: E731
    assert where(owner.get("/").text) == ["Taverna"] and where(owner.get("/en/").text) == ["The tavern"]
    player.post(f"/discutii/{slug}", body="patru")
    assert where(owner.get("/").text) == where(owner.get("/en/").text) == ["Voievodate"]


# --- the history --------------------------------------------------------------------------------------------------


def test_each_deed_is_in_the_history_of_its_zone_in_words(app, people):
    b = people["game"]
    slug = new_room(b, "voievodate", "Bucovina")
    b.post(f"{ROOMS}/{slug}", title="Ținutul de sus"), b.post(f"{ROOMS}/{slug}/muta", way="up")
    b.post(f"{ROOMS}/{slug}/inchide"), b.post(f"{ROOMS}/{slug}/deschide")
    said = re.sub(r"\s+", " ", _deeds(b, "?ce=camere"))
    for deed in ("a făcut o cameră : Bucovina", "a schimbat o cameră : Bucovina → Ținutul de sus", "a mutat o cameră : Ținutul de sus",
                 "a închis o cameră : Ținutul de sus", "a deschis din nou o cameră : Ținutul de sus"):  # fmt: skip
        assert deed in said, (deed, said[:900])
    new_room(people["keeper"], "principate", "Gara de Nord")
    everywhere = {who: _deeds(people[who]) for who in ("owner", "keeper", "game", "game of the other", "moderator", "editor")}
    assert {who for who, x in everywhere.items() if "Bucovina" in x} == {"owner", "keeper", "game"}
    assert {who for who, x in everywhere.items() if "Gara de Nord" in x} == {"owner", "keeper", "game of the other"}
    assert "Bucovina" not in _deeds(people["owner"], "?ce=roluri") and "Bucovina" not in _deeds(people["owner"], "?unde=principate")
    with app.state.nest.bindings.get("nest.db").session() as s:
        rows = s.execute(select(AuditEntry.scope, AuditEntry.target).where(AuditEntry.action == "team.room_close")).all()
    assert ("game:voievodate", f"hub.room:{slug}") in rows


# --- a game that opens, and the levels' note ----------------------------------------------------------------------


def opened(said):
    return said.replace("playable: false", "playable: true", 1)


def test_a_made_room_closes_to_the_games_players_when_it_opens_and_never_loosens(tmp_path):
    app = seeded(site_with(tmp_path, str))
    nest, before = app.state.nest, Browser(app).player("a", "Vulturul")
    slug = keeping.make(nest, "principate", "Gara de Nord").slug
    empty = keeping.make(nest, "principate", "Nescrisă").slug
    team = keeping.make(nest, "principate", "La sfat", audience="team").slug
    before.post(f"/discutii/{slug}", body="spus dinainte"), before.get(f"/discutii/{empty}"), before.get(f"/discutii/{team}", 404)
    assert "Când se deschide Principate" in words(before.get(f"/discutii/{slug}").text)
    note = tmp_path / "ws" / "playhub-levels.json"
    assert {k: v for k, v in json.loads(note.read_text()).items() if k[4:] in (slug, empty, team)} == {
        f"hub:{slug}": "members", f"hub:{empty}": "members", f"hub:{team}": "team:principate"}  # fmt: skip
    app = seeded(site_with(tmp_path, opened))
    after, theirs = Browser(app).player("a", "Vulturul"), Browser(app).player("b", "Barza", world="principate")
    for one in (slug, empty):
        after.get(f"/discutii/{one}", 404), theirs.get(f"/discutii/{one}")
        assert one not in after.get("/discutii/").text and after.c.get(f"/discutii/{one}/lines").status_code == 404
    assert "spus dinainte" in theirs.get(f"/discutii/{slug}").text and "Când se deschide" not in words(theirs.get(f"/discutii/{slug}").text)
    late = keeping.make(app.state.nest, "principate", "Făcută mai târziu").slug
    theirs.post(f"/discutii/{late}", body="numai ai noștri"), after.get(f"/discutii/{late}", 404)
    # said not to be open again: what was written among its players stays theirs, one with nothing in it is the members'
    again = Browser(seeded(site_with(tmp_path, str))).player("a", "Vulturul")
    again.get(f"/discutii/{slug}", 404), again.get(f"/discutii/{late}", 404), again.get(f"/discutii/{empty}")


def test_a_worker_that_does_not_know_a_room_yet_neither_opens_it_nor_forgets_it(app, tmp_path):
    from pathlib import Path

    levels = app.state.nest.module_state["playhub-site"]["levels"]
    known = {}
    of = lambda: type(levels)(list(levels.places.values()), list(levels.games.values()), app.state.nest.bindings.get("nest.db"), Path(tmp_path) / "n.json", known.get)  # noqa: E731
    known.update({at: {"space": "", "audience": "space", "made": False, "closed": False, "gone": False} for at in levels.places if at.startswith("hub:")})
    one, two = of(), of()
    assert one.level("hub:noua") == two.level("hub:noua") == "team" and "hub:noua" not in json.loads((tmp_path / "n.json").read_text())
    known["hub:noua"] = {"space": "voievodate", "audience": "space", "made": True, "closed": False, "gone": False}
    assert one.level("hub:noua") == "game:voievodate"
    room = known.pop("hub:noua")  # another worker, begun a moment before it was made
    three = of()
    assert three.level("hub:noua") == "team" and json.loads((tmp_path / "n.json").read_text())["hub:noua"] == "game:voievodate"
    known["hub:noua"] = room
    assert three.level("hub:noua") == "game:voievodate" and three.zone("hub:noua") == "voievodate"
    # one made is never another's: neither by the table's word for its address, nor in a space nobody knows
    known["hub:taverna"] = {**room, "audience": "team"}
    assert (of().row("hub:taverna")["level"], of().zone("hub:taverna")) == ("team:voievodate", "voievodate")
    known["hub:pierduta"] = {**room, "space": "alt-joc"}
    assert (of().level("hub:pierduta"), of().zone("hub:pierduta")) == ("team", "")
    assert not one.wider({"from": "hub:noua", "to": "hub:cancelaria-voievodate"}) and one.wider({"from": "hub:noua", "to": "hub:principate"})


def test_a_place_of_one_game_is_said_so_in_the_table(tmp_path):
    line = 'level: "game:voievodate", game: voievodate}'
    with pytest.raises(Exception, match="there is no game 'altul'"):
        site_with(tmp_path, lambda s: s.replace(line, line.replace("game: voievodate}", "game: altul}"), 1))


def test_the_role_that_rests_or_ends_keeps_no_rooms(app, new):  # noqa: F811
    from test_team import told

    b = open_first(new(role="keeper"))
    b.get(ROOMS)
    told(b, "moderator")
    b.step().get(ROOMS, 404)
    told(b, "keeper"), b.step().get(ROOMS)
    told(b, SILENT, after=65)
    assert b.c.get(ROOMS).status_code in (303, 401, 404)
    TOLD["voievodate-alfa", b.letter * 43] = "none"


def test_the_problems_word_is_not_lit_by_a_room(fresh):
    app, _owner, player = fresh
    (page,) = problem(app, (1, "Poarta scârțâie", "Tare."))
    assert menu(player.get(page).text)[1] == ["Probleme"]
