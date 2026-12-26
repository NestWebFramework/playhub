"""The site on every width it must hold, from a small phone to a wide screen, and with the text twice as large:
nothing wider than the page, the writing box in sight, what one taps large enough. Needs a browser, which the
site itself does not: without Playwright and its Chromium these are skipped.

    uv run --with playwright pytest tests/test_widths.py"""

import os
import re
import socket
import threading
import time
from pathlib import Path

import pytest
from conftest import KEY, Browser, make, problem, propose, seeded
from nest_vouch import notes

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
          "/confidentialitate/", "/discutii/", "/discutii/taverna", "/discutii/voievodate", "/discutii/anunturi", "/discutii/blocked", "/forum/",
          "/forum/voievodate-caut-jucatori/", "/jocuri/voievodate/probleme/", "PROBLEM", "/jocuri/voievodate/propuneri/", "/jocuri/voievodate/propuneri/board",
          "/jocuri/voievodate/propuneri/new", "IDEA", "/forum/firul-povestii/", "TOPIC", "/forum/voievodate-caut-jucatori/new",
          "/forum/voievodate-caut-jucatori/new?poll=1", "/forum/recent", "/forum/search?q=gara", "/forum/notices", "/forum/settings", "/eu", "/semn/",
          "/intra/linked", "/intra/name", "/intra/join", "/intra/join/sure", "/mesaje/", "/en/mesaje/", "/mesaje/new", "/mesaje/settings", "TALK",
          "TALK/report/REPORTED", "/nu-exista/"]  # fmt: skip
LONG = "Vezi https://exemplu.ro/" + "o-adresa-foarte-lunga-" * 8 + " și " + "cuvântfărăsfârșit" * 8

LOOK = """() => {
  const wrong = [], wide = innerWidth;
  if (document.documentElement.scrollWidth > wide) wrong.push(`the page is ${document.documentElement.scrollWidth} wide`);
  for (const e of document.querySelectorAll("body *")) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || e.closest("details:not([open]) > :not(summary), .skip, .visually-hidden, .toasts")) continue;
    const name = `${e.tagName}.${e.className}`;
    if ((r.right > wide + 1 || r.left < -1) && !e.closest(".band")) wrong.push(`${name} is out of the page`);
    if (e.matches(".menu a") && e.scrollWidth > e.clientWidth + 1) wrong.push(`${e.textContent.trim()} is cut in the menu`);
    if (e.matches("button:not(.forum-act), a.button, summary:not(.forum-act), .menu a, .zone a, .leaf, .hub-rooms li a, input:not([type=checkbox], [type=radio], [type=hidden]), textarea")
        && r.height < 45.5) wrong.push(`${name} is ${Math.round(r.height)} high`);
  }
  const say = document.querySelector(".hub-say, .talk-say")?.getBoundingClientRect();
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
    topic = one.post("/forum/voievodate-caut-jucatori/new", title="O gară " + "ținutăîmpreună" * 6, body=LONG, poll="1",
                     poll_question="Ce vrei? " + "ținutăîmpreună" * 6, poll_options="Da\n" + "cuvântfărăsfârșit" * 8).headers["location"]  # fmt: skip
    (at,) = problem(app, (1, "O problemă " + "ținutăîmpreună" * 6, LONG))
    idea = propose(one, "O idee " + "ținutăîmpreună" * 6, LONG)
    one.uid, other = one.me(), Browser(app).player("b", "Unaltnumelungcătoatelumealui")
    other.uid = other.me()
    for body in ("Bună!", LONG, *("Un rând." for _ in range(9))):
        other.post(f"/mesaje/with/{one.uid}", body=body)
    one.post(f"/mesaje/with/{other.uid}", body=LONG)
    one.post("/mesaje/block", user=Browser(app).player("c", "Cineva").me())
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
    yield f"http://127.0.0.1:{port}", {k: one.c.cookies[k] for k in ("nest_session", "nest_vouch")}, topic, at, idea, talk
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


@pytest.mark.parametrize("large", [False, True], ids=["text", "text-twice"])
@pytest.mark.parametrize("who", ["visitor", "member"])
def test_every_page_holds_on_every_width(served, chromium, who, large):
    address, cookies, topic, at, idea, (talk, reported) = served
    context = chromium.new_context(locale="ro-RO", service_workers="block")
    if who == "member":
        context.add_cookies([{"name": k, "value": v, "url": address} for k, v in cookies.items()])
    page, wrong = context.new_page(), []
    for path in VISITOR if who == "visitor" else MEMBER:
        path = {"TOPIC": topic, "PROBLEM": at, "IDEA": idea}.get(path, path).replace("TALK", talk).replace("REPORTED", reported)
        for width, height in SIZES:
            page.set_viewport_size({"width": width, "height": height})
            if width == SIZES[0][0]:
                page.goto(address + path)
                if large:
                    page.evaluate("document.documentElement.style.fontSize = '200%'")
            page.evaluate("new Promise((done) => requestAnimationFrame(() => setTimeout(done, 20)))")
            wrong += [f"{path} at {width}x{height}: {w}" for w in page.evaluate(LOOK)]
    context.close()
    assert not wrong, "\n".join(wrong[:40])
