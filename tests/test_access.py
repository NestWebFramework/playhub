"""Who opens what: every address of the site, for every role in every zone. The table below was written from what was approved
(the drawings' "Ce poate fiecare"), not from the code: each line is allowed to some and, to the others, not there (404 in the
panel and for a place they may not read; 403 for an act on what they do read). An address of the application with no line here
fails, so that whoever adds one says who it is for.

The roles in a game are those the game tells of, as in life: each such person comes in by a note of that game. Only the owner
and PlayHub's keeper are made here. Two more stand for how such a role ends: the game took it away, the game is silent."""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import nest_admin.settings
import nest_auth.web
import nest_contact.web
import pytest
from conftest import PASSWORD, SILENT, THREE, TOLD, Browser, make, problem, seeded
from nest_auth import held_by
from nest_auth.models import Grant
from nest_auth.sessions import create_user
from nest_chat import service as chat
from nest_contact.models import Message
from nest_forum import community, moderation, talk
from nest_forum import service as forum
from nest_hub import keeping
from nest_meetings import service as meetings
from nest_messages import pairs
from nest_messages.models import Conversation, Shown
from nest_proposals import service as proposals
from nest_vouch import service as vouch
from nest_vouch.models import Identity
from sqlalchemy import func, select, update
from test_team import BUSY, words

PANEL = "/admin/playhub-team"
ZONES = ("comun", "voievodate", "principate", "republici")
ALL = "*"
STOPPED = {"comun": "Oprea", "voievodate": "Vlaicu", "principate": "Pahomie", "republici": "Romulus"}  # who may not write there
# --- who there is: the roles as they are given, each in every zone it may be held in ---------------------------------
PEOPLE = {
    "vizitator": None,
    "membru": set(),
    "proprietar": {("proprietar", ALL)},
    "ingrijitor": {("ingrijitor", ALL)},
    **{f"ingrijitor-joc la {z}": {("ingrijitor-joc", z)} for z in ZONES[1:]},
    **{f"moderator la {z}": {("moderator", z)} for z in ZONES[1:]},
    **{f"redactor la {z}": {("redactor", z)} for z in ZONES[1:]},
    "moderator la voievodate, redactor la principate": {("moderator", "voievodate"), ("redactor", "principate")},
    "ingrijitor, panoul nedeschis": set(),  # a role, but not the panel's own step on this device: a member's rights
    "proprietar, venit din joc": set(),  # the owner's account, come in by the game alone, which says they keep it: the same
    "ingrijitor-joc, panoul nedeschis": set(),  # the game told the role, the panel's step was not taken: the same
    "ingrijitor-joc, jocul tace": set(),  # it was open; the game has not answered for longer than the role holds
    "ingrijitor-joc, luat din joc": set(),  # it was open; the game took the role away: a member like any
}
ASLEEP = "ingrijitor, panoul nedeschis"
FROM_A_GAME = "proprietar, venit din joc"
TOLD_ASLEEP, SILENCE, ENDED = "ingrijitor-joc, panoul nedeschis", "ingrijitor-joc, jocul tace", "ingrijitor-joc, luat din joc"
SHUT = (ASLEEP, FROM_A_GAME, TOLD_ASLEEP, SILENCE)
IN_AUTH = {"ingrijitor": "keeper", "ingrijitor-joc": "keeper", "moderator": "moderator", "redactor": "editor"}

# --- what each role may ------------------------------------------------------------------------------------------------
NOBODY: set[str] = set()
OWNER = {"proprietar"}
EVERYWHERE = OWNER | {"ingrijitor"}  # what is asked of all of PlayHub at once
LETTERS = EVERYWHERE | {"ingrijitor-joc"}  # what is written to us from Scrie-ne
JUDGE = LETTERS | {"moderator"}  # reports, hiding, stopping, the team's rooms
WRITE = LETTERS | {"redactor"}  # news
KEEP = LETTERS  # the rooms: made, renamed, moved, closed
MOVE = LETTERS  # a proposal's next step and all about it, the documents not published yet, a topic's status: the keepers', no moderator's
TEAM = JUDGE | WRITE


@dataclass(frozen=True)
class Road:
    line: str  # METHOD /the/address/{as}/{the:code} says it
    who: set[str]
    at: str = ""  # what is asked for, one made in each zone (World.make); "": nothing of a zone
    form: dict = field(default_factory=dict)  # a form not whole does nothing: allowed is then a 400, and all may be asked in turn
    used: bool = False  # what was asked for is spent once it was allowed
    seen: bool = False  # what it is about is read by every member: the act alone is refused, with 403
    own: bool = False  # asked of the forum's own boards alone: a proposal's topic is not moved, joined or put on a board there

    @property
    def zones(self) -> tuple[str, ...]:
        if not self.at or self.at in OF_NO_ZONE:
            return ("",)
        return (ZONES[:2] if self.own else
                ("voievodate",) if "problem" in self.at else ZONES)  # fmt: skip


SHELF = {"comun": "playhub"}  # whose ideas a zone's proposals are: the common zone's are for PlayHub itself
OF_NO_ZONE = ("private report", "member")  # nobody's place: what a role held in a part of PlayHub does not open
WHY = {"why": "regula 1"}
PROPOSALS, PROBLEMS = "/jocuri/{shelf}/propuneri", "/jocuri/{game}/probleme"
ROADS = [
    Road("GET /admin/", TEAM),
    Road("GET /cont/panel", TEAM),
    # the reports, those stopped, the history
    Road("GET /admin/playhub-team/", TEAM),  # who answers no reports is led to their news
    Road("GET /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "room report"),
    Road("GET /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "forum report"),
    Road("POST /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "room report"),
    Road("POST /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "room report", {"what": "hide", **WHY}, used=True),
    Road("POST /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "room report", {"what": "stop", "hours": "24", **WHY}, used=True),
    Road("POST /admin/playhub-team/sesizari/{kind}/{item:int}", JUDGE, "forum report", {"what": "nothing"}, used=True),
    Road("GET /admin/playhub-team/opriti", JUDGE),
    Road("POST /admin/playhub-team/opriti/{user_id:int}", JUDGE, "stopped", WHY, used=True),
    Road("GET /admin/playhub-team/istoric", TEAM),
    # the private messages somebody reported, the members' icons
    Road("GET /admin/messages/", EVERYWHERE),
    Road("POST /admin/messages/{shown_id:int}", EVERYWHERE, "private report", {"do": "hide", **WHY}, used=True),
    Road("GET /admin/avatars/", EVERYWHERE),
    Road("POST /admin/avatars/", EVERYWHERE, "member", WHY),
    # the proposals: read by the members (test_zones.py); moved along, and their documents, by the keepers alone
    Road("GET /admin/playhub-team/propuneri", MOVE),
    Road(f"GET {PROPOSALS}/document", MOVE, "shelf"),
    Road(f"POST {PROPOSALS}/document", MOVE, "shelf"),
    Road(f"GET {PROPOSALS}/tags", MOVE, "shelf"),
    Road(f"POST {PROPOSALS}/tags", MOVE, "shelf"),
    Road(f"GET {PROPOSALS}/{{number:int}}/", MOVE, "draft"),
    Road(f"GET {PROPOSALS}/{{number:int}}/read", MOVE, "draft"),
    Road(f"GET {PROPOSALS}/{{number:int}}/file/{{v:int}}", MOVE, "draft"),
    Road(f"GET {PROPOSALS}/{{number:int}}/document", MOVE, "draft"),
    Road(f"POST {PROPOSALS}/{{number:int}}/document", MOVE, "draft", {"title": ""}),
    Road(f"POST {PROPOSALS}/{{number:int}}/publish", MOVE, "draft", used=True),
    Road(f"POST {PROPOSALS}/{{number:int}}/delete", MOVE, "draft", used=True),
    Road(f"POST {PROPOSALS}/{{number:int}}/step", MOVE, "proposal", {"step": "seen"}, used=True),
    Road(f"POST {PROPOSALS}/{{number:int}}/sort", MOVE, "proposal"),
    Road(f"POST {PROPOSALS}/{{number:int}}/join", MOVE, "proposal"),
    Road(f"POST {PROPOSALS}/{{number:int}}/poll", MOVE, "proposal"),
    Road(f"GET {PROPOSALS}/{{number:int}}/", JUDGE, "hidden proposal"),
    Road(f"GET {PROPOSALS}/{{number:int}}/read", NOBODY, "hidden proposal"),  # an idea has no document
    # the problems: their steps are given in the game
    Road(f"GET {PROBLEMS}/{{number:int}}/", JUDGE, "hidden problem"),
    Road(f"POST {PROBLEMS}/{{number:int}}/ascunde", JUDGE, "problem", WHY),
    # the news
    Road("GET /admin/playhub-team/noutati", WRITE),
    Road("GET /admin/playhub-team/noutati/nou", WRITE),
    Road("POST /admin/playhub-team/noutati/nou", WRITE, "zone"),
    Road("GET /admin/playhub-team/noutati/{number:int}", WRITE, "news"),
    Road("POST /admin/playhub-team/noutati/{number:int}", WRITE, "news", {"title": ""}),
    Road("POST /admin/playhub-team/noutati/{number:int}/scoate", WRITE, "news", used=True),
    # the rooms, each in its zone
    Road("GET /admin/playhub-team/camere", KEEP),
    Road("GET /admin/playhub-team/camere/zona/{zone}/noua", KEEP, "zone of rooms"),
    Road("POST /admin/playhub-team/camere/zona/{zone}/noua", KEEP, "zone of rooms"),
    Road("GET /admin/playhub-team/camere/{slug}", KEEP, "made room"),
    Road("GET /admin/playhub-team/camere/{slug}", KEEP, "team room"),
    Road("POST /admin/playhub-team/camere/{slug}", KEEP, "made room", {"title": ""}),
    Road("POST /admin/playhub-team/camere/{slug}/muta", KEEP, "made room", {"way": "up"}),
    Road("POST /admin/playhub-team/camere/{slug}/fixat", KEEP, "made room"),  # with nothing written: asked again
    Road("POST /admin/playhub-team/camere/{slug}/inchide", KEEP, "made room", used=True),
    Road("POST /admin/playhub-team/camere/{slug}/deschide", KEEP, "closed room", used=True),
    # the meetings: made, changed and called off, each in its zone; who comes is each member's own (THEIRS)
    Road("GET /admin/playhub-team/intalniri", LETTERS),
    Road("GET /intalniri/new", LETTERS),  # which zones it offers: test_meetings.py
    Road("POST /intalniri/new", LETTERS),
    Road("GET /intalniri/{number:int}/edit", LETTERS, "meeting"),
    Road("POST /intalniri/{number:int}/edit", LETTERS, "meeting"),
    Road("POST /intalniri/{number:int}/cancel", LETTERS, "meeting"),
    # the people of the team
    Road("GET /admin/playhub-team/drepturi", OWNER),
    Road("GET /admin/playhub-team/echipa", OWNER),
    Road("GET /admin/playhub-team/echipa/numeste", OWNER),
    Road("POST /admin/playhub-team/echipa/numeste", OWNER),
    Road("GET /admin/playhub-team/echipa/{user_id:int}", OWNER, "helper"),
    Road("POST /admin/playhub-team/echipa/{user_id:int}/retrage", OWNER, "called", used=True),
    Road("POST /admin/playhub-team/echipa/{user_id:int}/din-nou", OWNER, "helper"),
    Road("POST /admin/playhub-team/echipa/{user_id:int}/scoate", OWNER, "helper", used=True),
    # the letters from Scrie-ne
    Road("GET /admin/contact/", LETTERS),
    Road("GET /admin/contact/{message_id:int}", LETTERS, "letter"),
    Road("POST /admin/contact/{message_id:int}/status", LETTERS, "letter", {"status": "delete"}, used=True),
    Road("GET /admin/contact/{message_id:int}", OWNER, "private letter"),
    Road("POST /admin/contact/{message_id:int}/status", OWNER, "private letter", {"status": "delete"}, used=True),
    Road("GET /admin/contact/{message_id:int}/photos/{photo_id:int}", NOBODY, "letter"),  # the form takes none
    Road("POST /admin/contact/{message_id:int}/photos/{photo_id:int}", NOBODY, "letter"),
    # the chat's own page of the panel: it leads to the reports, and asks what they ask
    Road("GET /admin/chat/", EVERYWHERE),
    Road("POST /admin/chat/{message_id:int}", EVERYWHERE, "room report", {"do": "keep"}, used=True),
    Road("POST /admin/chat/mute/{message_id:int}", EVERYWHERE, "room report", {"hours": "1"}),
    Road("POST /admin/chat/unmute/{user_id:int}", EVERYWHERE, "stopped"),
    # in the rooms
    Road("GET /discutii/{slug}", JUDGE, "team room"),
    Road("GET /discutii/{slug}/lines", JUDGE, "team room"),
    Road("POST /discutii/{slug}", JUDGE, "team room", {"body": "între noi"}),
    Road("POST /discutii/{slug}/read", JUDGE, "team room", {"upto": "1"}),
    Road("GET /_nest/events", JUDGE, "live team room"),
    *(Road(line, JUDGE, "made team room", form) for line, form in (("GET /discutii/{slug}", {}), ("GET /discutii/{slug}/lines", {}),
                                                                   ("POST /discutii/{slug}", {"body": "între noi"}))),
    Road("GET /_nest/events", JUDGE, "live made team room"),
    Road("GET /discutii/{slug}/m/{message_id:int}", JUDGE, "team message"),
    Road("POST /discutii/{slug}/m/{message_id:int}", JUDGE, "team message", {"do": "hide", **WHY}, used=True),
    Road("POST /discutii/{slug}/m/{message_id:int}", JUDGE, "message", {"do": "hide", **WHY}, used=True, seen=True),
    Road("POST /discutii/{slug}/m/{message_id:int}", JUDGE, "message", {"do": "mute", "hours": "1", **WHY}, seen=True),
    Road("GET /discutii/reports", JUDGE),
    Road("POST /discutii/reports", JUDGE, "report to keep", used=True),
    # on the forum
    Road("GET /forum/reports", JUDGE),
    Road("POST /forum/reports/{post_id:int}/keep", JUDGE, "post", seen=True),
    Road("POST /forum/{slug}/boards", OWNER, "board", seen=True, own=True),
    Road("GET /forum/t/{topic_id:int}/{slug}", JUDGE, "hidden topic"),
    Road("GET /forum/t/{topic_id:int}", JUDGE, "hidden topic"),
    Road("GET /forum/api/t/{topic_id:int}", JUDGE, "hidden topic"),
    Road("POST /forum/t/{topic_id:int}/moderate", JUDGE, "topic", {"action": "hide", **WHY}, used=True, seen=True),
    Road("POST /forum/t/{topic_id:int}/status", MOVE, "topic", seen=True),
    Road("POST /forum/t/{topic_id:int}/move", JUDGE, "topic", seen=True, own=True),
    Road("POST /forum/t/{topic_id:int}/merge", JUDGE, "topic into itself", seen=True, own=True),
    Road("POST /forum/t/{topic_id:int}/poll", JUDGE, "topic", seen=True),
    Road("GET /forum/t/{topic_id:int}/poll/edit", JUDGE, "topic", seen=True),
    Road("POST /forum/t/{topic_id:int}/poll/edit", JUDGE, "topic", seen=True),
    Road("GET /forum/p/{post_id:int}/edit", JUDGE, "post"),
    Road("POST /forum/p/{post_id:int}/edit", JUDGE, "post", {"body": ""}),
    Road("GET /forum/p/{post_id:int}/history", JUDGE, "post", seen=True),
    Road("POST /forum/p/{post_id:int}/hide", JUDGE, "post", {"hidden": "1", **WHY}, used=True, seen=True),
    Road("POST /forum/u/{user_id:int}/mute", JUDGE, "writer of a post", seen=True),
    Road("POST /forum/u/{user_id:int}/unmute", JUDGE, "stopped", used=True, seen=True),
]

# The other pages of the panel, of Nest and its modules: the owner's alone.
GONE = "/admin/auth/new"  # among them an account for the panel alone: nobody makes one here, the owner neither (roles_by_hand)
OWNERS = """
GET /admin/settings | GET /admin/settings/themes | GET+POST /admin/settings/{owner} | GET /admin/modules | GET /admin/modules/registry
GET /admin/modules/_change | POST /admin/modules/update-all | POST /admin/modules/add | POST /admin/modules/{name}/place-menu
GET /admin/modules/{name} | POST /admin/modules/{name}/version | POST /admin/modules/{name}/migrate | POST /admin/modules/{name}/{action}
GET /admin/themes/regions | POST /admin/themes/regions/add | POST /admin/themes/regions/{region}/{index:int} | GET /admin/themes
POST /admin/themes/{name}/use | GET /admin/themes/{name}/preview | GET+POST /admin/languages | GET+POST /admin/content/menus
GET+POST /admin/content/menus/{menu_id:int} | POST /admin/content/menus/{menu_id:int}/items | POST /admin/content/menus/items/{item_id:int}
POST /admin/content/menus/items/{item_id:int}/move | POST /admin/content/menus/items/{item_id:int}/delete | GET /admin/content/
GET /admin/content/media.json | POST /admin/content/media | GET /admin/content/taxonomies/{taxonomy}
GET+POST /admin/content/taxonomies/{taxonomy}/{term_id:int} | POST /admin/content/taxonomies/{taxonomy}/new
POST /admin/content/taxonomies/{taxonomy}/{term_id:int}/delete | GET /admin/content/entries/{entry_id:int} | GET /admin/content/terms/{term_id:int}
GET /admin/content/{type_name} | GET+POST /admin/content/{type_name}/new | GET+POST /admin/content/{type_name}/{entry_id:int}
GET /admin/content/{type_name}/{entry_id:int}/versions/{revision_id:int}
POST /admin/content/{type_name}/{entry_id:int}/versions/{revision_id:int}/restore | GET /admin/content/{type_name}/trash
POST /admin/content/{type_name}/{entry_id:int}/untrash | POST /admin/content/{type_name}/{entry_id:int}/purge
POST /admin/content/{type_name}/trash/empty | POST /admin/content/{type_name}/{entry_id:int}/delete | GET /admin/forum/ | POST /admin/forum/boards
GET /admin/playhub-team/forum | GET+POST /admin/playhub-team/forum/zona/{zone}/noua | GET+POST /admin/playhub-team/forum/{slug} | POST /admin/playhub-team/forum/{slug}/muta
GET+POST /admin/forum/boards/{slug} | POST /admin/forum/boards/{slug}/moderators | POST /admin/forum/boards/{slug}/archive
GET+POST /admin/forum/boards/{slug}/delete | POST /admin/forum/topics/{topic_id:int}/archive | GET+POST /admin/forum/topics/{topic_id:int}/delete
GET /admin/releases/ | POST /admin/releases/read | GET /admin/translations/ | GET+POST /admin/translations/{subject}/{owner_id}
GET /admin/translations/export | POST /admin/translations/import | POST /admin/seo/suggest | GET /admin/seo/ | POST /admin/seo/propose
GET /admin/seo/batch | POST /admin/seo/batch/preview | POST /admin/seo/batch/apply | POST /admin/seo/batch/undo | GET /admin/auth/
GET+POST /admin/auth/{user_id:int} | POST /admin/auth/{user_id:int}/sign-out | GET /admin/auth/team | GET+POST /admin/auth/new
POST /admin/auth/{user_id:int}/link | POST /admin/auth/{user_id:int}/staff | GET+POST /admin/auth/matrix | POST /admin/auth/{user_id:int}/grant
POST /admin/auth/{user_id:int}/grant/{grant_id:int}/delete | GET /admin/auth/audit | POST /admin/auth/audit.csv
POST /admin/auth/{user_id:int}/copy | POST /admin/auth/{user_id:int}/way | POST /admin/auth/{user_id:int}/passkey
"""

# What is anybody's, or a member's with their own things: no role gives any of it (the first: one's own look back as it was). Who reads which place by these: test_zones.py;
# the invitation, and the way into the panel: test_team.py.
THEIRS = """
GET /admin/themes/preview/stop
GET /assets/_bundle/{kind}.css | GET /healthz | GET /_nest/health | GET+POST /_nest/language | GET+POST /cont/login | GET+POST /cont/password
POST /cont/logout | GET /cont/account | POST /cont/account/name | POST /cont/account/password | POST /cont/account/sessions | GET+POST /cont/register
POST /chei/dispozitive/iesire-toate.json | GET /cont/handoff | POST /cont/panel | POST /cont/panel/password | GET+POST /cont/panel/way | POST /cont/panel/passkey | POST /cont/panel/undone
GET+POST /scrie-ne/ | GET /forum/recent | GET /forum/search
GET /forum/p/{post_id:int} | POST /forum/read | POST /forum/{slug}/read | GET /forum/ | GET /jocuri/{slug}/forum/ | GET /forum/{slug}/ | GET+POST /forum/{slug}/new
POST /forum/t/{topic_id:int}/reply | POST /forum/p/{post_id:int}/report | POST /forum/t/{topic_id:int}/follow | POST /forum/{slug}/follow
GET+POST /forum/notices | GET+POST /forum/settings | POST /forum/push | POST /forum/p/{post_id:int}/thanks | POST /forum/t/{topic_id:int}/support
POST /forum/t/{topic_id:int}/vote | GET /forum/u/{user_id:int} | GET /forum/api/b/{slug} | POST /forum/api/t/{topic_id:int}/reply
POST /forum/api/b/{slug}/new | POST /forum/api/p/{post_id:int}/thanks | GET /discutii/ | GET+POST /discutii/blocked | GET /chei/ | GET /chei
GET+POST /chei/cheie | POST /chei/nou | GET /chei/cont | POST /chei/cont/date | GET+POST /chei/cont/sterge | GET+POST /chei/invitatie
POST /chei/cheie/noua.json | POST /chei/cheie/oprire | POST /chei/cheie/salvata.json | POST /chei/cheie/salvata | POST /chei/dispozitive/iesire-toate
POST /chei/acces/inregistrare/optiuni | POST /chei/acces/inregistrare | GET+POST /chei/acces | POST /chei/acces/optiuni
POST /chei/acces/panou/optiuni | POST /chei/acces/panou | GET /manifest.webmanifest | GET /sw.js | GET /offline | GET /.well-known/assetlinks.json
GET /_releases/{name:path} | GET /media/{key:path} | GET /feed/ | GET /feed | GET /search | GET /sitemap.xml | GET /robots.txt | GET+POST /intra/ask
GET /intra/ | GET /intra | GET /intra/start/{slug} | GET /intra/back | GET+POST /intra/name | GET+POST /intra/have | GET+POST /intra/link
GET /intra/linked | POST /intra/unlink | POST /intra/waits | GET /intra/waiting | GET / | GET /jocuri/ | GET /jocuri/{slug}/ | GET /jocuri/{slug}/noutati/ | GET /noutati/ | GET /eu
POST /eu/semne | POST /eu/scrise | POST /eu/cont | GET+POST /eu/chemare | POST /eu/echipa/iesire
GET+POST /intra/join | GET+POST /intra/join/sure | GET /semn/ | POST /semn/another
GET /mesaje/ | GET+POST /mesaje/new | GET+POST /mesaje/settings | POST /mesaje/block | GET /mesaje/unread | GET /clopotel/ | GET /clopotel/unread | GET /membri/{number:int}/forum
GET /intalniri/ | GET /intalniri/{number:int} | POST /intalniri/{number:int}/come | GET+POST /mesaje/with/{other_id:int}
GET /mesaje/with/{other_id:int}/lines | POST /mesaje/with/{other_id:int}/read | POST /mesaje/with/{other_id:int}/delete
GET+POST /mesaje/with/{other_id:int}/report/{message_id:int} | GET /mesaje/{conversation_id:int} | POST /mesaje/{conversation_id:int}/delete
GET /jocuri/{shelf}/propuneri/ | GET /jocuri/{shelf}/propuneri/board | GET+POST /jocuri/{shelf}/propuneri/new | GET /jocuri/{shelf}/propuneri/alike
POST /jocuri/{shelf}/propuneri/{number:int}/support | POST /jocuri/{shelf}/propuneri/{number:int}/review
GET /jocuri/{game}/probleme/ | POST /jocuri/{game}/probleme/{number:int}/si-eu | POST /jocuri/{game}/probleme/{number:int}/din-nou
POST /eu/vazut | GET /membri/{number:int}/ | POST /membri/{number:int}/blocheaza
GET /discutii/{slug}/m/{message_id:int}/signs | GET /forum/p/{post_id:int}/shown | GET /forum/p/{post_id:int}/signs | POST /forum/p/{post_id:int}/sign
POST /mesaje/with/{other_id:int}/delete/{message_id:int} | POST /mesaje/{conversation_id:int}/delete/{message_id:int}
"""

# By a token of the server's, or another site's signed question, whoever is signed in.
BY_TOKEN = """
GET /intra/role | GET /intra/waits
GET /_agent/v1/status | GET /_agent/v1/events | GET /_agent/v1/check | GET /_agent/v1/actions | POST /_agent/v1/actions/{name}
GET /_agent/v1/backups | GET /_agent/v1/backups/{name} | GET /_agent/v1/
"""


def lines(text):
    """"GET+POST /a | GET /b" as {"GET /a", "POST /a", "GET /b"}."""
    pairs = [x.strip().split(" ", 1) for x in text.replace("\n", " | ").split(" | ") if x.strip()]
    return {f"{method} {path}" for methods, path in pairs for method in methods.split("+")}


def routes(found, within=None):
    """The application's routes, those of its modules too, as they are asked for."""
    for r in found:
        if hasattr(r, "effective_candidates"):
            yield from routes(r.effective_candidates(), r.include_context)
        elif hasattr(r, "compiled_path"):  # FastAPI since 0.168: the route itself, and where it was put
            yield from (f"{m} {within.path_for(r.original_route)}" for m in r.original_route.methods if m != "HEAD")
        elif getattr(r, "methods", None):
            yield from (f"{m} {r.path}" for m in r.methods if m != "HEAD")
        else:
            assert r.path.startswith("/assets/"), r.path  # the files of the look


class World:
    """The site with somebody of each kind, and what they ask for: made in a zone when first asked, again once used up."""

    def __init__(self, tmp):
        self.app = seeded(make(tmp, **BUSY, **THREE))
        self.nest = self.app.state.nest
        self.db = self.nest.bindings.get("nest.db")
        self.kept, self.n = {}, 0
        self.letters = iter("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
        self.writer, self.reader = self.member("Scriitorul"), self.member("Cititorul")
        self.writes, self.reads = self.writer.me(), self.reader.me()
        self.who = {key: self.person(n, key, held) for n, (key, held) in enumerate(PEOPLE.items())}
        self.owner = self.who["proprietar"]
        self.stopped = {z: self.member(STOPPED[z]).me() for z in ZONES}

    def member(self, name):
        b = Browser(self.app).player(next(self.letters), name)
        b.name = name
        return b

    def person(self, n, key, held):
        if held is None:
            return Browser(self.app)
        if key == "proprietar":
            return Browser(self.app).team(name="Paznicul")
        if key == FROM_A_GAME:
            letter = next(self.letters)
            number = create_user(self.db, "alta@example.ro", PASSWORD, name="Stapanul", roles=("admin",))
            vouch.link(self.db, "voievodate-alfa", letter * 43, getattr(number, "id", number))
            return Browser(self.app).player(letter, "Stapanul", role="keeper")
        b = self.member(f"Omul {n}")
        if key in (ASLEEP, TOLD_ASLEEP, SILENCE, ENDED):
            held = {("ingrijitor", ALL)} if key == ASLEEP else {("ingrijitor-joc", "voievodate")}
        self.give(b, held)
        if key in (ASLEEP, TOLD_ASLEEP):  # come in again, on another device
            return Browser(self.app).player(b.letter, "", role="" if key == ASLEEP else "keeper")
        if key in (SILENCE, ENDED):
            assert b.get("/admin/")
            TOLD["voievodate-alfa", b.letter * 43] = SILENT if key == SILENCE else "none"
            self.later(b.me(), 61)
        return b

    def give(self, b, held):
        """Their roles, each from where it comes: the games' by their notes, PlayHub's keeper here."""
        for role, zone in sorted(held):
            b.helps(IN_AUTH[role], "" if zone == ALL else self.scope(zone))

    def later(self, number, minutes):
        """The games not asked about somebody for so long, then asked."""
        with self.db.session() as s, s.begin():
            for g in s.scalars(select(Grant).where(Grant.user_id == number)):
                s.execute(update(Grant).where(Grant.id == g.id).values(until=g.until - timedelta(minutes=minutes)))
            for i in s.scalars(select(Identity).where(Identity.user_id == number, Identity.role_at.is_not(None))):
                i.role_at -= timedelta(minutes=minutes)
        self.nest.module_state["auth"]["matrix"].forget(number)
        self.nest.module_state["vouch"]["helpers"].opened({"user": number, "now": True})

    @staticmethod
    def scope(zone):
        return "zone:common" if zone == "comun" else f"game:{zone}"

    def ask(self, road, zone):
        """The address and the form for what the road is about, in this zone."""
        method, path = road.line.split(" ", 1)
        if road.at and (road.at, zone) not in self.kept:
            self.n += 1
            self.kept[road.at, zone] = self.make(road.at, zone)
        named, form = self.kept[road.at, zone] if road.at else ({}, {})
        for name, value in named.items():
            path = re.sub(rf"{{{name}(:int)?}}", str(value), path)
        assert "{" not in path, path
        return method, path + (f"?topic={form['topic']}" if road.at.startswith("live") else ""), {**form, **road.form}

    def idea(self, zone):
        """A member's idea for a game, and the topic it is talked about in."""
        state = self.nest.module_state["proposals"]
        shelf = state["shelves"][SHELF.get(zone, zone)]
        topic = talk.open_one(self.nest, proposals.board(state["host"], shelf), f"Ideea {self.n}", "vorbe", author_id=self.writes)
        return proposals.add_idea(self.db, shelf, f"Ideea {self.n}", topic.id, author_id=self.writes), topic

    def make(self, what, zone):
        """({a parameter of the address: its value}, {a field of the form: its value})."""
        room = "taverna" if zone == "comun" else zone
        team_room = "cancelaria" if zone == "comun" else f"cancelaria-{zone}"
        board = "firul-povestii" if zone == "comun" else "voievodate-ghiduri"
        if what in ("team room", "live team room"):
            return {"slug": team_room}, {"topic": f"hub.live.{team_room}"} if what.startswith("live") else {}
        if what == "zone of rooms":
            return {"zone": zone}, {}
        if what in ("made room", "closed room", "made team room", "live made team room"):
            audience = "team" if "team" in what else "space"
            slug = keeping.make(self.nest, "playhub" if zone == "comun" else zone, f"Camera {self.n}", audience=audience).slug
            if what == "closed room":
                keeping.close(self.nest, slug)
            return {"slug": slug}, {"topic": f"hub.live.{slug}"} if what.startswith("live") else {}
        if what in ("message", "team message", "room report", "report to keep"):
            slug = team_room if what == "team message" else room
            for scope in ("", self.scope(zone)):  # stopped for the one before
                chat.unmute(self.db, self.writes, scope)
            number = chat.say(self.db, f"hub.{slug}", f"u{self.writes}", "Scriitorul", f"vorba {self.n}", user_id=self.writes, limits=chat.Limits(per_minute=9999))["id"]
            if "message" in what:
                return {"slug": slug, "message_id": number}, {}
            assert chat.report(self.db, number, self.reads, "Jignire")
            return {"kind": "room", "item": number, "message_id": number}, {"keep": number} if what == "report to keep" else {}
        if what == "board":
            return {"slug": board}, {}
        if what in ("topic", "topic into itself", "hidden topic", "post", "writer of a post", "forum report"):
            if zone in ("principate", "republici"):  # no board of the forum's alone there yet: what is said of a proposal
                topic = self.idea(zone)[1]
                post = forum.post(self.db, community.opening_of(self.db, topic.id))
            else:
                topic, post = forum.start_topic(self.db, forum.board(self.db, board), self.writes, f"Subiectul {self.n}", "<p>vorbe</p>")
            community.open_poll(self.db, topic.id, "Da sau nu?", ["Da", "Nu"])
            if what == "hidden topic":
                forum.moderate_topic(self.db, topic.id, "hide")
            if what == "forum report":
                assert moderation.report(self.db, post.id, self.reads, "Jignire")
            named = {"topic_id": topic.id, "slug": topic.slug, "post_id": post.id, "user_id": self.writes, "kind": "forum", "item": post.id}
            return named, {"topic into itself": {"into": topic.id, **WHY}, "writer of a post": {"post": post.id, "hours": "1", **WHY}}.get(what, {})
        if what == "shelf":
            return {"shelf": SHELF.get(zone, zone)}, {}
        if what in ("proposal", "hidden proposal"):
            p, topic = self.idea(zone)
            if what == "hidden proposal":
                forum.moderate_topic(self.db, topic.id, "hide")
            return {"shelf": SHELF.get(zone, zone), "number": p.id}, {}
        if what == "draft":
            shelf = self.nest.module_state["proposals"]["shelves"][SHELF.get(zone, zone)]
            p = proposals.add_document(self.db, shelf, title=f"Ciorna {self.n}", form="html", body="<p>nespus</p>", question="", reviews=True, open_=True)
            return {"shelf": SHELF.get(zone, zone), "number": p.id, "v": 1}, {}
        if "problem" in what:
            page = problem(self.app, *((n, f"Problema {n}", "Nu merge.") for n in range(1, self.n + 1)))[-1]
            if what == "hidden problem":
                assert self.owner.post(page + "ascunde", **WHY).status_code == 303
            return {"game": zone, "number": int(page.rstrip("/").rsplit("/", 1)[1])}, {}
        if what == "private report":
            m = pairs.write(self.db, self.writes, self.reads, f"în privat {self.n}")
            assert self.reader.post(f"/mesaje/with/{self.writes}/report/{m.id}").status_code == 200
            with self.db.session() as s:
                return {"shown_id": s.scalar(select(func.max(Shown.id)))}, {}
        if what == "meeting":
            seen_by = "members" if zone == "comun" else zone
            starts = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=2)
            return {"number": meetings.make(self.db, seen_by, {"ro": f"Seara {self.n}"}, {}, starts=starts, minutes=60)}, {}
        if what == "member":
            return {}, {"account": self.writes}
        if what == "stopped":
            chat.mute(self.db, self.stopped[zone], 24, scope=self.scope(zone))
            moderation.mute(self.db, self.stopped[zone], 24, None, "", self.scope(zone))
            return {"user_id": self.stopped[zone]}, {"scope": self.scope(zone)}
        if what in ("letter", "private letter"):
            topic = {"comun": "playhub"}.get(zone, zone) if what == "letter" else ("ajut" if zone == "comun" else "datele-mele")
            with self.db.session() as s, s.begin():
                s.add(m := Message(topic=topic, body=f"{what} {self.n}, {zone}", name="", email=""))
                s.flush()
                return {"message_id": m.id, "photo_id": 1}, {}
        zone_field = {"zone": "" if zone == "comun" else zone}
        if what == "zone":
            return {}, zone_field
        if what == "news":
            said = {"title": f"Vestea {self.n}", "body": "Un rând.", **zone_field}
            assert self.owner.post(f"{PANEL}/noutati/nou", **said).status_code == 303
            newest = max(int(x) for x in re.findall(r"/noutati/(\d+)", self.owner.get(f"{PANEL}/noutati").text))
            return {"number": newest}, zone_field
        assert what in ("helper", "called"), what
        name = f"Ajutorul {(what, zone)}"
        if name not in self.kept:
            self.kept[name] = self.member(f"Ajutorul {len(self.kept)}")
        number = self.kept[name].me()
        if what == "helper":
            self.give(self.kept[name], {("ingrijitor", ALL) if zone == "comun" else ("moderator", zone)})
        else:
            called = self.owner.post(f"{PANEL}/echipa/numeste", nume=self.kept[name].name)
            assert called.status_code == 303, words(called.text)[-400:]
        return {"user_id": number}, {}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    w = World(tmp_path_factory.mktemp("access"))
    w.nest.broker.stream = lambda request, names: iter(("",))  # let to follow, a live page would never end
    return w


def allowed(held, road, zone):
    return any(role in road.who and (not road.at or where in (ALL, zone)) for role, where in held or ())


def asked(b, method, path, form):
    if method == "GET":
        return b.c.get(path, headers={"accept": "application/json" if "/api/" in path or "/lines" in path else "text/html"})
    return b.post(path, **form)


def refused(key, r, road=None, panel=False):
    """Whether it was refused as it should be to this one."""
    away = r.headers.get("location", "")
    if road is not None and road.at.startswith("live"):  # a script asks: nobody is sent anywhere
        return r.status_code == 403
    if key == "vizitator":  # to nobody known: come in first
        return r.status_code in (401, 404) or (r.status_code == 303 and away.startswith(("/cont/login", "/intra/")))
    if key in SHUT and road is not None and "/intalniri/" in road.line and r.status_code == 404:  # a zone their role does not reach
        return True
    if key in SHUT and panel:  # their role is theirs, on this device the panel is shut
        return r.status_code == 401 or (r.status_code == 303 and away.startswith("/cont/panel?"))
    return r.status_code == (403 if road is not None and road.seen else 404)


def opened(r):
    """Whether it did what was asked, or said what is wrong with the form: anything but a refusal."""
    away = r.headers.get("location", "")
    return r.status_code in (200, 301, 303, 400) and not away.startswith(("/cont/", "/intra/"))


def test_every_address_of_the_site_has_its_line(world):
    said = Counter({r.line for r in ROADS})
    for text in (OWNERS, THEIRS, BY_TOKEN):
        said.update(lines(text))
    assert not [line for line, n in said.items() if n > 1], "written in two places"
    there = set(routes(world.app.routes))
    assert len(there) > 250
    assert not sorted(there - set(said)), "say in this file who these are for"
    assert not sorted(set(said) - there), "these are no more"


@pytest.mark.parametrize("road", ROADS, ids=lambda r: f"{r.line} {r.at}".strip())
def test_each_road_opens_to_those_it_is_for_and_to_nobody_else(world, road):
    wrong = []
    for zone in road.zones:
        for key, held in sorted(PEOPLE.items(), key=lambda x: allowed(x[1], road, zone)):  # those refused first: they change nothing
            method, path, form = world.ask(road, zone)
            r, may = asked(world.who[key], method, path, form), allowed(held, road, zone)
            if key in SHUT and road.line == "GET /cont/panel":
                may = key != SILENCE  # there they open it; or read that their game does not answer
            silent = key == SILENCE and road.line == "GET /cont/panel" and r.status_code == 503
            if not (opened(r) if may else silent or refused(key, r, road, path.startswith(("/admin", "/intalniri")))):
                wrong.append(f"{key}, {zone or 'oriunde'}: {'allowed' if may else 'refused'} was expected, {r.status_code} {r.headers.get('location', '')} came")
            if may and road.used:
                world.kept.pop((road.at, zone), None)
    assert not wrong, "\n".join(wrong)


def test_the_other_pages_of_the_panel_are_the_owners(world, monkeypatch):
    """Each is refused for the role, not because nothing stands at a made up number: auth's own refusal is counted."""
    told, real = [], nest_auth.web.not_theirs

    def counted(request):
        told.append(request.url.path)
        return real(request)

    for module in (nest_auth.web, nest_admin.settings, nest_contact.web):
        monkeypatch.setattr(module, "not_theirs", counted)
    wrong = []
    for line in sorted(lines(OWNERS)):
        method, path = line.split(" ", 1)
        plain = "{" not in path
        path = re.sub(r"{\w+}", "none", re.sub(r"{\w+:int}", "999999", path))
        for key, held in PEOPLE.items():
            if key == "proprietar":
                if method == "GET" and plain and path not in ("/admin/modules/registry", "/admin/modules/_change"):  # (asks another site; needs what to change)
                    r = asked(world.owner, method, path, {})
                    if not (r.status_code == 404 if path == GONE else opened(r)):
                        wrong.append(f"{line}, {key}: {r.status_code}")
                continue
            before = len(told)
            r = asked(world.who[key], method, path, {})
            if not refused(key, r, panel=True) or (held and len(told) == before):
                wrong.append(f"{line}, {key}: {r.status_code}, {'refused for the role' if len(told) > before else 'not by the role'}")
    assert not wrong, "\n".join(wrong)


def test_the_people_of_the_table_have_their_roles_from_where_they_come(world):
    """As the table is asked with them: a game's by its word, in its zone alone; and what became of the two whose game is silent, or
    took it away."""
    in_auth = lambda held: {(IN_AUTH.get(r, "admin"), "" if z == ALL else world.scope(z)) for r, z in held}  # noqa: E731
    with world.db.session() as s:
        told = {(u, r, sc) for u, r, sc in s.execute(select(Grant.user_id, Grant.role, Grant.scope).where(Grant.source != ""))}
        assert not s.scalar(select(func.count(Grant.id)).where(Grant.source == ""))
    for key, held in PEOPLE.items():
        if held is None:
            continue
        number = world.who[key].me()
        theirs = {FROM_A_GAME: {("admin", "")}, ASLEEP: {("keeper", "")}, TOLD_ASLEEP: {("keeper", "game:voievodate")},
                  SILENCE: {("keeper", "game:voievodate")}}.get(key, in_auth(held))  # fmt: skip
        assert held_by(world.db, number) == theirs, key
        assert {(r, sc) for u, r, sc in told if u == number} == {h for h in theirs if h[1]}, key


def test_the_servers_own_addresses_open_to_nobody_signed_in(world):
    for line in lines(BY_TOKEN):
        method, path = line.split(" ", 1)
        for key, b in world.who.items():
            r = asked(b, method, path.replace("{name}", "none"), {})
            assert r.status_code in (401, 403, 404, 429), (line, key, r.status_code)


@pytest.mark.parametrize(("page", "at", "who"), [
    (f"{PANEL}/", "room report", JUDGE), (f"{PANEL}/", "forum report", JUDGE), (f"{PANEL}/opriti", "stopped", JUDGE),
    (f"{PANEL}/noutati", "news", WRITE), (f"{PANEL}/camere", "made room", KEEP), ("/admin/contact/", "letter", LETTERS), ("/admin/contact/", "private letter", OWNER),
])  # fmt: skip
def test_a_list_shows_what_is_ones_own_and_no_word_of_the_rest(world, page, at, who):
    road = Road(f"GET {page}", who, at)
    for zone in ZONES:
        world.ask(road, zone)
    for key, held in PEOPLE.items():
        if not held:
            continue
        r = world.who[key].c.get(page, headers={"accept": "text/html"})
        said = words(r.text) if r.status_code == 200 else ""
        for zone in ZONES:
            named = world.kept[at, zone][0]
            shown = {"room report": f"/sesizari/room/{named.get('item')}\"", "forum report": f"/sesizari/forum/{named.get('item')}\"",
                     "news": f"/noutati/{named.get('number')}\"", "made room": f'id="{named.get("slug")}"', "stopped": STOPPED[zone]}.get(at, f'/contact/{named.get("message_id")}"')  # fmt: skip
            assert (shown in (said if at == "stopped" else r.text)) is allowed(held, road, zone), (key, zone, r.status_code)


def test_a_document_not_published_is_told_of_in_its_own_zone_alone(world):
    for zone in ZONES:
        world.ask(Road("GET /", MOVE, "draft"), zone)
        number = world.kept["draft", zone][0]["number"]
        for key, held in PEOPLE.items():
            r = world.who[key].c.get(f"/jocuri/{SHELF.get(zone, zone)}/propuneri/", headers={"accept": "text/html"})
            assert (f"/propuneri/{number}/" in r.text) is allowed(held, Road("", MOVE, "draft"), zone), (key, zone, r.status_code)


def test_nobody_reads_the_private_messages_of_two(world):
    """Neither the owner nor any role, on any road, but what one of the two reported."""
    said = "vorbe numai pentru noi doi"
    m = pairs.write(world.db, world.writes, world.reads, said)
    with world.db.session() as s:
        talk_of = s.scalar(select(Conversation.id).order_by(Conversation.id.desc()).limit(1))
    for key, b in world.who.items():
        for path in (f"/mesaje/with/{world.reads}", f"/mesaje/with/{world.writes}", f"/mesaje/with/{world.reads}/lines", f"/mesaje/with/{world.writes}/report/{m.id}",
                     f"/mesaje/{talk_of}", "/mesaje/", "/admin/messages/", "/admin/messages/?judged=1", "/search?q=numai", "/forum/search?q=numai"):  # fmt: skip
            r = b.c.get(path, headers={"accept": "text/html"})
            assert said not in r.text, (key, path)
        for number in (world.reads, world.writes):
            assert b.c.get(f"/_nest/events?topic=messages.user.{number}").status_code in (401, 403), key


def test_what_waits_is_counted_for_each_alone(world):
    """The number beside "Scrisori" and "Raportări" in the menu tells of one's own places."""
    for key, held in PEOPLE.items():
        if not held:
            continue
        menu = words(re.search(r'(?s)<nav class="admin-nav".*?</nav>', world.who[key].get("/admin/").text)[0])
        roles = {role for role, _zone in held}
        assert ("Scrisori" in menu) is bool(roles & LETTERS) and ("Raportări" in menu) is bool(roles & JUDGE), (key, menu)
        assert ("Noutăți" in menu) is bool(roles & WRITE) and ("Ce poate fiecare" in menu) is ("proprietar" in roles), (key, menu)
        assert ("Camere" in menu) is bool(roles & KEEP), (key, menu)
        assert ("Propuneri" in menu) is bool(roles & MOVE) and ("Mesaje private" in menu) is ("Semne" in menu) is bool(roles & EVERYWHERE), (key, menu)
