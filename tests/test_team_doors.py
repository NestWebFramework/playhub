"""The team's doors, tried from the wrong side: each of these once let through what it should not have."""

import re

from conftest import Browser
from nest_auth.permissions import held_by
from sqlalchemy import text
from test_site import words
from test_team import (  # noqa: F401
    PANEL,
    SECRET,
    WAY,
    accept,
    app,
    call,
    helper,
    judge,
    keeper,
    line,
    name_of,
    new,
    open_first,
    owner,
    report,
    say,
    seen,
    team,
)

FAR = (0, 2**31, 2**63, 10**40)


def log(b, action):
    with b.db.session() as s:
        return [tuple(r) for r in s.execute(text("SELECT account, before, after, scope FROM auth_audit WHERE action = :a ORDER BY id"), {"a": action})]


def number(b):
    return re.search(r'name="number" value="(\d+)"', b.get("/eu/chemare").text)[1]


def test_a_lost_device_is_signed_out_before_the_way_in_is_set_again(app, owner, keeper):  # noqa: F811
    lost = keeper()
    assert owner.post(f"{PANEL}/echipa/{lost.id}/din-nou").status_code == 303
    assert lost.get("/eu/chemare", 303).headers["location"].startswith("/intra/")  # nobody is signed in on it
    assert lost.post(f"{WAY}/password", new=SECRET, again=SECRET).status_code in (303, 401)
    now = Browser(app)
    now.player(lost.letter, "x")
    accept(now)
    open_first(now).get(f"{PANEL}/")


def test_a_lost_device_of_one_from_a_game(app, owner, helper):  # noqa: F811
    """No invitation: they set the way in anew as they come in from the game that tells of their role."""
    lost = helper("moderator")
    assert owner.post(f"{PANEL}/echipa/{lost.id}/din-nou").status_code == 303
    assert lost.get("/eu", 303).headers["location"].startswith("/intra/")
    now = Browser(app).player(lost.letter, "x")  # a note that says no role (a session too weak there): it opens nothing
    now.get("/eu/chemare", 404)
    assert now.post(WAY, password=SECRET).status_code == 400
    assert now.post(f"{WAY}/password", new=SECRET, again=SECRET).status_code == 403
    open_first(Browser(app).player(lost.letter, "x", role="moderator")).get(f"{PANEL}/")


def test_a_role_not_answered_yet_is_not_lost_with_the_device(app, owner, helper):  # noqa: F811
    b = helper("editor")
    call(owner, b)
    owner.post(f"{PANEL}/echipa/{b.id}/din-nou")
    now = Browser(app)
    now.player(b.letter, "x")
    accept(now)
    assert held_by(b.db, b.id) == {("keeper", ""), ("editor", "game:voievodate")}


def test_an_invitation_dropped_with_the_person_is_in_the_history(owner, new):  # noqa: F811
    b = new()
    call(owner, b)
    owner.post(f"{PANEL}/echipa/{b.id}/scoate")
    b.get("/eu/chemare", 404)
    assert log(b, "team.withdraw")[-1] == (b.id, "keeper", "", "")


def test_a_name_that_changed_hands_calls_nobody(owner, new):  # noqa: F811
    b, other = new("Voicu Bun"), new("Radu Iute")
    page = owner.get(f"{PANEL}/echipa/numeste?nume=Voicu Bun").text
    said = dict(re.findall(r'<input type="hidden" name="(nume|cine)" value="([^"]*)"', page))
    assert said == {"nume": "Voicu Bun", "cine": str(b.id)}
    assert b.post("/cont/account/name", name="Voicu Altul").status_code == 303
    assert other.post("/cont/account/name", name="Voicu Bun").status_code == 400  # kept from others for half a year
    with owner.db.session() as s, s.begin():  # which has passed
        s.execute(text("DELETE FROM auth_held_name"))
    assert other.post("/cont/account/name", name="Voicu Bun").status_code == 303 and name_of(other) == "Voicu Bun"
    r = owner.post(f"{PANEL}/echipa/numeste", **said)
    assert r.status_code == 400 and "îl poartă acum alt membru" in words(r.text)
    other.get("/eu/chemare", 404)
    b.get("/eu/chemare", 404)
    assert f'name="cine" value="{other.id}"' in r.text  # it shows who has it now: sent again, it is them
    assert owner.post(f"{PANEL}/echipa/numeste", nume="Voicu Bun", cine=other.id).status_code == 303


def test_what_was_passed_up_is_not_decided_below_on_any_road(team, new):  # noqa: F811
    mod, writer, reader = team["moderator"], new(), new()
    bad = say(writer, "voievodate", "o vorba grea")
    report(reader, bad)
    topic = writer.post("/forum/voievodate-ghiduri/new", title="O propunere", body="cu o vorba grea").headers["location"]
    t = int(re.search(r"/t/(\d+)", topic)[1])
    with writer.db.session() as s:
        p = s.scalar(text("SELECT min(id) FROM forum_post WHERE topic_id = :t"), {"t": t})
    assert reader.post(f"/forum/p/{p}/report", reason="Jignire").status_code in (200, 303)
    asked = {f"room/{bad}", f"forum/{p}"}
    assert asked <= seen(mod)
    for kind, n in (("room", bad), ("forum", p)):
        assert judge(mod, kind, n, up="1", why="nu e de mine").status_code == 303
    assert not asked & seen(mod) and asked <= seen(team["game"])
    for path, said in (("/discutii/reports", {"keep": bad}), ("/discutii/reports", {"hide": bad}), (line(bad, mod), {"do": "hide"}),
                       (f"/forum/reports/{p}/keep", {}), (f"/forum/p/{p}/hide", {"hidden": "1"}), (f"/forum/p/{p}/edit", {"body": "altceva"}),
                       (f"/forum/t/{t}/moderate", {"action": "hide"})):  # fmt: skip
        r = mod.post(path, why="x", **said)
        assert r.status_code == 403, (path, said, r.status_code)
    assert asked <= seen(team["game"])
    for kind, n in (("room", bad), ("forum", p)):
        assert judge(team["game"], kind, n, what="nothing", why="x").status_code == 303
    assert not asked & seen(team["owner"])


def test_a_moderator_s_edits_are_read_by_the_game_s_keeper(team, new):  # noqa: F811
    from nest_forum import community  # noqa: PLC0415

    writer, mod = new(), team["moderator"]
    t = int(re.search(r"/t/(\d+)", writer.post("/forum/voievodate-ghiduri/new", title="Un sondaj", body="ce ziceti").headers["location"])[1])
    community.open_poll(writer.db, t, "Da sau nu?", ["Da", "Nu"])
    assert mod.post(f"/forum/t/{t}/poll", closed="1").status_code == 303
    assert log(mod, "forum.poll_close")[-1][3] == "game:voievodate"
    assert "Sondaj închis" in words(team["game"].get(f"{PANEL}/istoric").text)


def test_a_number_no_row_has_is_not_found(owner, team, new):  # noqa: F811
    b = new()
    for n in FAR:
        assert b.post("/eu/chemare", number=n, answer="yes").headers["location"] == "/eu"
        for path in (f"echipa/{n}", f"sesizari/room/{n}", f"sesizari/forum/{n}", f"noutati/{n}"):
            owner.get(f"{PANEL}/{path}", 404)
        for path in (f"echipa/{n}/scoate", f"echipa/{n}/din-nou", f"noutati/{n}", f"noutati/{n}/scoate", f"sesizari/room/{n}"):
            assert owner.post(f"{PANEL}/{path}", what="nothing", role="moderator").status_code == 404, path
        assert owner.post(f"{PANEL}/echipa/{n}/retrage").status_code == 303
        assert team["game"].post(f"{PANEL}/opriti/{n}", scope="game:voievodate").status_code == 404
        owner.get(f"{PANEL}/istoric?cine={n}")


def test_the_panel_s_password_has_no_second_door(team):  # noqa: F811
    """On the account's own page nobody guesses it: a game's account has no password there."""
    assert team["moderator"].post("/cont/account/password", current=SECRET, new="alta parola lunga", again="alta parola lunga").status_code == 404
