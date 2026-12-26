"""The site in a workspace of its own, a browser on it, and a game's word for a player (the note its world
would send back: vouch's own tests have both ends)."""

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from nest_auth import let_enrol
from nest_auth.permissions import grant
from nest_auth.sessions import create_user
from nest_vouch import notes
from paths import APPLICATION

from nest import create_app

KEY, PASSWORD, ADDRESS = "k" * 40, "a-long-passphrase-9", "https://playhub.ro"

PANEL_PASSWORD = "o parola numai de panou"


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

    def player(self, number, name, world="voievodate-alfa", next="/"):
        """In with an account of a game: its number there, and the name chosen here (once)."""
        begun = self.get(f"/intra/start/{world}?next={next}", 303).headers["location"]
        state = parse_qs(urlsplit(begun).query)["state"][0]
        note = notes.make(KEY, iss=world, aud="playhub", sub=str(number) * 43, state=state)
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

    def helps(self, role, scope):
        """Given a role in a part of the site, and the panel opened on this browser: without that step no right of the team holds."""
        me = self.me()
        grant(self.db, me, role, scope)
        self.nest.module_state["auth"]["matrix"].forget(me)
        let_enrol(self.db, self.c.cookies["nest_session"])
        assert self.post("/cont/panel/password", new=PANEL_PASSWORD, again=PANEL_PASSWORD).status_code == 303
        return self

    def me(self):
        """The account's number."""
        from sqlalchemy import text

        name = re.search(r'class="me"[^>]*>.*?<span dir="auto">([^<]*)', self.get("/").text)[1]
        with self.db.session() as s:
            return s.scalar(text("SELECT id FROM auth_user WHERE name = :n"), {"n": name})


def make(workspace, **environ):
    return create_app(APPLICATION, environ={
        "NEST_APP_WORKSPACE": str(workspace), "NEST_ENV": "production", "NEST_MIGRATE": "auto", "NEST_SECRET_KEY": "p" * 60,
        "NEST_PLAYHUB__PLAYHUB_SITE__ASK_WORLDS": "false", "NEST_PLAYHUB__VOUCH__KEYS": f"voievodate-alfa={KEY}", **environ})  # fmt: skip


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
