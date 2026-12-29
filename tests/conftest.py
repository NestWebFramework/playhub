"""The site in a workspace of its own, a browser on it, and a game's word for a player (the note its world
would send back: vouch's own tests have both ends)."""

import hashlib
import os
import re
from contextlib import contextmanager
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from nest_auth import entrust, let_enrol
from nest_auth.sessions import create_user
from nest_releases import net
from nest_vouch import notes
from nest_vouch import service as vouch
from paths import APPLICATION

from nest import create_app

KEY, PASSWORD, ADDRESS = "k" * 40, "a-long-passphrase-9", "https://playhub.ro"

PANEL_PASSWORD = "o parola numai de panou"
WORLDS = {"voievodate": "voievodate-alfa", "principate": "principate", "republici": "republici"}  # each game's site
# The three games open, each with its key, and each one's word for its own team
THREE = {
    "NEST_PLAYHUB__VOUCH__KEYS": ", ".join(f"{w}={KEY}" for w in WORLDS.values()),
    "NEST_PLAYHUB__VOUCH__VOUCH_FROM": "; ".join(f"{w} | {g.capitalize()} | https://{g}.example/ask | on" for g, w in WORLDS.items()),
    "NEST_PLAYHUB__VOUCH__ROLES_FROM": "; ".join(f"{w} | game:{g} | keeper, moderator, editor" for g, w in WORLDS.items()),
}  # fmt: skip
TOLD: dict[tuple[str, str], str] = {}  # (world, member): the word its server answers with now; SILENT: none comes
SILENT = "-"


@pytest.fixture(autouse=True, scope="session")
def games():
    """The games' own servers, asked what somebody of their team is there: only by PlayHub's signed question about them."""
    real = net.get

    def get(address, *, also=None, **more):
        member = (also or {}).get(notes.MEMBER)
        if member is None:
            return real(address, also=also, **more)
        path = urlsplit(address).path
        whose = [w for w in WORLDS.values() if notes.called(KEY, also[notes.HEADER], to=w, path=path, about=member)]
        assert len(whose) == 1, address
        said = TOLD.get((whose[0], member), "none")
        if said == SILENT:
            raise net.Refused("It is too slow.")
        return SimpleNamespace(body=said.encode())

    with pytest.MonkeyPatch.context() as m:
        m.setattr(net, "get", get)
        yield


def sub_of(number):
    """A player's number as the game's notes say it: 43 characters, each player's own."""
    return str(number) * 43 if len(str(number)) == 1 else (f"{number}_" * 43)[:43]


class Browser:
    def __init__(self, app):
        self.app, self.nest = app, app.state.nest
        self.db = self.nest.bindings.get("nest.db")
        self.c = TestClient(app, base_url=ADDRESS, follow_redirects=False)

    def another(self):
        return Browser(self.app)

    def get(self, url, status=200, **headers):
        r = self.c.get(url, headers={"accept": "text/html", **headers})
        assert r.status_code == status, (url, r.status_code)
        return r

    def post(self, url, **data):
        self.c.get("/healthz")
        return self.c.post(url, data={"csrf_token": self.c.cookies["nest_csrf"], **data})

    def player(self, number, name, world="voievodate-alfa", next="/", role=""):
        """In with an account of a game: its number there, and the name chosen here (once). ``role``: the word the game
        tells of them, now and when it is asked."""
        self.letter = number
        if role:
            TOLD[world, sub_of(number)] = role
        self.nest.module_state["vouch"]["starts"].clear("vouch-start|testclient")  # (all of them come from one address)
        begun = self.get(f"/intra/start/{world}?next={next}", 303).headers["location"]
        state = parse_qs(urlsplit(begun).query)["state"][0]
        note = notes.make(KEY, iss=world, aud="playhub", sub=sub_of(number), state=state, role=role)
        r = self.get(f"/intra/back?t={note}", 303)
        if r.headers["location"] == "/intra/name":
            r = self.post("/intra/name", name=name)
        assert r.status_code == 303, re.sub(r"<[^>]+>|\s+", " ", r.text)[-2500:]
        self.landed = r.headers["location"]
        return self

    def team(self, email="echipa@example.ro", name="Paznicul"):
        create_user(self.db, email, PASSWORD, name=name, roles=("admin",))
        assert self.post("/cont/login", email=email, password=PASSWORD).status_code == 303
        return self

    def helps(self, role, scope=""):
        """In a role, and the panel opened on this browser: without that step no right of the team holds. In a game's zone it is the
        game that tells it, as they come in from there; everywhere (PlayHub's keeper) it is given here."""
        me = self.me()
        if scope:
            world = WORLDS[scope.removeprefix("game:")]
            if vouch.account_of(self.db, world, self.letter * 43) is None:
                vouch.link(self.db, world, self.letter * 43, me)
            self.player(self.letter, "", world, role=role)
        else:
            entrust(self.nest, self.db, me, {(role, "")})
            let_enrol(self.db, self.c.cookies["nest_session"])
        return self.step()

    def step(self):
        """The panel's own step: its password set, or given where it has one."""
        r = self.post("/cont/panel/password", new=PANEL_PASSWORD, again=PANEL_PASSWORD)
        if r.status_code != 303:
            r = self.post("/cont/panel", password=PANEL_PASSWORD)
        assert r.status_code == 303, re.sub(r"<[^>]+>|\s+", " ", r.text)[-600:]
        return self

    def me(self):
        """The account's number."""
        from sqlalchemy import text

        name = re.search(r'class="me"[^>]*>.*?<span dir="auto">([^<]*)', self.get("/").text)[1]
        with self.db.session() as s:
            return s.scalar(text("SELECT id FROM auth_user WHERE name = :n"), {"n": name})


def database(workspace):
    """Where the tests' data is: a file in the workspace, or with ``PLAYHUB_TEST_POSTGRES`` (a server's address, no
    database in it) a database of its own there, the same each time the site of that workspace is started."""
    server = os.environ.get("PLAYHUB_TEST_POSTGRES", "").rstrip("/")
    if not server:
        return {}
    import psycopg

    name = os.environ.get("PLAYHUB_TEST_PREFIX", "t") + "_" + hashlib.sha256(str(workspace).encode()).hexdigest()[:24]
    with psycopg.connect(f"{server}/postgres", autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            c.execute(f"CREATE DATABASE {name}")
    return {"NEST_BIND__NEST_DB": "db-postgres", "NEST_PLAYHUB__DB_POSTGRES__URL": f"{server}/{name}"}


def tables(s):
    """The names of the tables of the tests' database, whichever it is."""
    from sqlalchemy import inspect

    return [t for t in inspect(s.connection()).get_table_names() if not t.startswith("sqlite_")]


def earlier(s, table, column, whose, number, days=5):
    """A moment of somebody's rows, as if it were so many days before."""
    from sqlalchemy import text

    moved = f"{column} - interval '{days} days'" if s.get_bind().dialect.name == "postgresql" else f"datetime({column}, '-{days} days') || '.000000'"
    s.execute(text(f"UPDATE {table} SET {column} = {moved} WHERE {whose} = :i"), {"i": number})


@contextmanager
def unguarded(s):
    """The audit log's triggers, which refuse a change, off meanwhile."""
    from sqlalchemy import text

    if s.get_bind().dialect.name == "postgresql":
        s.execute(text("ALTER TABLE auth_audit DISABLE TRIGGER USER"))
        yield
        s.execute(text("ALTER TABLE auth_audit ENABLE TRIGGER USER"))
        return
    kept = dict(s.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND name LIKE '%audit%'")).all())
    for name in kept:
        s.execute(text(f"DROP TRIGGER {name}"))
    yield
    for sql in kept.values():
        s.execute(text(sql))


def next_account(s, number):
    """The next account made gets a number after this one."""
    from sqlalchemy import text

    if s.get_bind().dialect.name == "postgresql":
        s.execute(text("SELECT setval(pg_get_serial_sequence('auth_user', 'id'), :n)"), {"n": number})
        return
    s.execute(text("INSERT INTO sqlite_sequence (name, seq) SELECT 'auth_user', 0 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'auth_user')"))
    s.execute(text("UPDATE sqlite_sequence SET seq = :n WHERE name = 'auth_user'"), {"n": number})


def make(workspace, **environ):
    return create_app(APPLICATION, environ={
        "NEST_APP_WORKSPACE": str(workspace), "NEST_ENV": "production", "NEST_MIGRATE": "auto", "NEST_SECRET_KEY": "p" * 60,
        "NEST_PLAYHUB__PLAYHUB_SITE__ASK_WORLDS": "false", "NEST_PLAYHUB__VOUCH__KEYS": f"voievodate-alfa={KEY}",
        **database(workspace), **environ})  # fmt: skip


def seeded(app):
    """What a first start puts in place, done now (a running site does it apart from its pages)."""
    app.state.nest.module_state["playhub-site"]["first_start"]()
    app.state.nest.module_state["playhub-issues"]["first_start"]()
    app.state.nest.module_state["proposals"]["adopt"]()
    return app


def problem(app, *rows, game="voievodate", site="voievodate-alfa"):
    """What a game told of last, all of it: (its number there, a title, its text) for each. The pages of the ones not taken back."""
    import json
    import sys

    host = app.state.nest.module_state["playhub-issues"]["reader"].host
    reader = sys.modules[type(host.state["reader"]).__module__]
    told = [{"id": n, "kind": "bug", "title": {"ro": title}, "text": body, "status": "new", "sent": "2026-12-20"} for n, title, body in rows]
    reader.service.take(host, reader.Source(site, "/jalbe", game), reader.page(json.dumps({"format": 1, "issues": told}).encode()).ones)
    with app.state.nest.bindings.get("nest.db").session() as s:
        from sqlalchemy import text

        found = s.execute(text("SELECT id FROM playhub_issues_problem WHERE source = :s AND NOT gone ORDER BY number"), {"s": site}).scalars()
        return [f"/jocuri/{game}/probleme/{i}/" for i in found]


def propose(b, title, body="vorbe", game="voievodate", **more):
    """An idea of a player's: its page."""
    r = b.post(f"/jocuri/{game}/propuneri/new", title=title, body=body, anyway="1", **more)
    assert r.status_code == 303, (r.status_code, re.sub(r"<[^>]+>|\s+", " ", r.text)[-300:])
    return r.headers["location"]


def topic_of(b, page):
    """The number of the forum's topic a proposal is talked about in."""
    from sqlalchemy import text

    with b.db.session() as s:
        return s.scalar(text("SELECT topic_id FROM proposals_proposal WHERE id = :n"), {"n": int(page.rstrip("/").rsplit("/", 1)[1])})


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return seeded(make(tmp_path_factory.mktemp("playhub")))


@pytest.fixture
def site(app):
    return Browser(app)
