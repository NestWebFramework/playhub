"""The site on every width it must hold, from a small phone to a wide screen, and with the text twice as large:
nothing wider than the page, the writing box in sight, what one taps large enough. Needs a browser, which the
site itself does not: without Playwright and its Chromium these are skipped.

    uv run --with playwright pytest tests/test_widths.py"""

import io
import os
import re
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from conftest import KEY, Browser, make, problem, propose, seeded
from nest_contact.models import Message
from nest_hub import keeping
from nest_vouch import notes
from PIL import Image

sync_api = pytest.importorskip("playwright.sync_api")

SIZES = [
    (320, 640),
    (360, 740),
    (390, 844),
    (430, 932),
    (600, 960),
    (740, 360),
    (820, 1180),
    (1024, 768),
    (1366, 800),
    (1920, 1080),
    (2560, 1440),
]
VISITOR = ["/", "/discutii/", "/discutii/anunturi", "/forum/", "/forum/voievodate-ghiduri/", "/jocuri/voievodate/", "/jocuri/voievodate/forum/", "/jocuri/voievodate/noutati/",
           "/intalniri/", "MEETING", "/noutati/", "/intra/", "/cont/login", "/en/", "/discutii/taverna", "PLAN", "PLANread"]  # fmt: skip
MEMBER = ["/", "/jocuri/", "/jocuri/voievodate/", "/jocuri/republici/", "/jocuri/voievodate/noutati/", "/noutati/", "/regulile-casei/",
          "/confidentialitate/", "/scrie-ne/", "/discutii/", "/discutii/taverna", "/discutii/voievodate", f"/discutii/{'camera' * 6}", f"/discutii/{'inchisa' * 5}", "/discutii/anunturi", "/discutii/blocked", "/forum/", "/jocuri/voievodate/forum/", "/jocuri/principate/forum/",
          "/forum/voievodate-caut-jucatori/", "/jocuri/voievodate/probleme/", "PROBLEM", "/jocuri/voievodate/propuneri/", "/jocuri/voievodate/propuneri/board",
          "/jocuri/voievodate/propuneri/new", "IDEA", "PLAN", "PLANread", "/forum/firul-povestii/", "TOPIC", "/forum/voievodate-caut-jucatori/new",
          "/forum/voievodate-caut-jucatori/new?poll=1", "/forum/recent", "/forum/search?q=gara", "/forum/notices", "/forum/settings", "/eu", "/semn/",
          "/intra/linked", "/intra/name", "/intra/join", "/intra/join/sure", "/mesaje/", "/en/mesaje/", "/mesaje/new", "/mesaje/settings", "TALK",
          "TALK/report/REPORTED", "/clopotel/", "/intalniri/", "MEETING", "/membri/OTHER/", "/nu-exista/"]  # fmt: skip
DOCUMENT = b"<!doctype html><meta name=viewport content='width=device-width'><body style='margin:0;background:#1a7f37'><h1>Podul</h1><p>Vorbe.</p>"
PANEL = "/admin/playhub-team"
OWNER = [f"{PANEL}/", f"{PANEL}/forum", f"{PANEL}/forum/voievodate-intrebari", f"{PANEL}/forum/zona/comun/noua", f"{PANEL}/sesizari/room/REPORTED", f"{PANEL}/opriti", f"{PANEL}/istoric", f"{PANEL}/noutati", f"{PANEL}/noutati/nou",
         f"{PANEL}/echipa", f"{PANEL}/echipa/numeste", f"{PANEL}/echipa/numeste?nume=NAMED", f"{PANEL}/echipa/HELPER", f"{PANEL}/drepturi",
         "/admin/", "/admin/contact/", "/admin/contact/LETTER", "/admin/contact/?status=read",
         f"{PANEL}/camere", f"{PANEL}/camere/zona/voievodate/noua", f"{PANEL}/camere/zona/principate/noua", f"{PANEL}/camere/voievodate-ajutor",
         f"{PANEL}/camere/{'camera' * 6}", f"{PANEL}/camere/taverna", f"{PANEL}/propuneri", f"{PANEL}/intalniri", "/intalniri/new", "MEETING", "MEETING/edit", "/admin/messages/", "/admin/auth/HELPER", "/admin/avatars/?who=NAMED"]  # fmt: skip
CALLED = ["/eu", "/eu/chemare", "/forum/notices"]
HELPER = ["/eu", "/cont/panel", f"{PANEL}/", f"{PANEL}/sesizari/room/REPORTED", f"{PANEL}/opriti", f"{PANEL}/istoric"]
LONG = "Vezi https://exemplu.ro/" + "o-adresa-foarte-lunga-" * 8 + " și " + "cuvântfărăsfârșit" * 8

LOOK = """() => {
  const wrong = [], wide = innerWidth;
  // small to the eye and 44 px to the finger: the room around it is of a picture laid over it (::before, ::after)
  const small = ".forum-act, .forum-sign, .hub-sign, .hub-act, .hub-more, .hub-row *, .smileys-button, .talk-answer, .talk-more > summary, .forum-reply button, .topic-side button";
  const touch = (e) => Math.max(e.getBoundingClientRect().height, ...["::before", "::after"].map((p) => { const c = getComputedStyle(e, p); return c.content !== "none" && c.position === "absolute" ? parseFloat(c.height) || 0 : 0; }));
  // a line too long for its place, ended by dots there
  const cut = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== "visible") { const r = p.getBoundingClientRect(); return r.right <= wide + 1 && r.left >= -1; } return false; };
  if (document.documentElement.scrollWidth > wide) wrong.push(`the page is ${document.documentElement.scrollWidth} wide`);
  for (const e of document.querySelectorAll("body *")) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || e.closest("details:not([open]) > :not(summary), .skip, .visually-hidden, .contact-trap, .toasts, .tabs-more")) continue;
    const name = `${e.tagName}.${e.className}`;
    if ((r.right > wide + 1 || r.left < -1) && !e.closest(".band, .tabs") && !cut(e)) wrong.push(`${name} is out of the page`);
    if (e.matches(".menu a") && e.scrollWidth > e.clientWidth + 1) wrong.push(`${e.textContent.trim()} is cut in the menu`);
    if (e.matches("button:not(.forum-act), a.button, summary:not(.forum-act), .menu a, .zone a, .leaf, .hub-rooms li a, input:not([type=checkbox], [type=radio], [type=hidden]), textarea")
        && (e.matches(small) ? touch(e) < 43.5 : r.height < 45.5)) wrong.push(`${name} is ${Math.round(r.height)} high`);
  }
  const row = document.querySelector(".hub-rooms a[aria-current]");
  if (row && getComputedStyle(row.querySelector(".hub-room-name")).color !== getComputedStyle(row).color) wrong.push("the name of the room one is in is not seen in the list");
  const say = document.querySelector(".hub-say, .talk-say")?.getBoundingClientRect();
  if (say && (say.top < 0 || say.bottom > innerHeight + 1)) wrong.push("the writing box is out of sight");
  const talk = document.querySelector(".hub-scroll");
  if (talk && talk.querySelector(".hub-line") && talk.scrollHeight - talk.scrollTop - talk.clientHeight > 2) wrong.push("the last message is out of sight");
  return [...new Set(wrong)];
}"""


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    import uvicorn

    app = seeded(make(tmp_path_factory.mktemp("widths"), NEST_ENV="development"))
    one = Browser(app).player("a", "Unnumelungdetotcaresaincapaundeva")
    for name in ("camera" * 6, "inchisa" * 5):  # made in the panel, their names as long as they may be, in one word
        keeping.make(app.state.nest, "voievodate", name, "despre" * 16)
        one.post(f"/discutii/{name}", body=LONG)
    keeping.close(app.state.nest, "inchisa" * 5)
    for body in ("Bună seara!", LONG, *("Un rând." for _ in range(3))):
        one.post("/discutii/taverna", body=body)
        one.post("/discutii/voievodate", body=body)
    topic = one.post("/forum/voievodate-caut-jucatori/new", title="O gară " + "ținutăîmpreună" * 6, body=LONG, poll="1",
                     poll_question="Ce vrei? " + "ținutăîmpreună" * 6, poll_options="Da\n" + "cuvântfărăsfârșit" * 8).headers["location"]  # fmt: skip
    (at,) = problem(app, (1, "O problemă " + "ținutăîmpreună" * 6, LONG))
    idea = propose(one, "O idee " + "ținutăîmpreună" * 6, LONG)
    team = Browser(app).team()
    team.get("/healthz")
    plan = team.c.post("/jocuri/voievodate/propuneri/document", files={"file": ("podul.html", DOCUMENT, "text/html")}, data={
        "csrf_token": team.c.cookies["nest_csrf"], "title": "Podul " + "ținutăîmpreună" * 6, "then": "look", "reviews": "1", "who": "all"}).headers["location"]  # fmt: skip
    assert team.post(plan + "publish").status_code == 303
    meeting = team.post("/intalniri/new", audience="members", title_ro="Seară " + "ținutăîmpreună" * 4, words_ro=LONG[:400], day=f"{datetime.now() + timedelta(days=3):%Y-%m-%d}", hour="20:00",
                        minutes="60", place="/discutii/taverna").headers["location"]  # fmt: skip
    one.post(f"{meeting}/come", on="1")
    one.uid, other = one.me(), Browser(app).player("b", "Unaltnumelungcătoatelumealui")
    other.uid = other.me()
    for body in ("Bună!", LONG, *("Un rând." for _ in range(9))):
        other.post(f"/mesaje/with/{one.uid}", body=body)
    one.post(f"/mesaje/with/{other.uid}", body=LONG)
    one.post("/mesaje/block", user=Browser(app).player("c", "Cineva").me())
    other.post(f"{meeting}/come", on="1")
    other.post("/discutii/taverna", body="@Unnumelungdetotcaresaincapaundeva " + LONG)  # (what the bell tells)
    talk = (f"/mesaje/with/{other.uid}", re.search(r'data-id="(\d+)"', one.get(f"/mesaje/with/{other.uid}").text)[1])
    other.post(f"/mesaje/with/{one.uid}", body="Încă nevăzut.")
    twin = Browser(app).player("d", "Celălaltnumelungcarenuseterminăaici")
    twin.c.cookies.clear()
    with_other = one.post("/intra/join", site="voievodate-alfa").headers["location"].split("state=")[1]
    one.get(f"/intra/back?t={notes.make(KEY, iss='voievodate-alfa', aud='playhub', sub='d' * 43, state=with_other)}", 303)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    app.state.nest._lookups.setdefault("bell.count", []).append(("tests", lambda ask: 120))  # so the bell stands on every page looked at
    yield f"http://127.0.0.1:{port}", {k: one.c.cookies[k] for k in ("nest_session", "nest_vouch")}, topic, at, idea, plan, talk, app, {"MEETING": meeting, "OTHER": str(other.uid)}
    server.should_exit = True
    server.force_exit = True
    thread.join(10)


@pytest.fixture(scope="module")
def chromium():
    known = os.environ.get("CHROMIUM") or next(
        iter(sorted(map(str, Path.home().glob(".cache/ms-playwright/chromium-*/chrome-linux*/chrome")))), None
    )
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(executable_path=known)
        except sync_api.Error as e:
            pytest.skip(f"no Chromium here: {e}")
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def of_the_team(served):
    """The owner, a member who was called, a moderator with the panel open: their sessions, and the numbers in the addresses."""
    import re

    app, topic = served[7], served[2]
    owner, called, helper = Browser(app).team("proprietar@example.ro", "Proprietara"), Browser(app).player("e", "Altnumelungdetotcaresaincapa"), Browser(app).player("f", "Ajutorulcunumelungdetotsaincapa", role="moderator")
    for name in ("Altnumelungdetotcaresaincapa", "Ajutorulcunumelungdetotsaincapa"):  # (one of them of a game's team too)
        assert owner.post(f"{PANEL}/echipa/numeste", nume=name).status_code == 303
    number = re.search(r'name="number" value="(\d+)"', helper.get("/eu/chemare").text)[1]
    helper.post("/eu/chemare", number=number, answer="yes")
    helper.post("/cont/panel/password", new="o parola numai de panou", again="o parola numai de panou")
    lines = re.findall(r'data-id="(\d+)"', called.get("/discutii/voievodate").text)
    for n in lines[1:3]:
        assert called.post(f"/discutii/voievodate/m/{n}", do="report", why="Jignire " + LONG).status_code in (200, 303)
    assert owner.post(f"{PANEL}/sesizari/room/{lines[2]}", what="stop", hours="168", why="Jignire " + LONG[:200]).status_code == 303
    said_apart = called.post(f"/mesaje/with/{helper.me()}", body=LONG)
    assert topic and said_apart.status_code == 303
    with_called = f"/mesaje/with/{called.me()}"
    n = re.search(r'data-id="(\d+)"', helper.get(with_called).text)[1]
    assert helper.post(f"{with_called}/report/{n}", reason="Jignire " + LONG[:200]).status_code == 200
    letter = Message(topic="voievodate", name="Unnumelungdetotcaresaincapaundeva", email="oadresadeemailcatsepoatedelunga@exemplu.example.org", body=LONG)
    with owner.db.session() as s, s.begin():
        s.add(letter)
        s.flush()
        number = letter.id
    said = {"LETTER": str(number), "REPORTED": lines[1], "NAMED": "Unnumelungdetotcaresaincapaundeva", "HELPER": str(helper.me())}
    return {"owner": owner, "called": called, "helper": helper}, said


@pytest.mark.parametrize("large", [False, True], ids=["text", "text-twice"])
@pytest.mark.parametrize("who", ["owner", "called", "helper"])
def test_the_teams_pages_hold_on_every_width(served, of_the_team, chromium, who, large):
    people, said = of_the_team
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    context.add_cookies([{"name": "nest_session", "value": people[who].c.cookies["nest_session"], "url": served[0]}])
    page = context.new_page()
    paths = {"owner": OWNER, "called": CALLED, "helper": HELPER}[who]
    for word, number in (said | served[8]).items():
        paths = [p.replace(word, number) for p in paths]
    wrong = _looked_at(page, served[0], paths, large)
    context.close()
    assert not wrong, "\n".join(wrong[:40])


def _looked_at(page, address, paths, large):
    wrong = []
    for path in paths:
        for width, height in SIZES:
            page.set_viewport_size({"width": width, "height": height})
            if width == SIZES[0][0]:
                answer = page.goto(address + path)
                if path.startswith(("/admin", "/eu")) and answer.status != 200:
                    wrong.append(f"{path}: {answer.status}")
                if large:
                    page.evaluate("document.documentElement.style.fontSize = '200%'")
            page.evaluate("new Promise((done) => requestAnimationFrame(() => setTimeout(done, 20)))")
            wrong += [f"{path} at {width}x{height}: {w}" for w in page.evaluate(LOOK)]
    return wrong


@pytest.mark.parametrize("large", [False, True], ids=["text", "text-twice"])
@pytest.mark.parametrize("who", ["visitor", "member"])
def test_every_page_holds_on_every_width(served, chromium, who, large):
    address, cookies, topic, at, idea, plan, (talk, reported), _app, said = served
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    if who == "member":
        context.add_cookies([{"name": k, "value": v, "url": address} for k, v in cookies.items()])
    paths = [{"TOPIC": topic, "PROBLEM": at, "IDEA": idea}.get(p, p).replace("PLAN", plan).replace("TALK", talk).replace("REPORTED", reported).replace("MEETING", said["MEETING"]).replace("OTHER", said["OTHER"])
             for p in (VISITOR if who == "visitor" else MEMBER)]  # fmt: skip
    wrong = _looked_at(context.new_page(), address, paths, large)
    context.close()
    assert not wrong, "\n".join(wrong[:40])


def test_the_room_one_is_in_is_in_sight_in_a_long_list(served, chromium):
    context = chromium.new_context(locale="ro-RO", service_workers="block", viewport={"width": 1024, "height": 400})
    context.add_cookies([{"name": k, "value": v, "url": served[0]} for k, v in served[1].items()])
    page = context.new_page()
    page.goto(f"{served[0]}/discutii/{'inchisa' * 5}")  # the last of them
    page.wait_for_function("""() => {
      const list = document.querySelector(".hub-rooms"), a = list.getBoundingClientRect(), b = list.querySelector("[aria-current]").getBoundingClientRect();
      return list.scrollHeight > list.clientHeight && b.top >= a.top && b.bottom <= a.bottom;
    }""", timeout=5000)
    assert page.evaluate("scrollY") == 0
    context.close()


@pytest.mark.parametrize("scripts", [True, False], ids=["scripts", "no-scripts"])
@pytest.mark.parametrize("size", [(320, 640), (360, 740), (740, 360)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_document_is_drawn_on_a_phone(served, chromium, size, scripts):
    """The frame, once scrolled to, and the document alone. (Looked at in the window, as a reader has it: a photograph of the
    whole page at once shows a frame that was never in sight as blank, which is the photograph's fault and not the page's.)"""
    address, plan = served[0], served[5]
    context = chromium.new_context(locale="ro-RO", service_workers="block", viewport=dict(zip(("width", "height"), size, strict=True)),
                                   is_mobile=True, has_touch=True, java_script_enabled=scripts)  # fmt: skip
    page = context.new_page()
    for road in (plan, plan + "read"):
        page.goto(address + road)
        frame = page.locator("iframe.proposal-frame")
        frame.scroll_into_view_if_needed()
        box = frame.bounding_box()
        assert box["width"] >= size[0] * 0.8 and box["height"] >= min(200, size[1] * 0.5), (road, box)
        x, y = box["x"] + box["width"] / 2, max(box["y"], 0) + (min(box["y"] + box["height"], size[1]) - max(box["y"], 0)) * 0.9
        for _ in range(50):
            seen = Image.open(io.BytesIO(page.screenshot())).convert("RGB").getpixel((int(x), int(y)))
            if seen == (0x1A, 0x7F, 0x37):
                break
            page.wait_for_timeout(100)
        assert seen == (0x1A, 0x7F, 0x37), (road, seen)
    context.close()


def _signed_in(chromium, served, cookies=None, **more):
    context = chromium.new_context(locale="ro-RO", service_workers="block", **more)
    context.add_cookies([{"name": k, "value": v, "url": served[0]} for k, v in (cookies or served[1]).items()])
    return context


def test_the_bell_keeps_its_number_with_the_one_question_of_the_letters(served, chromium):
    context, asked = _signed_in(chromium, served), []
    page = context.new_page()

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(json=[{"unread": 3, "bell": 2}, {"unread": 0, "bell": 0}, {"unread": 1}][len(asked) - 1])

    page.route("**/mesaje/unread", answer)
    page.goto(served[0] + "/discutii/taverna")
    seen = """[document.title, ...["bell", "unread"].map((of) => { const e = document.querySelector(`[data-${of}]`); return e.hidden ? "" : e.firstElementChild.textContent; })]"""
    title = page.title()
    assert title.startswith("(99+) ") and page.evaluate(seen)[1] == "99+"
    title = title.removeprefix("(99+) ")
    ask = "new Promise((done) => { document.dispatchEvent(new Event('nest:messages')); setTimeout(done, 300); })"
    page.evaluate(ask)
    assert page.evaluate(seen) == [f"(2) {title}", "2", "3"]
    page.evaluate(ask)
    assert page.evaluate(seen) == [title, "", ""]
    page.evaluate(ask)  # an answer that says nothing of the bell leaves it as it is
    assert page.evaluate(seen) == [title, "", "1"] and len(asked) == 3
    context.close()


def test_no_bell_for_a_visitor_nor_where_nobody_answers_it(served, chromium):
    context = chromium.new_context(service_workers="block")
    page = context.new_page()
    page.goto(served[0])
    assert page.locator(".bell").count() == 0 and page.locator(".menu .px").count() == 4
    context.close()
    context, answers = _signed_in(chromium, served), served[7].state.nest._lookups
    kept = answers.pop("bell.count")
    try:
        page = context.new_page()
        page.goto(served[0])
        assert page.locator(".bell").count() == 0 and page.locator(".menu .px").count() == 5
    finally:
        answers["bell.count"] = kept
        context.close()


@pytest.mark.parametrize("where", ["/discutii/taverna", "/discutii/voievodate", "TOPIC", "TALK"])
def test_with_the_keyboard_up_the_first_tap_sends(served, chromium, where):
    """The menu at the bottom, away while one writes, comes back only after the tap that took the focus is done (0.1.3): else the
    page moves under the finger and the press on the button is nobody's."""
    path = {"TOPIC": served[2], "TALK": served[6][0]}.get(where, where)
    writer = Browser(served[7]).player("g", "Voica")  # (the others may have been kept from writing by the team's pages)
    cookies = {"nest_session": writer.c.cookies["nest_session"]}
    context = _signed_in(chromium, served, cookies, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = context.new_page()
    page.goto(served[0] + path)
    sent, finger = [], context.new_cdp_session(page)
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and not r.url.endswith("/read") else None)
    form = page.locator("form:has(textarea[name=body])").last
    form.locator("textarea").tap()
    page.wait_for_function("document.activeElement.matches('textarea')")  # (the keyboard comes after it, never before)
    page.set_viewport_size({"width": 390, "height": 460})  # as Android does with its keyboard
    page.wait_for_timeout(300)
    assert not page.locator(".menu").is_visible()
    page.keyboard.type("Vin și eu")
    button = form.locator("button:not([type=button])").last
    button.scroll_into_view_if_needed()
    page.wait_for_timeout(100)
    box = button.bounding_box()
    middle = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
    finger.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [middle]})
    page.wait_for_timeout(60)
    finger.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(800)
    assert len(sent) == 1, sent
    context.close()


PHONE = {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}


def test_what_people_say_wears_the_look(served, chromium):
    """One's own on the right and another's on the left; a post's stitched edge in its writer's colour; the site's own buttons are
    painted in a game's colour and the modules' small ones are not."""
    context = _signed_in(chromium, served, **PHONE)
    page = context.new_page()
    page.goto(served[0] + "/discutii/taverna")
    own = page.evaluate("""() => { const r = document.querySelector(".hub-mine > .hub-said").getBoundingClientRect(); return [r.left, innerWidth - r.right]; }""")
    assert own[0] > 40 and own[1] <= 15, own
    page.goto(served[0] + served[6][0])
    left, right = page.evaluate("""() => { const r = document.querySelector(".talk-line:not(.talk-mine)").getBoundingClientRect(); return [r.left, innerWidth - r.right]; }""")
    assert left <= 15 and right > 40, (left, right)
    page.goto(served[0] + served[2])
    ink, edge, theirs, sent = page.evaluate("""() => {
      const post = document.querySelector(".forum-p:not(.forum-p-mine)") || document.querySelector(".forum-p"), of = (e, p) => getComputedStyle(e, p).backgroundColor;
      const probe = document.body.appendChild(document.createElement("i")); probe.style.background = post.matches(".forum-p-mine") ? "#b0701c" : post.dataset.ink;
      const small = [...document.querySelectorAll(".smileys-button, .forum-sign, .forum-more > summary, .forum-answer")].map((e) => of(e));
      return [of(probe), of(post, "::before"), small, of(document.querySelector("#reply button[type=submit]"))];
    }""")
    assert ink == edge and theirs and sent not in theirs, (ink, edge, theirs, sent)
    context.close()


def test_the_answers_box_stands_on_the_phones_menu(served, chromium):
    context = _signed_in(chromium, served, **PHONE | {"viewport": {"width": 390, "height": 560}})  # (lower than the topic)
    page = context.new_page()
    page.goto(served[0] + served[2])
    page.locator("a.forum-answer[data-post]").first.click()
    page.evaluate("scrollTo(0, 0)")
    page.wait_for_timeout(300)
    box, menu = page.locator("form.forum-near").bounding_box(), page.locator(".menu").bounding_box()
    under = menu["y"] if page.locator(".menu").is_visible() else 560
    assert abs(box["y"] + box["height"] - under) <= 1.5 and box["x"] == 0 and box["width"] == 390, (box, menu)
    strip = page.locator(".forum-answering").bounding_box()
    assert strip["y"] >= box["y"] and page.locator("#reply-body").bounding_box()["y"] > strip["y"]
    context.close()


def test_the_forums_pages(served, chromium):
    """The common one, whose rows and ways to the games stand side by side where there is room; a game's, with its five sections, those one may not
    open yet too; what is being discussed in each, by whom and when."""
    context = _signed_in(chromium, served, viewport={"width": 1366, "height": 800})
    page = context.new_page()
    names = "[...document.querySelectorAll('.fo-list b')].map((e) => e.textContent)"
    page.goto(served[0] + "/forum/")
    assert set(page.evaluate(names)) == {"Istoria noastră", "Firul poveștii", "Propuneri pentru PlayHub", "Despre PlayHub"}
    main, side = page.locator(".fo-main").bounding_box(), page.locator(".fo-side").bounding_box()
    assert side["x"] >= main["x"] + main["width"] and page.locator(".fo-game").count() == 3
    page.goto(served[0] + "/jocuri/voievodate/forum/")
    assert page.evaluate(names) == ["Întrebări", "Ghiduri și povești", "Propuneri", "Probleme", "Caut jucători"]
    assert "rgba(0, 0, 0, 0)" not in page.evaluate("[...document.querySelectorAll('.fo-row:not(.fo-off) .fo-sign')].map((e) => getComputedStyle(e).backgroundColor)")
    first = page.locator(".fo-topic")
    assert first.count() >= 1 and any("Ai început subiectul · azi, " in t for t in first.all_inner_texts()), first.all_inner_texts()
    page.set_viewport_size({"width": 360, "height": 740})
    main, side = page.locator(".fo-main").bounding_box(), page.locator(".fo-side").bounding_box()
    assert side["y"] >= main["y"] + main["height"]
    context.close()
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    page = context.new_page()
    page.goto(served[0] + "/jocuri/voievodate/forum/")
    assert page.evaluate(names) == ["Întrebări", "Ghiduri și povești", "Propuneri", "Probleme", "Caut jucători"] and page.locator(".fo-off").count() >= 3
    context.close()


def test_one_writes_answers_and_corrects_in_a_box_as_wide_as_the_place(served, chromium):
    """Some lines high, its buttons and Send under it; on a phone one line until somebody writes. What is marked is seen bold."""
    fresh = Browser(served[7]).player("w", "Condeiul")  # (the member of the other pages has written as much as one may for now)
    context = chromium.new_context(locale="ro-RO", service_workers="block", viewport={"width": 1366, "height": 800})
    context.add_cookies([{"name": k, "value": fresh.c.cookies[k], "url": served[0]} for k in ("nest_session", "nest_vouch") if k in fresh.c.cookies])
    page = context.new_page()

    def whole(box, form):
        b, f = page.locator(box).bounding_box(), page.locator(form).bounding_box()
        assert b["height"] >= 90 and b["width"] >= min(f["width"], 800) - 60, (box, b, f)
        bar, send = page.locator(f"{form} .marks-bar").bounding_box(), page.locator(f"{form} button:not([type=button])").last.bounding_box()
        assert min(bar["y"], send["y"]) >= b["y"] + b["height"] and bar["x"] + bar["width"] <= send["x"], (bar, send)

    page.goto(served[0] + "/discutii/taverna")
    page.wait_for_selector(".marks-bar")
    whole(".hub-say textarea", ".hub-say")
    page.locator(".hub-say textarea").click()
    page.keyboard.type("ne vedem diseara")
    page.keyboard.press("Control+Shift+ArrowLeft")
    page.keyboard.press("Control+b")
    page.locator(".hub-say > button:not([class])").click()
    page.wait_for_selector(".hub-line:not(.hub-sending) .hub-body strong")
    page.locator(".hub-line .hub-body").last.hover()
    page.locator(".hub-act[data-do=edit]").click()
    whole(".hub-say textarea", ".hub-say")
    assert "*" in page.locator(".hub-say textarea").input_value()
    phone = chromium.new_context(locale="ro-RO", service_workers="block", viewport={"width": 390, "height": 844})  # (nothing begun there)
    phone.add_cookies(context.cookies())
    context.close()
    page = phone.new_page()
    page.goto(served[0] + "/discutii/taverna")
    page.wait_for_selector(".marks-bar", state="attached")
    assert page.locator(".hub-say textarea").bounding_box()["height"] < 60
    page.locator(".hub-say textarea").click()
    whole(".hub-say textarea", ".hub-say")
    phone.close()


def test_the_discussions_open_at_the_first_room_where_there_is_room(served, chromium):
    context = _signed_in(chromium, served, viewport={"width": 1366, "height": 800})
    page = context.new_page()
    page.goto(served[0] + "/")
    link = page.locator("a[data-wide]").first
    assert link.get_attribute("href") == "/discutii/taverna"
    page.set_viewport_size({"width": 390, "height": 800})
    page.locator('a[data-wide][href="/discutii/"]').first.wait_for(state="attached")
    context.close()
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    page = context.new_page()
    page.goto(served[0] + "/")
    assert page.locator("a[data-wide]").count() == 0 and page.locator('nav a[href="/discutii/"]').count() >= 1  # a visitor: the list
    context.close()


def test_without_scripts_and_with_less_movement(served, chromium):
    context = _signed_in(chromium, served, java_script_enabled=False, **PHONE)
    page = context.new_page()
    page.goto(served[0] + "/discutii/taverna")
    more = page.locator(".hub-mine .hub-more").last  # a page of its own for what one may do with a message
    assert more.is_visible() and more.bounding_box()["width"] >= 24
    page.goto(served[0] + served[2])
    page.locator(".forum-more > summary").first.click()
    assert page.locator(".forum-more[open] .forum-menu").first.is_visible()
    page.locator("a.forum-answer[data-post]").first.click()
    page.wait_for_load_state()
    assert "answer=" in page.url and page.locator(".forum-answering").is_visible()
    context.close()
    context = _signed_in(chromium, served, reduced_motion="reduce", **PHONE)
    page = context.new_page()
    for path in ("/discutii/taverna", served[2], served[6][0], "/forum/", "/"):
        page.goto(served[0] + path)
        moving = page.evaluate("document.getAnimations().filter((a) => (a.effect.getComputedTiming().activeDuration || 0) > 20).map((a) => a.animationName || a.transitionProperty)")
        assert not moving, (path, moving)
    context.close()
