// How many private messages wait, beside their name in the menu: asked again while the page is in sight.
(() => {
  const mark = document.querySelector("[data-unread]");
  if (!mark) return;
  const look = async () => {
    if (document.hidden) return;
    const r = await fetch("/mesaje/unread", { headers: { Accept: "application/json" } }).catch(() => null);
    if (!r?.ok) return;
    const { unread } = await r.json();
    mark.firstElementChild.textContent = unread < 100 ? unread : "99+";
    mark.hidden = !unread;
  };
  setInterval(look, 60000);
  document.addEventListener("visibilitychange", look);
  document.addEventListener("nest:messages", look);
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
