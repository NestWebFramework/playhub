"""The site on every width it must hold, from a small phone to a wide screen, and with the text twice as large:
nothing wider than the page, the writing box in sight, what one taps large enough. Needs a browser, which the
site itself does not: without Playwright and its Chromium these are skipped.

    uv run --with playwright pytest tests/test_widths.py"""

import os
import socket
import threading
import time
from pathlib import Path

import pytest
from conftest import Browser, make, seeded
from nest_contact.models import Message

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
VISITOR = ["/", "/discutii/", "/discutii/anunturi", "/forum/", "/forum/voievodate-ghiduri/", "/jocuri/voievodate/", "/jocuri/voievodate/noutati/",
           "/noutati/", "/intra/", "/cont/login", "/en/", "/discutii/taverna"]  # fmt: skip
MEMBER = ["/", "/jocuri/", "/jocuri/voievodate/", "/jocuri/republici/", "/jocuri/voievodate/noutati/", "/noutati/", "/regulile-casei/",
          "/confidentialitate/", "/scrie-ne/", "/discutii/", "/discutii/taverna", "/discutii/voievodate", "/discutii/anunturi", "/discutii/blocked", "/forum/",
          "/forum/voievodate-propuneri/", "/forum/voievodate-probleme/", "/forum/firul-povestii/", "TOPIC", "/forum/voievodate-propuneri/new",
          "/forum/voievodate-propuneri/new?poll=1", "/forum/recent", "/forum/search?q=gara", "/forum/notices", "/forum/settings", "/eu",
          "/intra/linked", "/intra/name", "/nu-exista/"]  # fmt: skip
PANEL = "/admin/playhub-team"
OWNER = [f"{PANEL}/", f"{PANEL}/sesizari/room/REPORTED", f"{PANEL}/opriti", f"{PANEL}/istoric", f"{PANEL}/noutati", f"{PANEL}/noutati/nou",
         f"{PANEL}/echipa", f"{PANEL}/echipa/numeste", f"{PANEL}/echipa/numeste?nume=NAMED", f"{PANEL}/echipa/HELPER", f"{PANEL}/drepturi",
         "/admin/", "/admin/contact/", "/admin/contact/LETTER", "/admin/contact/?status=read"]  # fmt: skip
CALLED = ["/eu", "/eu/chemare", "/forum/notices"]
HELPER = ["/eu", "/cont/panel", f"{PANEL}/", f"{PANEL}/sesizari/room/REPORTED", f"{PANEL}/opriti", f"{PANEL}/istoric"]
LONG = "Vezi https://exemplu.ro/" + "o-adresa-foarte-lunga-" * 8 + " și " + "cuvântfărăsfârșit" * 8

LOOK = """() => {
  const wrong = [], wide = innerWidth;
  if (document.documentElement.scrollWidth > wide) wrong.push(`the page is ${document.documentElement.scrollWidth} wide`);
  for (const e of document.querySelectorAll("body *")) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || e.closest("details:not([open]) > :not(summary), .skip, .visually-hidden, .contact-trap, .toasts, .tabs-more")) continue;
    const name = `${e.tagName}.${e.className}`;
    if ((r.right > wide + 1 || r.left < -1) && !e.closest(".band, .tabs")) wrong.push(`${name} is out of the page`);
    if (e.matches("button:not(.forum-act), a.button, summary:not(.forum-act), .menu a, .zone a, .leaf, .hub-rooms li a, input:not([type=checkbox], [type=radio], [type=hidden]), textarea")
        && r.height < 45.5) wrong.push(`${name} is ${Math.round(r.height)} high`);
  }
  const say = document.querySelector(".hub-say")?.getBoundingClientRect();
  if (say && (say.top < 0 || say.bottom > innerHeight + 1)) wrong.push("the writing box is out of sight");
  const talk = document.querySelector(".hub-scroll");
  if (talk && talk.scrollHeight - talk.scrollTop - talk.clientHeight > 2) wrong.push("the last message is out of sight");
  return [...new Set(wrong)];
}"""


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    import uvicorn

    app = seeded(make(tmp_path_factory.mktemp("widths"), NEST_ENV="development"))
    one = Browser(app).player("a", "Unnumelungdetotcaresaincapaundeva")
    for body in ("Bună seara!", LONG, *("Un rând." for _ in range(3))):
        one.post("/discutii/taverna", body=body)
        one.post("/discutii/voievodate", body=body)
    topic = one.post("/forum/voievodate-propuneri/new", title="O gară " + "ținutăîmpreună" * 6, body=LONG, poll="1",
                     poll_question="Ce vrei? " + "ținutăîmpreună" * 6, poll_options="Da\n" + "cuvântfărăsfârșit" * 8).headers["location"]  # fmt: skip
    one.post("/forum/voievodate-probleme/new", title="O problemă", body="Ceva.")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", one.c.cookies["nest_session"], topic, app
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

    app, topic = served[3], served[2]
    owner, called, helper = Browser(app).team(), Browser(app).player("b", "Altnumelungdetotcaresaincapa"), Browser(app).player("c", "Ajutorulcunumelungdetotsaincapa")
    for name, role in (("Altnumelungdetotcaresaincapa", "redactor"), ("Ajutorulcunumelungdetotsaincapa", "moderator")):
        assert owner.post(f"{PANEL}/echipa/numeste", nume=name, role=role, where=["comun", "voievodate", "principate"]).status_code == 303
    number = re.search(r'name="number" value="(\d+)"', helper.get("/eu/chemare").text)[1]
    helper.post("/eu/chemare", number=number, answer="yes")
    helper.post("/cont/panel/password", new="o parola numai de panou", again="o parola numai de panou")
    lines = re.findall(r'data-id="(\d+)"', called.get("/discutii/voievodate").text)
    for n in lines[1:3]:
        assert called.post(f"/discutii/voievodate/m/{n}", do="report", why="Jignire " + LONG).status_code == 200
    assert owner.post(f"{PANEL}/sesizari/room/{lines[2]}", what="stop", hours="168", why="Jignire " + LONG[:200]).status_code == 303
    assert topic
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
    for word, number in said.items():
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
    address, session, topic, _ = served
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    if who == "member":
        context.add_cookies([{"name": "nest_session", "value": session, "url": address}])
    wrong = _looked_at(context.new_page(), address, [topic if p == "TOPIC" else p for p in (VISITOR if who == "visitor" else MEMBER)], large)
    context.close()
    assert not wrong, "\n".join(wrong[:40])
