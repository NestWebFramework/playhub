# PlayHub — playhub.ro

**Version 0.1.0** (in `module.yml`; raise it there and here together) · port 8540 · built with [Nest](https://nest-framework.org)

The meeting place of those who play Voievodate and wait for Principate and Republici: rooms to talk in, a forum,
a page for each game, the news. Text only. Nobody registers here: a player comes in with the account they have in
a game's world, which says "one of ours" and nothing else. Romanian first, English beside it.

```
module.yml                 the site: its modules, the rooms (hub:), the worlds one comes in from (vouch_from)
games.yml                  the three games (texts, colours, worlds, portals) and every place where one writes, with who reads it
guide.json                 the guide's pages, for the cards in the rooms (tools/guide.py writes it)
modules/playhub-look/      the look: the frame, the band, the fonts, the pictures, the pages coming in
modules/playhub-site/      who reads each place (levels.py), home, the games' zones, news, one's own page
static/site.css            the rooms, the forum and the news in the site's look
site/ro, site/en           the first texts (pages, news), put in place once, at the first start
```

```sh
uv sync
./run-local.sh                                      # http://localhost:8540, its data in ../.work/playhub-ws
uv run pytest                                       # the site
uv run --with playwright pytest tests/test_widths.py  # every page on every width (needs a Chromium)
```

**A game's zone.** Each game has its pages in its own colour, under its own menu: its page, its news, its room, its boards.
A page is in a zone by what it shows, whatever its address. What belongs to all the games is under PlayHub.

**Who reads what** is one table, `places` in `games.yml`, asked by every road to a place (`levels.py`): everyone, members, a
game's players, a game's team, PlayHub's team. A place not written there is the team's alone. What one may not read is not
found, as if it were not there. A level made stricter holds at once; one made looser waits while there is anything written
under the old one (the log says so; the levels in force are in the workspace's `playhub-levels.json`).

**A game that opens:** `playable: true` in `games.yml`, its world `on` in `vouch_from`. Its missing boards are made at the next
start, and its players' places become theirs alone. A new game also needs its space and its two rooms (`hub:`), its boards'
group (`forum:`) and its portal (`releases`) in `module.yml`; a test says what is missing.

**The games' releases come by themselves** from their portals (`https://<portal>/releases.json`, Nest's `releases` module), with
their pictures, kept here: a portal that is down takes nothing away. The team's own news stand in the same list by date.

After the first start the texts, the news and the boards are the team's, in the admin panel (`/admin`): the files in
`site/` are not read again. **The house rules and the privacy page** are the approved texts. A site begun with their drafts gets
them by itself at the next start, in both languages, if nobody had changed the draft in the panel; the log says so. One whose
team had changed it: copy the text of `site/ro/pagina/` and `site/en/pagina/` into the page in the panel, or delete the page there,
take `"pagina"` out of the workspace's `playhub-site.json` and start again. The last line of the privacy page, who answers for
PlayHub, is a setting (`responsible` in `module.yml`, or the server's `NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE`); left empty, the page does not
say it, and the panel's first page and the log remind of it.

**Scrie-ne** (`/scrie-ne/`) is Nest's contact form, for a visitor, a member, and one kept from writing. What it is about says who
reads it in the panel (`topic_scopes`, `private_topics` in `module.yml`): a game's subject, that game's own team too; *Datele mele*, the
administrators alone. No page shows an address, and none is in this repository: they are in the server's environment
([deploy/DEPLOY.md](deploy/DEPLOY.md)). A member is asked whether to send their name; what they send with it goes with all they wrote.
Messages stay 180 days (`keep_days`).

**A world to come in from** is a line of `vouch_from` in `module.yml`, `on`, and its key in the environment, the same as
the world's own (`NEST_PLAYHUB__VOUCH__KEYS="voievodate-alfa=…"`). The world's end is Nest's `vouch` module: its short
name there is the one here, and it answers to `https://playhub.ro/intra/back`.

**One name for several games:** who comes in with a second game finds *Am deja un nume aici* on the page of the name: they
show the name they have by coming in with the first, and after a question both games open the one account.

**The team** signs in at `/cont/login`, linked from nowhere; accounts are made with `nest auth create-user`. Whoever may
moderate the chat and the forum has "echipă" beside the name. **A game's own team**: a role given in the admin panel for
`game:<slug>` alone (`game:principate`) moderates that game's room and boards, reads its Cancelaria, and nothing more.

**Later:** private messages (a place is kept for them on one's own page); push notifications (the `push` module; the forum takes it as it is).

Running it on the server: [deploy/DEPLOY.md](deploy/DEPLOY.md).
