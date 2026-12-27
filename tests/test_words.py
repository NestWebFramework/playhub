"""The privacy page's sentences of 0.2.0, and what becomes of a page the owner changed in the panel when a version brings new words."""

import html
import json
import re
from datetime import UTC, datetime, timedelta

from conftest import Browser, make, seeded
from nest_content import service as content
from nest_forum import moderation
from nest_forum import service as forum
from paths import APPLICATION
from sqlalchemy import text
from test_site import words

PRIVACY = "/confidentialitate/"
# the ones the owner read and approved, word for word
RO = (
    "Reacțiile tale la mesaje: cine poate citi locul și are cont vede că sunt ale tale. Le poți lua înapoi oricând.",
    "Ce apare la clopoțel se păstrează cel mult 30 de zile.",
    "La ce întâlnire ai spus că vii se păstrează până a doua zi după ea.",
    "Dacă îți corectezi un mesaj, păstrăm și forma dinainte. O vede numai echipa și numai dacă mesajul a fost raportat.",
    "Dacă un mesaj raportat e șters, o copie rămâne la echipă până la hotărâre, cel mult 30 de zile.",
)


def test_the_five_sentences_stand_in_both_languages(app):
    ro, en = (html.unescape(words(Browser(app).get(at).text)) for at in (PRIVACY, f"/en{PRIVACY}"))
    assert all(s in ro for s in RO)
    for s in ("Your reactions to messages", "kept for 30 days at most", "until the day after it", "the form it had before", "a copy stays with the team"):
        assert s in en and s not in ro
    source = [re.findall("<li>|<p>", (APPLICATION / f"site/{lang}/pagina/confidentialitate.html").read_text(encoding="utf-8")) for lang in ("ro", "en")]
    assert source[0] == source[1]


def test_new_words_never_go_over_the_owner_s_and_the_panel_says_what_waits(tmp_path):
    b = Browser(seeded(make(tmp_path)))
    note, host_said = tmp_path / "playhub-site.json", "a fost schimbată în panou"
    e = content.entry_by_path(b.db, PRIVACY)

    def write(sql, **p):
        with b.db.session() as s, s.begin():
            s.execute(text(sql), p)

    def forget(*marks):  # as if the version before had put the page there with other words
        kept = [d for d in json.loads(note.read_text()) if not d.startswith(marks)]
        note.write_text(json.dumps([*kept, *(m + "0" * 16 for m in marks)]))

    assert host_said not in (panel := b.another().team()).get("/admin/").text
    # their own English: it stays, and the panel says so until the page is saved again
    write("UPDATE content_entry_text SET body = '<p>My own words.</p>' WHERE owner_id = :i AND locale = 'en'", i=e.id)
    seeded(b.app)
    assert "My own words." in b.get(f"/en{PRIVACY}").text and host_said not in panel.get("/admin/").text  # (nothing new since)
    forget("pagina-en:confidentialitate:")
    seeded(b.app)
    assert "My own words." in b.get(f"/en{PRIVACY}").text and host_said in panel.get("/admin/").text
    # their own Romanian, and a version with other words
    write("UPDATE content_entry SET body = '<p>Ale mele.</p>' WHERE id = :i", i=e.id)
    write("UPDATE content_entry_text SET body = '<p>Ale mele.</p>' WHERE owner_id = :i AND locale = 'ro'", i=e.id)
    forget("pagina:confidentialitate:")
    seeded(b.app)
    seeded(b.app)
    assert "Ale mele." in b.get(PRIVACY).text and "My own words." in b.get(f"/en{PRIVACY}").text
    said = words(panel.get("/admin/").text)
    assert said.count(host_said) == 1 and "site/ro/pagina/confidentialitate.html" in said
    write("UPDATE content_entry SET updated_at = :t WHERE id = :i", i=e.id, t=str(e.updated_at + timedelta(days=1)))
    assert host_said not in panel.get("/admin/").text


def test_an_english_page_nobody_touched_follows_its_file(tmp_path):
    b = Browser(seeded(make(tmp_path)))
    note = tmp_path / "playhub-site.json"
    e = content.entry_by_path(b.db, PRIVACY)
    import hashlib

    body = "<p>Older words.</p>"
    with b.db.session() as s, s.begin():
        s.execute(text("UPDATE content_entry_text SET body = :b WHERE owner_id = :i AND locale = 'en'"), {"b": body, "i": e.id})
    note.write_text(json.dumps([*json.loads(note.read_text()), f"pagina-en:confidentialitate:{hashlib.sha256(body.encode()).hexdigest()[:16]}"]))
    seeded(b.app)
    assert "Older words." not in b.get(f"/en{PRIVACY}").text and "until the day after it" in b.get(f"/en{PRIVACY}").text


def test_what_the_bell_told_goes_after_thirty_days(app):
    b, other = Browser(app).player("w", "Ilinca"), Browser(app).player("y", "Toader")
    b.post("/forum/istoria-noastra/new", title="Prin pagina", body="Ce ziceți?")
    now, me = datetime.now(UTC).replace(tzinfo=None), b.me()
    with b.db.session() as s:
        topic = s.scalar(text("SELECT max(id) FROM forum_topic"))
    for _ in range(2):
        other.post(f"/forum/t/{topic}/reply", body="Bine.")
    with b.db.session() as s, s.begin():
        old, new = s.execute(text("SELECT id FROM forum_notice WHERE user_id = :u ORDER BY id"), {"u": me}).scalars()
        for n, days in ((old, 30), (new, 29)):
            s.execute(text("UPDATE forum_notice SET created_at = :t WHERE id = :i"), {"t": now - timedelta(days=days, minutes=1), "i": n})
    tidy = app.state.nest.module_state["playhub-site"]["tidy"]
    assert tidy() == 1 and tidy() == 0
    with b.db.session() as s:
        assert s.execute(text("SELECT id FROM forum_notice WHERE user_id = :u"), {"u": me}).scalars().all() == [new]


def test_the_form_before_is_the_team_s_and_only_of_a_reported_post(app):
    b, other, team = Browser(app).player("v", "Voica"), Browser(app).player("z", "Costin"), Browser(app).team("alta@example.ro", "Straja")
    b.post("/forum/istoria-noastra/new", title="Cu greșeală", body="FORMA-DINTAI")
    with b.db.session() as s:
        post = s.scalar(text("SELECT max(id) FROM forum_post"))
    assert b.post(f"/forum/p/{post}/edit", body="Forma bună.").status_code == 303 and forum.post(b.db, post).edited_at
    said = team.get(f"/forum/p/{post}/history").text
    assert "Versiunile de dinainte se văd numai dacă mesajul a fost raportat." in said and "FORMA" not in said and "<h1>Versiunile de dinainte</h1>" in said
    for who in (b, other):
        who.get(f"/forum/p/{post}/history", 403)
    moderation.report(b.db, post, other.me(), "urât")
    assert "FORMA-DINTAI" in team.get(f"/forum/p/{post}/history").text
    for who in (b, other):
        who.get(f"/forum/p/{post}/history", 403)
    moderation.resolve(b.db, post)  # (judged: it was reported all the same)
    assert "FORMA-DINTAI" in team.get(f"/forum/p/{post}/history").text
