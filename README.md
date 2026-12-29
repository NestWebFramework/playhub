# PlayHub — playhub.ro

**Version 0.2.4** (in `module.yml`; raise it there and here together) · port 8540 · built with [Nest](https://nest-framework.org)

The meeting place of those who play Voievodate and wait for Principate and Republici: rooms to talk in, a forum, private messages,
a page for each game, the news. Text only. Nobody registers here: a player comes in with the account they have in
a game's world, which says "one of ours", and of its own team which role they have there, nothing else. Romanian first, English beside it.

```
module.yml                 the site: its modules, the rooms (hub:), the worlds one comes in from (vouch_from)
games.yml                  the three games (texts, colours, worlds, portals) and every place where one writes, with who reads it
guide.json                 the guide's pages, for the cards in the rooms (tools/guide.py writes it)
modules/playhub-look/      the look: the frame, the band, the fonts, the pictures, the pages coming in
modules/playhub-site/      who reads each place (levels.py), home, the games' zones, news, one's own page
modules/playhub-issues/     what does not work in a game, told from the game: read from its worlds, shown to its players
modules/playhub-team/      the team: the roles, calling somebody, the reports, people stopped, news, the rooms, the history (its pages in the panel)
static/site.css            the rooms, the forum and the news in the site's look
static/said.css            how what people say looks: a message, the row, the menu, the box; the list of rooms; a talk of two; the posts and the first page of the forum
templates/meetings/        the meetings' pages as this site shows them (before the module's own)
site/ro, site/en           the first texts (pages, news), put in place once, at the first start
```

```sh
uv sync
./run-local.sh                                      # http://localhost:8540, its data in ../.work/playhub-ws
uv run pytest                                       # the site
uv run --with playwright pytest tests/test_widths.py  # every page on every width (needs a Chromium)
```

**A game's zone.** Each game has its pages in its own colour, under its own menu: its page, its news, its rooms (one word, *Discuții*), its boards.
A page is in a zone by what it shows, whatever its address. What belongs to all the games is under PlayHub.

**Who reads what** is one table, `places` in `games.yml`, asked by every road to a place (`levels.py`): everyone, members, a
game's players, a game's team, PlayHub's team. A place not written there is the team's alone. What one may not read is not
found, as if it were not there. A level made stricter holds at once; one made looser waits while there is anything written
under the old one (the log says so; the levels in force are in the workspace's `playhub-levels.json`).

**The forum.** Each game has its own (`/jocuri/<game>/forum/`), with the same five sections in the same order in every game: questions,
guides and stories, proposals, problems, players sought; of a game not open yet, those that wait for it are shown pale. What belongs to
no game is the common one, *Comunitate* (`/forum/`), which leads to the games' and shows nothing of theirs. In the panel, *Forum*, the owner
(`forum.boards`) changes a section's words, who sees it and who begins topics in it, and makes others, which stand after a game's five. The five are
neither moved nor deleted. A section is made narrower at any time, and wider only while nothing is written in it, or back to what it was while nobody has
written since: who wrote knew who reads. These choices stand over `places` and are in the workspace's `playhub-sections.json`.

**Bold, slanted, struck.** `*words*`, `_words_`, `~words~`, with their buttons under every box; what is kept is the text as typed (Nest's `marks`).

**The rooms.** Those the site begins with stand in `module.yml` (`hub: spaces`, each space with its game's slug as `key`), and who reads
them in `places`. The others are made in the panel, *Camere*, where PlayHub's keeper and the owner look after all, and a game's keeper after that
game's (`team.rooms`): a name, a few words, the same in English if one wants, and who reads it, chosen once: the members (in a game's zone its
players, by the same rule and the same function as every place) or the team. There they are renamed, moved up and down and closed. A closed room
stays in the list for 90 days, for those who read it before, and can be opened again in that time (each message is deleted 90 days after it was
written, as in any room); then it is gone, and its address, which begins with its zone's (`voievodate-...`), is nobody else's. Never closed: *Anunțuri*, the team's rooms, and the last room in which a zone's members write. What was changed in the panel
wins over `module.yml` from then on.

**The bell** (`/clopotel/`) is one page for what every module has to tell a member: an answer, one's name, a topic followed, a meeting
that begins, and quietly the reactions. Each module answers `bell.rows`, `bell.count` and `bell.seen` (Nest's `meetings` README has their
shapes) with what this member may read at that moment; the page only puts them in order and keeps nothing. The open pages ask
`/mesaje/unread` once a minute, for the private messages and the bell in one question.

**The meetings** (`/intalniri/`, Nest's `meetings`) are made for all the members or for the players of one game, by whoever holds
`meetings.manage` there: the owner, PlayHub's keeper, a game's keeper. The panel lists them (*Întâlniri*); the next one stands on the home page.

**A game that opens:** `playable: true` in `games.yml`, its world `on` in `vouch_from`. Its missing boards are made at the next
start, and its players' places become theirs alone. A new game also needs its space, with its `key`, and its two rooms (`hub:`), its boards'
group (`forum:`) and its portal (`releases`) in `module.yml`; a test says what is missing.

**The games' releases come by themselves** from their portals (`https://<portal>/releases.json`, Nest's `releases` module), with
their pictures, kept here: a portal that is down takes nothing away. The team's own news stand in the same list by date.

**The proposals of a game**, and of PlayHub itself (`/jocuri/<game>/propuneri/`, `/jocuri/playhub/propuneri/`; Nest's `proposals`
module, a line of `proposals: shelves:` in `module.yml` for each) are the members' ideas and the team's design documents, each with its steps: proposed, seen, in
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
`site/` are not read again. **The house rules and the privacy page** are the approved texts. A site begun with their drafts gets
them by itself at the next start, in both languages, if nobody had changed the draft in the panel; the log says so. One whose
team had changed it: copy the text of `site/ro/pagina/` and `site/en/pagina/` into the page in the panel, or delete the page there,
take `"pagina"` out of the workspace's `playhub-site.json` and start again. The last line of the privacy page, who answers for
PlayHub, is a setting (`responsible` in `module.yml`, or the server's `NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE`); left empty, the page does not
say it, and the panel's first page and the log remind of it.

**Scrie-ne** (`/scrie-ne/`) is Nest's contact form, for a visitor, a member, and one kept from writing. What it is about says
who reads it in the panel (`topic_scopes`, `private_topics` in `module.yml`): a game's subject, that game's keeper; that and *PlayHub*,
PlayHub's keeper; *Datele mele* and *Vreau să ajut*, the owner alone; no moderator and no editor any (`contact.manage`). No page shows an
address, and none is in this repository: they are in the server's environment ([deploy/DEPLOY.md](deploy/DEPLOY.md)). A member
is asked whether to send their name; what they send with it goes with all they wrote. Messages stay 180 days (`keep_days`).

Against letters sent by programs (`check`), with nothing from another site: the visitor's browser does a second or so of work by
itself; without scripts, one of a few easy questions about history is asked (`check_questions`; their English is in
`locales/en.json`, and the answers in both languages stand together). A letter with something unusual about it waits in the panel
under *De verificat*, not mailed, with why; *E în regulă* makes it a new one. At most 20 are mailed in 24 hours
(`mail_most_a_day`): the panel says how many were not.

**A world to come in from** is a line of `vouch_from` in `module.yml`, `on`, and its key in the environment, the same as
the world's own (`NEST_PLAYHUB__VOUCH__KEYS="voievodate-alfa=…"`). The world's end is Nest's `vouch` module: its short
name there is the one here, and it answers to `https://playhub.ro/intra/back`.

**One name for several games:** who comes in with a second game finds *Am deja un nume aici* on the page of the name: they
show the name they have by coming in with the first, and after a question both games open the one account.

**Two accounts already made** become one from one's own page, *Mai am un cont aici* (`/intra/join`): signed in as the one that stays, one
shows the other by its game, reads what happens and says yes once more. What the other wrote stays, under the name kept; a mute or a
block of either holds; their private conversations with the same member become one; so do two
words of support, two *Pățesc și eu* and two reviews of the same thing (the kept account's review stays); the name left is nobody else's for 180 days. PlayHub's keeper, the owner, or a suspended account is not joined there; a role from a game goes as the two are
made one, and is told again when they next come in from that game; whoever has one joins only with the panel open here, and by a note that tells the role. An invitation into the team and the letters signed go on with the account that stays. Every
module with something of a member's answers `account.join` (Nest, *Lookups*); while one does not, the page is not there
(`tests/test_join.py`).

**The team.** One account for each, the one they play with. The owner (Nest's administrator) gives one role here, *Îngrijitor PlayHub*, held
everywhere. The other three are the games': whoever is that game's administrator, moderator or editor in its own panel is here *Îngrijitor de
joc*, *Moderator* or *Redactor* in the game's zone (`game:<slug>`), for as long as they are it there. The common zone (`zone:common`) is looked
after by PlayHub's keepers and the owner. What each may do is written once, in the `auth` lines of `module.yml`; the panel's *Ce poate fiecare* reads it from there, and `tests/test_team.py` keeps
it as it was approved. `tests/test_access.py` asks for every address of the site as each role in each zone: one that is not in its table fails.
A moderator stops somebody for a week at most, on every road and by repeating it too; nobody hides or stops one of a
higher role, nor sees a report about themselves; no role but the owner's gives roles, closes accounts or changes settings; none reads
private messages.

- **The roles from the games** are given and taken away only in the game's panel. The game says the word as they come in from it (a line of
  `vouch`'s `roles_from` here, `roles_to` there), and PlayHub's server asks it again as the panel is opened, every five minutes while it is, every half hour otherwise: taken away
  there, it is gone here and the open panel shuts. When the game does not answer, the role holds an hour, then rests until it does; *Echipa* says so.
  (A game closed for longer than that, for an upgrade, leaves its helpers resting: the common zone's reports and its own wait for PlayHub's keepers.)
  One already signed in here when the game gives them a role comes in from it once more: the game's own link leads them so, and `/intra/linked` offers it.
  One who has another role here takes a game's first word only with the panel open on that device.
  *Echipa* shows them, *din Voievodate* beside, and changes nothing. They end with the link to the game and with the account. An account's page gives
  the administrator's role alone (`roles_by_hand`). Every other role given by hand before (in a part of the site, or a moderator or an editor everywhere)
  is taken away at the start for good, and the history says so.
- **Calling PlayHub's keeper:** *Echipa → Numește un om*, by the exact name of a member who already came in with their game. The invitation waits on
  their own page and in their notices, seven days (`invite_days`), and is used once. The owner takes the role away at once in the same place;
  they can lay it down from their own page.
- **The panel opens apart.** Being signed in with a game's account gives no right of the team, on any road: rooms, forum, the panel, the live
  pages. Each device takes a step of its own: a passkey (fingerprint, face, PIN: Nest's `keys` module, `panel_only`), or, where it has none,
  a password kept for the panel alone, which signs nobody in. It holds twelve hours (`panel_hours`). Somebody who lost the device is let
  to set it anew by the owner, on their page in *Echipa*: that signs them out everywhere first. One of a game's team then sets it as they come in from the game,
  in a day (`role_enrol_hours`). (Whoever holds the lost device and the game's
  account on it may come in again: such a one is taken out of the team, in the game too, until they have their game account back.)
- **The owner** signs in at `/cont/login`, linked from nowhere, with an account made by `nest auth create-user`: its password is the step
  itself. After twelve hours the panel asks for it again, or for a passkey, which can be added at `/cont/panel`. Signed in so, they link their
  account of a game (`/intra/linked`), and it is one account from then on: come in from the game they are a member like any, and the panel opens
  with that password or passkey.
- **"echipă"** stands beside the name where the writer is of the team for that place: a game's moderator, in that game. For a role from a game
  only after they opened the panel once (`/eu` tells them before), and not while it rests.
- **What the team did** is in Nest's audit log, which nothing deletes from; *Istoric* shows each as much of it as they may read.

**Everyone's icon** is Nest's `avatars` module: a stitched motif given by itself, never the same for two. It stands beside the
name in the rooms, on the forum, in the menu, in Propuneri and Probleme and at *propusă de* in the news, never beside what came from a game; *Alt semn* on one's own page takes another (three a day; not while kept from
writing). The team gives a member another one in the admin panel, under *Semne*.

**Private messages** (`/mesaje/`, Nest's `messages` with `pairs`): one conversation for each two members, begun from a name in the rooms or
the forum, or by the name from *Mesaje*. They are in no row of `places`: nobody but the two reads them, the team neither, except what one of the two shows it with
a report (*Mesaje private* beside *Raportări* in the panel, for PlayHub's keeper and the owner; no moderator and no game's team sees it). One chooses who may begin: the players of one's
games (at first), anyone, nobody; a block holds in the rooms too. One kept from writing everywhere begins none. `playhub_site/talks.py`. They are
not encrypted end to end, and the privacy page says so.

**Deleting, and a copy.** *Șterge tot ce am scris* and *Șterge-mi contul de aici* (`/eu`) take with them the votes, the support, what was followed
and the reports sent; a report not judged yet stays, without its writer. `tests/test_gone.py` has a line for every column of the database that
holds an account's number, and fails for a new one without. Somebody who asks for a copy of their data gets it from the owner: in the
panel, the account's page, *O copie a datelor* makes the file (the audit log keeps that it was made).

**Later:** push notifications (the `push` module; the forum takes it as it is).

Running it on the server: [deploy/DEPLOY.md](deploy/DEPLOY.md).

**Licence:** the program is MIT ([LICENSE](LICENSE)); the names, pictures and texts are not ([LICENSE-CONTENT.md](LICENSE-CONTENT.md)).
