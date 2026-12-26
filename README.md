# PlayHub — playhub.ro

**Version 0.1.0** (in `module.yml`; raise it there and here together) · port 8540 · built with [Nest](https://nest-framework.org)

The meeting place of those who play Voievodate and wait for Principate and Republici: rooms to talk in, a forum,
a page for each game, the news. Text only. Nobody registers here: a player comes in with the account they have in
a game's world, which says "one of ours" and nothing else. Romanian first, English beside it.

```
module.yml                 the site: its modules, the rooms (hub:), the worlds one comes in from (vouch_from)
games.yml                  the three games (texts, colours, their worlds) and the forum's first boards
guide.json                 the guide's pages, for the cards in the rooms (tools/guide.py writes it)
modules/playhub-look/      the look: the frame, the band, the fonts, the pictures, the pages coming in
modules/playhub-site/      the site's own pages: home, games, news, one's own page and its two deletions
static/site.css            the rooms, the forum and the news in the site's look
site/ro, site/en           the first texts (pages, news), put in place once, at the first start
```

```sh
uv sync
./run-local.sh                                      # http://localhost:8540, its data in ../.work/playhub-ws
uv run pytest                                       # the site
uv run --with playwright pytest tests/test_widths.py  # every page on every width (needs a Chromium)
```

After the first start the texts, the news and the boards are the team's, in the admin panel (`/admin`): the files in
`site/` are not read again. **The house rules and the privacy page are drafts**, and say so at their top, until the
one who answers for PlayHub has read them, added an address to write to, and taken the note away.

**A world to come in from** is a line of `vouch_from` in `module.yml`, `on`, and its key in the environment, the same as
the world's own (`NEST_PLAYHUB__VOUCH__KEYS="voievodate-alfa=…"`). The world's end is Nest's `vouch` module: its short
name there is the one here, and it answers to `https://playhub.ro/intra/back`.

**One name for several games:** who comes in with a second game finds *Am deja un nume aici* on the page of the name: they
show the name they have by coming in with the first, and after a question both games open the one account.

**The team** signs in at `/cont/login`, linked from nowhere; accounts are made with `nest auth create-user`. Whoever may
moderate the chat and the forum has "echipa" beside the name.

**Later:** push notifications (the `push` module; the forum takes it as it is).

Running it on the server: [deploy/DEPLOY.md](deploy/DEPLOY.md).
