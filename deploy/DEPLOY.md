# Running playhub.ro

| | |
|---|---|
| tool | Nest's `nest-site` and `nest-site@.service` (`nest/deploy/site/`), as for any site |
| image | `<repository>:playhub-latest`, from `nest-images` |
| settings | `/etc/nest/playhub.conf`, and its secrets in `/etc/nest/playhub.env` |
| data | `/srv/nest/playhub`: pictures, backups, and at first the accounts, talk and forum (one SQLite file); then these in PostgreSQL (section 7) |
| port | `127.0.0.1:8840` |
| domain | `playhub.ro` |

## 1. The image (on the development machine)

```sh
../nest/deploy/site/nest-images build playhub
../nest/deploy/site/nest-images push playhub
```

## 2. The site (on the server)

```sh
sudo nest-site create playhub --image <repository> --tag playhub-latest --port 8840 --memory 1g --start
sudo systemctl enable nest-site@playhub
sudo systemctl enable --now nest-site-backup@playhub.timer      # a backup every night, 14 kept
curl -s 127.0.0.1:8840/healthz
```

**One worker**, as it is unless told otherwise (`NEST_WORKERS`): the rooms are live within a process. For more of them bind
`nest.pubsub` to a redis first (nest's docs, hub).

The server must reach the games' portals (`releases` in `module.yml`): their releases and pictures are read from there every few
minutes and kept in the data folder. The admin panel says when each was last read well, and has *Read now*. A portal that
does not have `/releases.json` yet only shows there as not read.

## 3. Its secrets

In `/etc/nest/playhub.env`, never in the repository. **No quotation marks there**: docker takes each line as it is, and they
would be part of the value. After a change: `sudo nest-site restart playhub`.

One key for each world (32 characters at least; `openssl rand -hex 32`). The world has the same key, and one secret more (its
README): there `VOUCH_TO` names `https://playhub.ro/intra/back`. Until both ends have it, "Voievodate" on the sign-in page is
not open; the rest of the site works.

```
NEST_PLAYHUB__VOUCH__KEYS=voievodate-alfa=<the key>
```

**The number of answers, in the game.** `waits_to` in `module.yml` names the worlds that may be told how many answers wait for a member here:
the number alone, only for who said yes. The world asks for it (its `waits_from`, off until set); from then on PlayHub asks each member once,
after the first answer they get, and the switch stays on their own page.

The page *Confidențialitate* already says, in both languages, that of a game's team PlayHub also learns the role, for as long as they have it.

The world also says who is of its own team, once its environment has `ROLES_TO` (its README, "PlayHub"): they look after its part of PlayHub, for as
long as they do it there. PlayHub's server asks it for that, at the world's address (`/playhub/role`), so it must reach it. Without that line the
game has no team here, and only the owner and PlayHub's keepers look after its part.

Where the messages of *Scrie-ne* go, and the account that sends them. The general address gets every subject that has none of its
own (the keys are in `module.yml`, `contact`, `topics`):

```sh
sudo nest-site mail playhub NEST_SMTP_URL='smtp://<user>:<password>@<server>:587' NEST_MAIL_FROM='PlayHub <<the sender>>'
```

The addresses are set in the panel: *Settings*, *Contact*, "Mail new messages to" and "Mail by subject". They may be said in the
server's file instead, and then the panel shows them but cannot change them:

```
NEST_PLAYHUB__CONTACT__TOPIC_ADDRESSES=voievodate = <address>; principate = <address>
```

Until they are there the messages are only in the panel, whose first page says so. So are those over the day's limit
(`mail_most_a_day`) and those under *De verificat*. A copy that was mailed is not deleted with the
message after 180 days: the mailbox's own rule is to do it. `NEST_PLAYHUB__PLAYHUB_SITE__RESPONSIBLE=<name>` puts another
name at the end of the privacy page.

## 4. The address

The proxy or tunnel sends `playhub.ro` to `http://127.0.0.1:8840`. Three things for a proxy of one's own (nginx):

- `/_nest/events` is a long answer: `proxy_buffering off; proxy_read_timeout 1h;`
- `X-Forwarded-For`: the limits by address (sign-ins, new accounts) count the last one in it that is not of this machine or
  network (`NEST_TRUSTED_PROXIES`, written by `nest-site create`; never `*`, which believes whatever a visitor writes there). A tunnel's is right
  as it comes. With nginx behind Cloudflare's proxy, set the visitor's address first (`set_real_ip_from`, `real_ip_header
  CF-Connecting-IP`), or all visitors share Cloudflare's;
- the address of `/intra/back` carries the note that signs a player in, good once and for a minute: keep what
  follows the `?` out of its access log (`log_format` with `$uri` in place of `$request`). Nest's own log leaves it out.

## 5. The team

```sh
sudo nest-site account playhub <email>        # says its password once
```

Sign in at https://playhub.ro/cont/login. The panel's first page says what is still to be set. This is the owner's account, and the
only one made here: the others come in with their game's account. Who looks after a game there does it here too, by itself; PlayHub's keepers are called from the
panel (*Echipa*).

The panel asks for a step of its own on each device, a passkey or a password. A passkey belongs to the
site's address and needs `https`: moved to another domain, each is set again. An owner who can no longer sign in sets a new password with
`sudo nest-site nest playhub auth set-password /src/app <email>`.

## 6. The keeper's window (optional)

```sh
sudo nest-site nest playhub agent token /src/app --control
```

It prints a token (`na_…`), for the keeper's *Watch a site* (the address `https://playhub.ro`), and a line with only its
SHA-256, for `/etc/nest/playhub.env`; then `sudo nest-site restart playhub`.

## 7. Onto PostgreSQL

SQLite lets one write at a time, which is enough to begin with. With many people writing at once the accounts, the talk and the
forum belong in PostgreSQL: a container of its own on the same server (`nest-postgres`, reached only from that machine), as the
games have theirs. The image is the same one; only two lines of the site's `.env` change. Nest's script does the move:

```sh
sudo nest-to-postgres playhub --check     # what it would do; nothing is changed
sudo nest-to-postgres playhub             # PlayHub is closed for a minute or so
```

It makes the server the first time, stops PlayHub, takes a backup, copies every row and counts them against the file, and starts
PlayHub again. If a step fails, PlayHub is put back on its file by itself. The old file stays beside it
(`/srv/nest/playhub/data/app.db.copied-to-postgres`): delete it once a few nights' backups are there. Backups, upgrades and
restores go on as before, from the keeper too; a backup then carries the PostgreSQL database.

To go back by hand: `sudo nest-site restore playhub <the backup taken by the move>` after taking the lines `NEST_BIND__NEST_DB` and
`NEST_PLAYHUB__DB_POSTGRES__URL` out of `/etc/nest/playhub.env`. What was written since the move is then lost.

## Updating

Build and push a new image, then `sudo nest-site upgrade playhub`: backed up first, its migrations run, and back to the image and the
data before if it is not healthy.
