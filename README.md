# PlayHub — playhub.ro

**Version 0.1.0** (in `module.yml`; raise it there and here together) · port 8540 · built with [Nest](https://nest-framework.org)

The meeting place of those who play Voievodate and wait for Principate and Republici: rooms to talk in, a forum, private messages,
a page for each game, the news. Text only. Nobody registers here: a player comes in with the account they have in
a game's world, which says "one of ours" and nothing else. Romanian first, English beside it.

```
module.yml                 the site: its modules, the rooms (hub:), the worlds one comes in from (vouch_from)
games.yml                  the three games (texts, colours, worlds, portals) and every place where one writes, with who reads it
guide.json                 the guide's pages, for the cards in the rooms (tools/guide.py writes it)
modules/playhub-look/      the look: the frame, the band, the fonts, the pictures, the pages coming in
modules/playhub-site/      who reads each place (levels.py), home, the games' zones, news, one's own page
modules/playhub-issues/     what does not work in a game, told from the game: read from its worlds, shown to its players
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

**The proposals of a game** (`/jocuri/<game>/propuneri/`, Nest's `proposals` module; a line of `proposals: shelves:` in
`module.yml` for each game) are the members' ideas and the team's design documents, each with its steps: proposed, seen, in
discussion, accepted, in work, released, or not now, with a word why. A member supports an idea once; two alike are joined.
Who reads them is the `propuneri` place in `games.yml`; a document may be opened to everyone, its reviews and discussion never.
A document is one HTML file, shown closed off from the site: it cannot ask the network, read a cookie or lead the page away.
Moving a step takes `proposals.manage`, reading a draft `proposals.drafts`, both given for one game (`game:<slug>`) or for all.
A release whose entry in the portal's feed says `proposals: [12, 40]` marks those as released, and the news names who proposed
them. A database that still has the forum boards `<game>-propuneri` loses nothing: at the start the module takes them over, a
topic becomes an idea with its own day, the thanks on its first message its supporters, and its old address leads to the new one.

**The problems of a game** (`/jocuri/<game>/probleme/`) are told in the game, not here. A player writes one there and chooses to
let the others see it, the game's team reads it and shows it, and this site asks each world for those every five minutes
(`issues` in `games.yml`: a world of the game's `accounts`, and where its Nest `issues` module is). The question is signed with
the key the two share for coming in, so no other key is needed; the world names this site in its `feed_to`. Nothing of who wrote
one comes. The last good answer is kept while a world is away. One taken back there is hidden here with what was said under it,
and its words are deleted. Members say that they have it too, follow it, answer; its steps are the game's alone. A moderator
may hide one here. The version that mended it links to its news, and the news to what it mended: what the game itself says was
mended in a version, and what the release names (`issues: [7]` in the portal's feed, the numbers they have here), which counts as
mended while the game still has it open. A report that is an idea goes to the proposals instead, with the team's answers.

After the first start the texts, the news and the boards are the team's, in the admin panel (`/admin`): the files in
`site/` are not read again, but for a page still marked as a draft that nobody has changed. **The house rules and the privacy page are drafts**, and say so at their top, until the
one who answers for PlayHub has read them, added an address to write to, and taken the note away.

**A world to come in from** is a line of `vouch_from` in `module.yml`, `on`, and its key in the environment, the same as
the world's own (`NEST_PLAYHUB__VOUCH__KEYS="voievodate-alfa=…"`). The world's end is Nest's `vouch` module: its short
name there is the one here, and it answers to `https://playhub.ro/intra/back`.

**One name for several games:** who comes in with a second game finds *Am deja un nume aici* on the page of the name: they
show the name they have by coming in with the first, and after a question both games open the one account.

**Two accounts already made** become one from one's own page, *Mai am un cont aici* (`/intra/join`): signed in as the one that stays, one
shows the other by its game, reads what happens and says yes once more. What the other wrote stays, under the name kept; a mute or a
block of either holds; their private conversations with the same member become one; so do two
words of support, two *Pățesc și eu* and two reviews of the same thing (the kept account's review stays); the name left is nobody else's for 180 days. An account of the team, or a suspended one, is not joined there. Every
module with something of a member's answers `account.join` (Nest, *Lookups*); while one does not, the page is not there
(`tests/test_join.py`).

**The team** signs in at `/cont/login`, linked from nowhere; accounts are made with `nest auth create-user`. Whoever may
moderate the chat and the forum has "echipă" beside the name. **A game's own team**: a role given in the admin panel for
`game:<slug>` alone (`game:principate`) moderates that game's room and boards, reads its Cancelaria, and nothing more.

**Everyone's icon** is Nest's `avatars` module: a stitched motif given by itself, never the same for two. It stands beside the
name in the rooms, on the forum, in the menu, in Propuneri and Probleme and at *propusă de* in the news, never beside what came from a game; *Alt semn* on one's own page takes another (three a day; not while kept from
writing). The team gives a member another one in the admin panel, under *Semne*.

**Private messages** (`/mesaje/`, Nest's `messages` with `pairs`): one conversation for each two members, begun from a name in the rooms or
the forum, or by the name from *Mesaje*. They are in no row of `places`: nobody but the two reads them, the team neither, except what one of the two shows it with
a report (*Mesaje* in the admin panel, for PlayHub's own moderators; a game's team does not see it). One chooses who may begin: the players of one's
games (at first), anyone, nobody; a block holds in the rooms too. One kept from writing everywhere begins none. `playhub_site/talks.py`. They are
not encrypted end to end, and the privacy page says so.

**Later:** push notifications (the `push` module; the forum takes it as it is).

Running it on the server: [deploy/DEPLOY.md](deploy/DEPLOY.md).

**Licence:** the program is MIT ([LICENSE](LICENSE)); the names, pictures and texts are not ([LICENSE-CONTENT.md](LICENSE-CONTENT.md)).
