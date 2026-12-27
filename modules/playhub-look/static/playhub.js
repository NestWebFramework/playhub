// What waits for the one signed in: the private messages beside their name in the menu, the answers and names at the bell and
// in the title of the tab. One question for both, asked again while the page is in sight.
(() => {
  const letters = document.querySelectorAll("[data-unread]"), bells = document.querySelectorAll("[data-bell]");
  if (!letters.length && !bells.length) return;
  const title = document.title;
  let rang = bells[0] && !bells[0].hidden ? parseInt(bells[0].textContent.replace("99+", "100"), 10) : 0;
  const said = (n) => (n < 100 ? n : "99+");
  const show = (marks, n) => marks.forEach((mark) => { mark.firstElementChild.textContent = said(n); mark.hidden = !n; });
  const tell = (n) => { document.title = n ? `(${said(n)}) ${title}` : title; };
  if (rang) tell(rang);
  const look = async () => {
    if (document.hidden) return;
    const r = await fetch("/mesaje/unread", { headers: { Accept: "application/json" } }).catch(() => null);
    if (!r?.ok) return;
    const { unread = 0, bell } = await r.json();
    show(letters, unread);
    if (bell === undefined || !bells.length) return;
    show(bells, bell);
    tell(bell);
    for (const b of bells) b.parentElement.classList.toggle("rings", bell > rang);
    rang = bell;
  };
  setInterval(look, 60000);
  for (const e of ["visibilitychange", "nest:messages", "nest:bell"]) document.addEventListener(e, look);
  addEventListener("pageshow", (e) => { if (e.persisted) look(); });
})();
// The on-screen keyboard: while one writes, the menu at the bottom gives way, and where the browser does not
// make the page shorter by itself (iPhone) the rooms are told how much of it is covered.
(() => {
  const root = document.documentElement, view = window.visualViewport;
  if (!view) return;
  let tall = innerHeight;
  const writes = () => !!document.activeElement?.matches("textarea, input:not([type=checkbox]):not([type=radio])");
  const look = () => {
    if (!writes()) tall = innerHeight;
    const covered = Math.max(0, innerHeight - view.height * view.scale);
    const typing = writes() && (covered > 100 || tall - innerHeight > 100);
    root.classList.toggle("typing", typing);
    root.style.setProperty("--keys", typing ? `${Math.round(covered)}px` : "0px");
    if (typing && covered > 100 && document.body.classList.contains("in-rooms")) scrollTo(0, 0);
  };
  view.addEventListener("resize", look);
  // the menu comes back only after the tap that took the focus is done: else the page moves under the finger, and the
  // first press on a button sends nothing
  addEventListener("focusin", () => (writes() ? look() : setTimeout(look, 50)));
  addEventListener("focusout", () => setTimeout(look, 50));
  // a menu opened with <details> closes at a press elsewhere
  addEventListener("click", (e) => {
    for (const d of document.querySelectorAll("details.choose[open]")) if (!d.contains(e.target)) d.open = false;
  });
})();
// A room: how many are here, and who, at its head on a phone; the card "nobody has written since yesterday" goes once somebody has;
// on a computer a message's menu opens beside what was pressed, wholly in sight.
(() => {
  const aside = document.querySelector(".hub-here ul"), now = document.querySelector(".room-now span"), faces = document.querySelector(".room-faces");
  if (aside && now) new MutationObserver(() => {
    now.textContent = aside.children.length + (parseInt(document.querySelector(".hub-rest:not([hidden]) span")?.textContent, 10) || 0);
    faces?.replaceChildren(...[...aside.querySelectorAll(".hub-face svg")].slice(0, 3).map((icon) => icon.cloneNode(true)));
  }).observe(aside, { childList: true });
  const quiet = document.querySelector(".room-quiet"), said = document.querySelector(".hub-lines");
  if (quiet && said) new MutationObserver(() => { if (said.lastElementChild?.id !== `m-${quiet.dataset.after}`) quiet.remove(); }).observe(said, { childList: true });
  const menu = document.querySelector(".hub-dialog");
  if (!menu) return;
  let by = null;
  addEventListener("click", (e) => { const from = e.target.closest?.(".hub-line .hub-more, .hub-line a.hub-name, .hub-signers"); if (from && !menu.contains(from)) by = from.getBoundingClientRect(); }, true);
  const place = () => {
    if (!menu.open || !by || innerWidth < 700) { menu.removeAttribute("data-by"); return; }
    menu.dataset.by = "";
    const at = (px, size, whole) => `${Math.round(Math.max(8, Math.min(px, whole - size - 8)))}px`;
    menu.style.setProperty("--by-x", at(menu.matches(".hub-person") ? by.left : by.right - menu.offsetWidth, menu.offsetWidth, innerWidth));
    menu.style.setProperty("--by-y", at(by.bottom + 8, menu.offsetHeight, innerHeight));
  };
  new MutationObserver(place).observe(menu, { attributes: true, attributeFilter: ["open"] });
  if (window.ResizeObserver) new ResizeObserver(place).observe(menu);
})();

// private messages under a finger: a tap on a message opens and closes its menu, as in the rooms (its ⋯ is not shown there, said.css)
(() => {
  const lines = document.querySelector(".talk-lines");
  if (!lines || !matchMedia("(hover: none)").matches) return;
  lines.addEventListener("click", (e) => {
    const menu = e.target.closest(".talk-line")?.querySelector(".talk-more");
    if (!menu || e.target.closest("a, button, summary, details, input, label") || !getSelection().isCollapsed) return;
    const open = !menu.open;
    setTimeout(() => { menu.open = open; }); // (after the press that closes what was open)
  });
})();

// the forum: the row of signs closes by a press beside it, or by Esc
(() => {
  const open = () => document.querySelectorAll(".forum-sign-add[open]");
  document.addEventListener("click", (e) => { for (const d of open()) if (!d.contains(e.target)) d.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") for (const d of open()) { d.open = false; d.querySelector("summary").focus(); } });
})();
// On a wide window the discussions open at the first room, with the list beside it; on a phone, at the list.
(() => {
  const link = document.querySelector("a[data-wide]"), wide = matchMedia("(min-width: 700px)");
  if (!link) return;
  const list = link.getAttribute("href"), lead = () => link.setAttribute("href", wide.matches ? link.dataset.wide : list);
  lead();
  wide.addEventListener("change", lead);
})();
