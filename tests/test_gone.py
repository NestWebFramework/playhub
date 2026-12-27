"""What the privacy page promises of deleting: all a member wrote, and their account, leave nothing of theirs behind, in the
database, the search or any page; what is hidden or taken back is told of nowhere; and the copy one may ask for is whole.

ACCOUNTS says of every column that holds an account's number what becomes of it. A table added later, here or in a module,
fails the first test until it is in the list."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from conftest import Browser, make, problem, propose, seeded, topic_of
from nest_chat import service as chat
from nest_forum import moderation
from nest_meetings import service as meetings
from nest_messages import pairs
from nest_messages import service as letters
from sqlalchemy import MetaData, text
from test_proposals import document

GONE, STAYS = "deleted", "stays"
NOBODY = "stays, and is nobody's"
OTHER = "the other account's"
TEAM = "a helper's or the owner's: they leave the team before the account goes"
UNUSED = "nothing here writes in this table (the letters of a game)"

# table: {column: (when all one wrote is deleted, when the account is, when two accounts are made one)}
ACCOUNTS = {
    "auth_audit": {"user_id": (STAYS, STAYS, STAYS), "account": (STAYS, STAYS, STAYS)},  # numbers alone: what was decided, not of whom
    "auth_audit_words": {"account": (GONE, GONE, OTHER)},
    "auth_grant": {"user_id": (STAYS, TEAM, TEAM), "by": (STAYS, NOBODY, OTHER)},
    "auth_held_name": {"user_id": (STAYS, GONE, OTHER)},
    "auth_password_link": {"user_id": (STAYS, TEAM, TEAM), "by": (STAYS, NOBODY, OTHER)},
    "auth_role_permission": {"changed_by": (STAYS, NOBODY, OTHER)},
    "auth_session": {"user_id": (STAYS, GONE, GONE)},
    "avatars_motif": {"user_id": (STAYS, NOBODY, OTHER)},
    "chat_block": {"user_id": (STAYS, GONE, OTHER)},
    "chat_message": {"user_id": (GONE, GONE, OTHER)},
    "chat_mute": {"user_id": (STAYS, GONE, OTHER), "by_user_id": (STAYS, NOBODY, OTHER)},
    "chat_mute_in": {"user_id": (STAYS, GONE, OTHER), "by_user_id": (STAYS, NOBODY, OTHER)},
    "chat_report": {"user_id": (NOBODY, NOBODY, OTHER)},  # (one judged is deleted; the other waits to be judged)
    "chat_sign": {"user_id": (STAYS, GONE, OTHER)},  # (under the words of others: no words of theirs, and taken back one by one)
    "contact_message": {"user_id": (GONE, GONE, OTHER)},
    "content_entry": {"author_id": (STAYS, NOBODY, OTHER)},  # (the site's own pages and news)
    "content_media": {"uploaded_by": (STAYS, NOBODY, OTHER)},
    "content_revision": {"author_id": (STAYS, NOBODY, OTHER)},
    "forum_board_follow": {"user_id": (GONE, GONE, OTHER)},
    "forum_mark": {"user_id": (GONE, GONE, OTHER)},
    "forum_moderator": {"user_id": (STAYS, GONE, TEAM)},
    "forum_mute": {"user_id": (STAYS, GONE, OTHER), "by_id": (STAYS, NOBODY, OTHER)},
    "forum_mute_in": {"user_id": (STAYS, GONE, OTHER), "by_id": (STAYS, NOBODY, OTHER)},
    "forum_notice": {"user_id": (GONE, GONE, OTHER), "actor_id": (GONE, GONE, OTHER)},  # (with the words they tell of)
    "forum_poll_vote": {"user_id": (GONE, GONE, OTHER)},
    "forum_post": {"author_id": (GONE, GONE, OTHER)},
    "forum_post_edit": {"editor_id": (GONE, GONE, OTHER)},
    "forum_prefs": {"user_id": (STAYS, GONE, OTHER)},
    "forum_profile": {"user_id": (STAYS, GONE, OTHER)},  # (its line of text is deleted)
    "forum_push_endpoint": {"user_id": (STAYS, GONE, GONE)},
    "forum_read": {"user_id": (GONE, GONE, OTHER)},
    "forum_report": {"reporter_id": (NOBODY, NOBODY, OTHER)},  # (as in the rooms)
    "forum_thanks": {"user_id": (GONE, GONE, OTHER)},
    "forum_topic": {"author_id": (GONE, GONE, OTHER), "last_author_id": (GONE, GONE, OTHER)},  # (one others wrote in stays, nobody's)
    "forum_topic_follow": {"user_id": (GONE, GONE, OTHER)},
    "hub_look": {"user_id": (STAYS, GONE, OTHER)},  # (until when they looked at the bell)
    "hub_notice": {"user_id": (STAYS, GONE, OTHER)},  # (that another answered or named them: of the other's words, and gone with those)
    "hub_read": {"user_id": (STAYS, GONE, OTHER)},
    "keys_account_key": {"user_id": (STAYS, GONE, GONE)},
    "keys_challenge": {"user_id": (STAYS, GONE, GONE)},
    "keys_invite": {"used_by": (STAYS, NOBODY, OTHER)},
    "keys_passkey": {"user_id": (STAYS, GONE, GONE)},
    "meetings_coming": {"user_id": (STAYS, GONE, OTHER)},  # (no word of theirs: that they come, taken back on the meeting's page)
    "meetings_meeting": {"by_id": (STAYS, NOBODY, OTHER)},  # (the site's own, made by a keeper)
    "messages_block": {"user_id": (STAYS, GONE, OTHER), "blocked_id": (STAYS, GONE, OTHER)},
    "messages_choice": {"user_id": (STAYS, GONE, OTHER)},
    "messages_conversation": {"starter_id": (STAYS, NOBODY, OTHER)},
    "messages_delivery": {"user_id": (UNUSED,) * 3},
    "messages_dispatch": {"sender_id": (UNUSED,) * 3, "reply_to": (UNUSED,) * 3},
    "messages_dispatch_report": {"reporter_id": (UNUSED,) * 3},
    "messages_group": {"head_id": (UNUSED,) * 3},
    "messages_group_invite": {"user_id": (UNUSED,) * 3},
    "messages_group_member": {"user_id": (UNUSED,) * 3},
    "messages_message": {"sender_id": (STAYS, NOBODY, OTHER), "not_for": (STAYS, NOBODY, OTHER)},  # (in the copy of the other of the two)
    "messages_participant": {"user_id": (STAYS, GONE, OTHER)},
    "messages_report": {"reporter_id": (UNUSED,) * 3},
    "messages_shown": {"sender_id": (STAYS, GONE, OTHER), "reporter_id": (STAYS, NOBODY, OTHER)},
    "messages_shown_line": {"sender_id": (STAYS, GONE, OTHER)},
    "playhub_issues_again": {"user_id": (GONE, GONE, OTHER)},
    "playhub_mark": {"user_id": (STAYS, GONE, GONE)},
    "playhub_team_invite": {"user_id": (STAYS, GONE, OTHER), "by": (STAYS, NOBODY, OTHER)},
    "playhub_team_raised": {"by": (STAYS, NOBODY, OTHER)},
    "playhub_unseen": {"user_id": (STAYS, GONE, OTHER)},
    "proposals_proposal": {"author_id": (GONE, GONE, OTHER)},  # (one others wrote under stays, nobody's)
    "proposals_review": {"user_id": (GONE, GONE, OTHER)},
    "track_step": {"by_id": (STAYS, NOBODY, OTHER)},
    "track_support": {"user_id": (GONE, GONE, OTHER)},
    "vouch_identity": {"user_id": (STAYS, GONE, OTHER)},
}
# whole numbers that are no account's: counts, places in a list, sizes, and numbers of other things
NUMBERS = {
    "auth_audit": {"of_id"}, "auth_audit_words": {"audit_id"}, "auth_session": {"slide_days"},
    "avatars_motif": {"changes", "colour", "motif"}, "avatars_turn": {"n"}, "chat_member": {"last_read"}, "chat_message": {"reply_to", "version"},
    "contact_mail_place": {"place"}, "contact_photo": {"height", "size", "width"}, "content_entry": {"legacy_id", "position"}, "content_entry_term": {"position"},
    "content_media": {"legacy_id", "size"}, "content_menu_item": {"position"}, "content_term": {"legacy_id"},
    "forum_board": {"position"}, "forum_mark": {"board_id"}, "forum_poll_option": {"position"}, "forum_post_image": {"height", "size", "width"},
    "forum_topic": {"posts", "views"}, "hub_notice": {"message_id"}, "hub_read": {"last_read"}, "hub_room": {"position"},
    "keys_account_key": {"saved"}, "keys_invite": {"used", "uses"}, "keys_passkey": {"sign_count", "synced"},
    "messages_dispatch": {"recipients"}, "messages_group": {"conversation_id"}, "messages_participant": {"cleared_id", "read_id"},
    "messages_message": {"reply_to"}, "messages_shown": {"message_id"}, "messages_shown_line": {"message_id"},
    "playhub_issues_again": {"problem_id"}, "playhub_issues_problem": {"number", "same_as", "topic_id"}, "playhub_team_raised": {"item", "level"},
    "proposals_proposal": {"open_from", "topic_id", "version"}, "proposals_review": {"post_id", "stars", "version"}, "proposals_version": {"n"},
    "track_joined": {"into_item", "item"}, "track_link": {"item", "other"}, "track_step": {"item"}, "track_support": {"item"},
    "track_tag": {"position"}, "track_tagged": {"item"},
}  # fmt: skip


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    made = seeded(make(tmp_path_factory.mktemp("gone"), NEST_PLAYHUB__FORUM__POSTS_PER_MINUTE="500", NEST_PLAYHUB__PROPOSALS__IDEAS_PER_DAY="50"))
    with made.state.nest.bindings.get("nest.db").session() as s, s.begin():  # numbers nothing else has, to be looked for anywhere
        s.execute(text("INSERT INTO sqlite_sequence (name, seq) SELECT 'auth_user', 0 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'auth_user')"))
        s.execute(text("UPDATE sqlite_sequence SET seq = 7340000 WHERE name = 'auth_user'"))
    return made


def test_every_number_of_an_account_has_an_answer(app):
    meta = MetaData()
    meta.reflect(app.state.nest.bindings.get("nest.db").engine())
    there = {}
    for t in meta.sorted_tables:
        points = {c.name: {f.column.table.name for f in c.foreign_keys} for c in t.columns}
        there[t.name] = {c.name for c in t.columns if c.type.python_type is int and (not points[c.name] or "auth_user" in points[c.name])
                         and not (c.name == "id" and c.primary_key)}  # fmt: skip
    said = {name: {*ACCOUNTS.get(name, ()), *NUMBERS.get(name, ())} for name in {*there, *ACCOUNTS, *NUMBERS}}
    new = {name: sorted(columns - said[name]) for name, columns in there.items() if columns - said[name]}
    assert not new, f"is it an account's number? then what becomes of it: {new}"
    assert {name for name in said if said[name] - there.get(name, set())} == set()
    # and whoever holds one answers for it, at both
    nest = app.state.nest
    assert set(nest.answering("account.forget")) == set(nest.answering("account.join")) == set(nest.answering("account.export"))


# --- a member who did all there is to do -----------------------------------------------------------------


class Member:
    """One who wrote, voted, chose and reported everywhere, always with a word of their own (``mark``) in it."""

    def __init__(self, app, number, name, mark, others):
        self.app, self.mark, self.name, (self.ion, self.team) = app, mark, name, others
        self.b = b = Browser(app).player(number, f"{name} dinainte")
        assert b.post("/intra/name", name=name).status_code == 303  # (the name before is held)
        self.db, self.id = b.db, b.me()
        self.writes(), self.presses(), self.others_answer(), self.team_acts()

    def said(self, r, *fine):
        assert r.status_code in (fine or (200, 303)), (r.status_code, re.sub(r"<[^>]+>|\\s+", " ", r.text)[-400:])
        return r

    def scalar(self, sql, **values):
        with self.db.session() as s:
            return s.scalar(text(sql), values)

    def writes(self):
        b, mark = self.b, self.mark
        self.said(b.post("/discutii/taverna", body=f"{mark} in camera"))
        self.alone = propose(b, f"{mark} fara raspuns", f"{mark} singur")
        self.shared = propose(b, f"{mark} cu raspuns", f"{mark} intre altii")
        self.said(b.post("/forum/istoria-noastra/new", title=f"{mark} pe forum", body=f"{mark} deschide"))
        self.topic = self.scalar("SELECT max(id) FROM forum_topic")
        self.post = self.scalar("SELECT min(id) FROM forum_post WHERE topic_id = :t", t=self.topic)
        self.said(b.post(f"/forum/p/{self.post}/edit", body=f"{mark} schimbat"))
        self.said(b.post("/forum/istoria-noastra/new", poll="1", poll_question=f"{mark} intreaba?", poll_options=f"{mark} da\nNu"))
        # answered in a room, answering there, coming to a meeting, having looked at the bell
        mine = self.scalar("SELECT max(id) FROM chat_message WHERE user_id = :u", u=self.id)
        self.said(self.ion.post("/discutii/taverna", body=f"raspunsul din camera al lui Ion {self.ion.n}", reply_to=mine))
        his = self.scalar("SELECT max(id) FROM chat_message")
        self.said(b.post("/discutii/taverna", body=f"{mark} raspunde in camera", reply_to=his))
        self.said(b.post(f"/discutii/taverna/m/{his}", do="sign", sign="like", on="1"))
        self.said(b.post(f"/intalniri/{self.meeting}/come", on="1"))
        assert self.ion.id in self.told_in_rooms() and self.id in self.told_in_rooms()
        b.get("/clopotel/")
        self.said(b.post("/mesaje/settings", who="nobody"))
        self.said(b.post("/eu/semne", joc="voievodate"))
        self.said(b.post("/forum/settings", part="profile", signature=f"{mark} sub posturi"))
        self.said(b.post("/forum/settings", auto_follow="1", email_daily="1"))

    def told_in_rooms(self):
        with self.db.session() as s:
            return set(s.scalars(text("SELECT user_id FROM hub_notice")))

    def presses(self):
        b, ion, mark = self.b, self.ion, self.mark
        ask = ion.post("/forum/istoria-noastra/new", poll="1", poll_question=f"Ce vrei, {ion.n}?", poll_options="Moară\nPod")
        self.said(ask)
        self.poll = self.scalar("SELECT max(topic_id) FROM forum_poll")
        option = self.scalar("SELECT min(id) FROM forum_poll_option WHERE topic_id = :t", t=self.poll)
        self.said(b.post(f"/forum/t/{self.poll}/vote", option=option))
        his = self.scalar("SELECT min(id) FROM forum_post WHERE topic_id = :t", t=self.poll)
        self.idea = propose(ion, f"Ideea lui Ion {ion.n}", "Ar fi bine.")
        self.said(b.post(self.idea + "support", on="1"))
        self.said(b.post(f"/forum/p/{his}/thanks"))
        self.said(b.post(f"/forum/t/{self.poll}/follow", on="1")), self.said(b.post("/forum/istoria-noastra/follow", on="1"))
        self.said(b.c.get(f"/forum/t/{self.poll}", follow_redirects=True)), b.get("/forum/")
        self.said(b.post(self.doc + "review", stars="4", body=f"{mark} despre document"))
        self.said(b.post(f"{self.problem}si-eu")), self.said(b.post(f"{self.mended}din-nou"))
        # two reports: one the moderators judged, one that waits
        self.said(ion.post("/discutii/taverna", body=f"vorba lui Ion {ion.n}"))
        line = self.scalar("SELECT max(id) FROM chat_message")
        assert chat.report(self.db, line, self.id, f"{mark} judecat")
        chat.judge(self.db, line, hide=False)
        self.said(ion.post("/discutii/taverna", body=f"alta vorba a lui Ion {ion.n}"))
        self.line = self.scalar("SELECT max(id) FROM chat_message")
        assert chat.report(self.db, self.line, self.id, "de judecat")
        self.said(ion.post(f"/forum/t/{self.poll}/reply", body="Inca o vorba."))
        second = self.scalar("SELECT max(id) FROM forum_post")
        assert moderation.report(self.db, his, self.id, f"{mark} judecat") and moderation.report(self.db, second, self.id, "de judecat")
        moderation.resolve(self.db, his)
        self.reported = second

    def others_answer(self):
        b, ion, mark = self.b, self.ion, self.mark
        for page in (self.shared,):
            self.said(ion.post(f"/forum/t/{topic_of(ion, page)}/reply", body=f"raspunsul lui Ion {ion.n}"))
        self.said(ion.post(f"/forum/t/{self.topic}/reply", body=f"raspuns pe forum {ion.n}"))
        self.said(b.post(f"/forum/t/{self.poll}/reply", body=f"@{ion.n} {mark} raspunde"))
        assert self.scalar("SELECT count(*) FROM forum_notice WHERE actor_id = :u", u=self.id)
        assert self.scalar("SELECT count(*) FROM forum_notice WHERE user_id = :u", u=self.id)
        first = pairs.write(self.db, self.id, ion.id, f"{mark} in particular")
        back = pairs.write(self.db, ion.id, self.id, "raspuns in particular")
        assert pairs.show(self.db, pairs.between(self.db, self.id, ion.id), self.id, back.id, {first.id}, "de judecat")
        letters.block(self.db, self.id, ion.id), letters.block(self.db, ion.id, self.id)
        chat.block(self.db, self.id, f"u{ion.id}"), chat.block(self.db, ion.id, f"u{self.id}")
        from test_site import write

        assert write(b, f"{mark} catre echipa", topic="datele-mele", sign="1").status_code == 303

    def team_acts(self):
        """What the team did to them, in the log with their words: a post hidden, and shown again."""
        for hidden in ("1", "0"):
            self.said(self.team.post(f"/forum/p/{self.post}/hide", hidden=hidden, why="regula 1"))

    def holds(self):
        """The columns that hold their number now."""
        found = set()
        with self.db.session() as s:
            for table, columns in ACCOUNTS.items():
                found |= {(table, c) for c in columns if s.scalar(text(f'SELECT 1 FROM {table} WHERE "{c}" = :u LIMIT 1'), {"u": self.id})}
        return found


@pytest.fixture(scope="module")
def others(app):
    ion, team = Browser(app).player("i", "Ionuț"), Browser(app).team()
    ion.n, ion.id = "Ionuț", ion.me()
    problems = problem(app, (1, "Poarta nu se deschide", "La han."), (2, "Moara stă", "De tot."))
    with ion.db.session() as s, s.begin():
        s.execute(text("UPDATE playhub_issues_problem SET step = 'fixed', fixed_in = '1.0' WHERE number = 2"))
    Member.problem, Member.mended = problems
    starts = datetime.now(UTC).replace(tzinfo=None) + timedelta(days=2)
    Member.meeting = meetings.make(ion.db, "members", {"ro": "Seara de povesti"}, {}, starts=starts, minutes=60, by=team.me())
    Member.doc = document(team, "Linia de la port", who="all")
    return ion, team


def everywhere(db, *words):
    """The tables where one of these is still written, in whatever column (the search's too, which keeps them in small letters)."""
    found, words = set(), [w.casefold() for w in words]
    with db.session() as s:
        for (table,) in s.execute(text("SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'sqlite_sequence'")).all():
            for row in s.execute(text(f'SELECT * FROM "{table}"')):
                if any(w in str(v).casefold() for v in row if not isinstance(v, bytes) for w in words):
                    found.add(table)
    return found


def in_files(app, *words):
    """The files of the workspace, apart from the database, where one of these is written."""
    root = app.state.nest.workspace
    return [str(f.relative_to(root)) for f in root.rglob("*") if f.is_file() and ".db" not in f.name and "sqlite" not in f.name
            and any(w.encode() in f.read_bytes() for w in words)]  # fmt: skip


def test_all_one_wrote_deleted(app, others):
    m = Member(app, "m", "Zmeurica", "Zmeurel", others)
    held = m.holds()
    assert {("forum_poll_vote", "user_id"), ("forum_thanks", "user_id"), ("track_support", "user_id"), ("proposals_review", "user_id"),
            ("forum_topic_follow", "user_id"), ("hub_notice", "user_id"), ("hub_look", "user_id"), ("meetings_coming", "user_id"), ("chat_sign", "user_id"),
            ("forum_report", "reporter_id"), ("auth_audit_words", "account")} <= held  # fmt: skip
    assert m.b.post("/eu/scrise", sure="da").status_code == 303
    want = {(t, c) for t, c in held if ACCOUNTS[t][c][0] == STAYS}
    assert m.holds() == want
    assert everywhere(m.db, "Zmeurel") <= {"messages_message", "messages_shown_line"}  # (one's private messages: from their page)
    assert "Zmeurica" in m.b.get("/eu").text
    look(app, others, m, ("Zmeurel", "Zmeurica dinainte"))
    # begun again from nothing: what was written before their visit is not new to them, and nothing they did stands against them
    assert m.b.get("/forum/").status_code == 200 and m.b.post(f"/forum/t/{m.poll}/reply", body="din nou aici").status_code in (200, 303)


def test_an_account_deleted(app, others):
    m = Member(app, "n", "Macrisel", "Macrisor", others)
    held = m.holds()
    votes = m.scalar("SELECT count(*) FROM forum_poll_vote")
    assert m.b.post("/eu/cont", sure="da").status_code == 303
    assert m.holds() == {("auth_audit", "account")} & held or m.holds() == {("auth_audit", "account"), ("auth_audit", "user_id")} & held
    assert everywhere(m.db, "Macrisor", "Macrisel", str(m.id), "n" * 43) == {"auth_audit", "messages_message"}  # its number, in what was decided; the other's copy
    assert m.scalar("SELECT count(*) FROM auth_audit WHERE reason || before || after || target LIKE '%acris%'") == 0
    assert m.scalar("SELECT count(*) FROM messages_message WHERE body LIKE '%acris%' AND (sender_id != 0 OR sender_name != '')") == 0
    assert in_files(app, "Macrisor", "Macrisel", str(m.id)) == []
    look(app, others, m, ("Macrisor", "Macrisel", str(m.id)))
    # the counts are of those who are left; what they reported still waits, and nobody reads who sent it
    assert m.scalar("SELECT count(*) FROM forum_poll_vote") == votes - 1
    assert m.scalar("SELECT count(*) FROM forum_report WHERE post_id = :p AND NOT resolved AND reporter_id = 0", p=m.reported) == 1
    assert m.scalar("SELECT count(*) FROM chat_report WHERE message_id = :p AND NOT resolved AND user_id = 0", p=m.line) == 1
    page = m.team.get("/admin/playhub-team/").text
    assert "de judecat" in page
    ion = m.ion
    assert "raspuns in particular" in ion.get(f"/mesaje/{pairs.talks(m.db, ion.id)[0][0].talk.id}").text


PAGES = [
    "/", "/en/", "/jocuri/", "/jocuri/voievodate/", "/jocuri/voievodate/propuneri/", "/jocuri/voievodate/propuneri/board",
    "/jocuri/voievodate/probleme/", "/noutati/", "/discutii/", "/discutii/taverna", "/discutii/voievodate", "/discutii/taverna/lines",
    "/forum/", "/forum/recent", "/forum/recent?show=mine", "/forum/recent?show=unanswered", "/forum/istoria-noastra/", "/forum/notices", "/clopotel/", "/intalniri/",
    "/forum/despre-playhub/", "/forum/api/b/istoria-noastra", "/mesaje/", "/sitemap.xml", "/robots.txt", "/manifest.webmanifest", "/eu",
]


def look(app, others, m, words, more=()):
    """No page says any of these words, to a visitor, a member or the team: the lists, the pages it had, the search, the JSON."""
    ion, team = others
    numbers = (m.topic, topic_of(ion, m.shared) if m.shared else m.topic)
    pages = [*PAGES, *more, *(f"/forum/search?q={w.split()[0]}" for w in words), "/forum/search?q=raspuns", *(x for x in (m.alone, m.shared) if x), m.idea, m.doc,
             m.problem, f"/forum/u/{m.id}", f"/membri/{m.id}/", f"/intalniri/{m.meeting}", f"/mesaje/with/{m.id}", *(f"/forum/t/{n}" for n in numbers), *(f"/forum/api/t/{n}" for n in numbers), f"/forum/p/{m.post}"]
    for who, b in (("a visitor", Browser(app)), ("a member", ion), ("the team", team)):
        for page in pages:
            if who == "a member" and page.startswith("/mesaje/with/") and m.b.c.get("/eu").status_code == 200:
                continue  # (his copy of what they wrote to each other)
            r = b.c.get(page, headers={"accept": "text/html"}, follow_redirects=True)
            said = r.text.replace(page.split("?q=")[-1], "") if "?q=" in page else r.text
            assert r.status_code < 500, (who, page)
            assert "/search?q=" not in page or page.endswith("=raspuns") or not re.search(r"raspuns|/forum/t/", said), (who, page)
            found = [w for w in words if w in (said if not w.isdigit() else said.replace(f"/{w}", ""))]
            assert not found, (who, page, found, said[max(0, said.find(found[0]) - 200) : said.find(found[0]) + 100])


# --- hidden, taken back, no longer for everyone ------------------------------------------------------------


def nowhere(app, readers, words, pages, searched):
    """No page a reader may ask for says any of the words, whatever it is asked as."""
    for who, b in readers.items():
        for page in [*PAGES, *pages, "/feed", "/search?q=" + searched, "/forum/search?q=" + searched]:
            for as_ in ("text/html", "application/json"):
                r = b.c.get(page, headers={"accept": as_}, follow_redirects=True)
                assert r.status_code < 500, (who, page)
                found = [w for w in words if w in r.text]
                assert not found, (who, page, as_, found, r.text[max(0, r.text.find(found[0]) - 200) : r.text.find(found[0]) + 100])


@pytest.fixture(scope="module")
def readers(app, others):
    return {"a visitor": Browser(app), "a member": others[0], "another member": Browser(app).player("o", "Rodica")}


def test_what_is_hidden_is_told_of_nowhere(app, others, readers):
    ion, team = others
    ana, rodica = Browser(app).player("p", "Sultana"), readers["another member"]
    assert rodica.post("/forum/istoria-noastra/follow", on="1").status_code in (200, 303)

    def ask(sql, **values):
        with ana.db.session() as s:
            return s.scalar(text(sql), values)

    # a topic with a poll, which others follow and wrote in, and whose address was said in a room
    assert ana.post("/forum/istoria-noastra/new", poll="1", poll_question="Tainica treaba?", poll_options="Tainica da\nNu").status_code == 303
    topic = ask("SELECT max(id) FROM forum_topic")
    assert ion.post(f"/forum/t/{topic}/reply", body="cautator langa @Rodica, Tainica").status_code in (200, 303)
    first, second = (ask(f"SELECT {which}(id) FROM forum_post WHERE topic_id = :t", t=topic) for which in ("min", "max"))
    assert ana.post("/discutii/taverna", body=f"vedeti https://playhub.ro/forum/t/{topic}/").status_code in (200, 303)
    assert "Tainica" in rodica.get("/forum/notices").text and "Tainica" in rodica.get("/discutii/taverna").text  # (so the test sees it)
    assert "Tainica" in rodica.get("/forum/recent").text and "Tainica" in Browser(app).get("/forum/search?q=cautator").text
    assert team.post(f"/forum/t/{topic}/moderate", action="hide", why="regula 1").status_code == 303
    at = [f"/forum/t/{topic}", f"/forum/api/t/{topic}", f"/forum/p/{first}", f"/forum/p/{second}", f"/forum/p/{second}/history", f"/forum/u/{ana.me()}"]
    nowhere(app, readers, ["Tainica"], at, "cautator")
    # one post of a topic that stays
    assert ana.post("/forum/istoria-noastra/new", title="Ramane aici", body="deschid").status_code == 303
    topic = ask("SELECT max(id) FROM forum_topic")
    assert ana.post(f"/forum/t/{topic}/reply", body="Nevazuta vorba, @Rodica, pitulat").status_code in (200, 303)
    post = ask("SELECT max(id) FROM forum_post")
    assert team.post(f"/forum/p/{post}/hide", hidden="1", why="regula 1").status_code == 303
    nowhere(app, readers, ["Nevazuta"], [f"/forum/t/{topic}", f"/forum/api/t/{topic}", f"/forum/p/{post}"], "pitulat")
    # a message of a room, the last of it
    assert ana.post("/discutii/taverna", body="Ascunsa vorba").status_code in (200, 303)
    line = ask("SELECT max(id) FROM chat_message")
    assert team.post(f"/discutii/taverna/m/{line}", do="hide", why="regula 1").status_code in (200, 303)
    nowhere(app, readers, ["Ascunsa"], [f"/discutii/taverna/m/{line}"], "ascunsa")


def test_a_proposal_or_a_problem_taken_back_is_told_of_nowhere(app, others, readers):
    ion, team = others
    ana = Browser(app).player("q", "Tudorita")
    hidden, linked = propose(ana, "Dosita idee", "Dosita vorba, stelute"), propose(ana, "Ramane ideea", "vorbe")
    number = int(hidden.rstrip("/").rsplit("/", 1)[1])
    assert team.post(linked + "sort", links=str(number)).status_code == 303
    topic = topic_of(ana, hidden)
    assert ion.post(f"/forum/t/{topic}/reply", body="Dosita si eu").status_code in (200, 303)
    assert "Dosita" in ion.get(linked).text
    assert team.post(f"/forum/t/{topic}/moderate", action="hide", why="regula 1").status_code == 303
    nowhere(app, readers, ["Dosita"], [hidden, linked, f"/forum/t/{topic}", f"/forum/api/t/{topic}", "/jocuri/voievodate/propuneri/alike?title=dosita+idee"], "stelute")
    # a document anyone read, now for the members alone
    paper = document(team, "Linia straina", who="all")
    visitor = {"a visitor": readers["a visitor"]}
    assert "Linia straina" in visitor["a visitor"].get(paper).text and paper in visitor["a visitor"].get("/sitemap.xml").text
    assert team.post(paper + "document", title="Linia straina", reviews="1").status_code == 303
    assert paper not in visitor["a visitor"].get("/sitemap.xml").text
    nowhere(app, visitor, ["Linia straina"], [paper, f"{paper}read", f"{paper}file/1", "/jocuri/principate/", "/jocuri/principate/propuneri/"], "straina")
    assert "Linia straina" in ion.get(paper).text
    # a problem its game tells of no more, and one a moderator hid
    three = problem(app, (1, "Poarta nu se deschide", "La han."), (2, "Moara stă", "De tot."), (3, "Furisata problema", "Furisata, licurici"))[-1]
    talked = _topic_of_problem(ion, three)
    assert ion.post(f"/forum/t/{talked}/reply", body="Furisata si la mine").status_code in (200, 303)
    assert "Furisata" in ion.get("/jocuri/voievodate/probleme/").text
    assert team.post(f"{three}ascunde", on="1", why="regula 1").status_code == 303
    nowhere(app, readers, ["Furisata"], [three, f"/forum/t/{talked}", f"/forum/api/t/{talked}"], "licurici")


def _topic_of_problem(b, page):
    with b.db.session() as s:
        return s.scalar(text("SELECT topic_id FROM playhub_issues_problem WHERE id = :n"), {"n": int(page.rstrip("/").rsplit("/", 1)[1])})
