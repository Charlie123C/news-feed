# News Feed

One calm page of AI and business news, rebuilt every morning, plus a Telegram
message whenever a major AI lab ships something. Costs $0: it runs on GitHub
Actions and GitHub Pages, with no AI and no paid services.

## How it works

- **`sources.yaml`** lists the feeds. **`config.yaml`** holds the settings (including `X_LIST_URL`).
- **Daily build** (`.github/workflows/daily-build.yml`) fetches every feed, builds
  the page and publishes it. It is started at **6am Sydney time, all year**, by an
  outside timer (see "The outside timer" below), because GitHub's own scheduler
  never fired on this repo. GitHub's schedule is kept as a fallback two hours
  later (8am in summer, 7am in winter) and does nothing if the page was already built.
- **Hourly launch check** (`.github/workflows/launch-check.yml`) looks only at the
  sources marked `launch: true` and sends a Telegram alert for a new story when its
  title sounds like a launch (see "Change which launches ping you" below).
- **Check settings** (`.github/workflows/check-settings.yml`) runs on every pull
  request and looks for typos in `sources.yaml` and `config.yaml` before you merge.
- **`edition.json`** is published next to the page: the same stories as the morning page,
  as data. HQ's News tab reads it. `page.write_edition` writes it, so the two always match.
- **`data/seen.json`** is the memory: every story already seen, and whether it has
  been alerted. Both workflows update it. Don't edit it by hand.

**What the morning page shows:** everything new since the previous morning's page.
That is about 24 hours, but measured from build to build, so a story never appears
on two mornings and never falls between them, even when GitHub starts late. If you
press **Run workflow** yourself during the day, that page shows the last 24 hours
and doesn't count as a morning edition. "Past days" keeps the last 30 days.

**Builders shows the whole week:** the writers post once or twice a week, so the
Builders section shows each writer's posts from the last 7 days instead of 24 hours.
Posts that are new since the last page have a **New** tag. Change the number of days
with `BUILDERS_DAYS` in `config.yaml`. Any story that links to GitHub (Emil's skills
repo, Claude Code releases) has a **code** tag, because it opens code rather than an article.

**Order of the page:** the individual writers' newsletters come first (Builders),
then BBC and ABC (Business), then the AI labs (Launches). Change it by moving
the lines under `SECTION_ORDER` in `config.yaml`.

**At most 4 stories per source:** the daily page shows the newest 4 from each
source, so a busy feed can't bury the rest. Anything over that is still in "Past
days". Change the number with `MAX_STORIES_PER_SOURCE` in `config.yaml`.

## Add or remove a source

Open `sources.yaml`. Each source is one line:

```yaml
- {name: "Site Name", url: "https://example.com/feed.xml", section: builders, launch: false}
```

- **Add**: copy a line and change the four values. `section` must be `launches`,
  `builders` or `business`. Set `launch: true` only if you want Telegram alerts for it.
- **Remove**: delete the line, or put `#` at the start of it.

The easiest way to make the edit is on github.com, with no terminal:

1. Open the repo, click `sources.yaml`, then the pencil icon (top right of the file).
2. Make the change and click **Commit changes**.
3. Choose **Create a new branch for this commit and start a pull request**, click
   **Propose changes**, then **Create pull request**.
4. Wait about 30 seconds for the **Check settings** result on the pull request page.
   A green tick means the file is fine: click **Merge pull request**. A red cross
   means there's a typo: click **Details** to see which line.

The change takes effect on the next run. A new source shows up to 3 days of its
recent stories on its first morning. `config.yaml` (for example `X_LIST_URL`) is
edited the same way.

If you edit on your computer instead, run `git pull` first. The workflows commit to
`data/seen.json` on GitHub every day, so your local copy is always behind.

## The outside timer

GitHub is supposed to start the workflows on a schedule, but on this repo it never
did. So a free service, [cron-job.org](https://cron-job.org), presses the **Run
workflow** button instead, using two jobs in your cron-job.org account:

| Job | When (Sydney time) | What it starts |
|---|---|---|
| News feed: morning page | Every day at 6:00am | Daily build, with the "morning page" box ticked |
| News feed: launch check | Every hour at quarter past | Hourly launch check |

It is allowed to do that by a GitHub access token called `news-feed-timer`, which
can only start workflows on this one repo. It cannot read or change anything else.

**The token expires.** GitHub emails you about a week before. When it does:

1. On GitHub: profile picture, **Settings**, **Developer settings**, **Personal
   access tokens**, **Fine-grained tokens**, click `news-feed-timer`, **Regenerate
   token**, and copy the new one.
2. On cron-job.org: open each of the two jobs, go to the **Advanced** tab, and
   replace the part after `Bearer ` in the `Authorization` header. Save.

**If the page stops updating,** look at cron-job.org first. Each job shows its
last runs. `204` means GitHub accepted it. `401` means the token has expired or
was pasted wrongly. `404` means the token can't see this repo.

## Change which launches ping you

The launch sources publish about 4 things a day, and most are customer stories,
research posts or small version bumps. So Telegram only pings when the story's
**title** contains one of the words in `ALERT_KEYWORDS` in `config.yaml`
("introducing", "now available", "launch" and so on). On real data that is about
4 pings a week. Every story still shows on the page either way.

- **More alerts:** add a word or phrase on its own line, e.g. `  - gpt-`.
- **Fewer alerts:** delete a line.
- **Alert on everything:** replace the whole list with `ALERT_KEYWORDS: []`.

The trade-off: a launch whose title has none of the words will not ping you. It
will still be on the next morning's page. The hourly run's log lists every story
it stayed quiet about, so you can see what the filter is doing.

## Check if something broke

1. **Look at the bottom of the page.** If a feed couldn't be read, it says
   "1 source failed today" with the name. One bad day is usually the site's
   problem. Several days in a row means the feed address has changed or died:
   find the new address and update `sources.yaml`. If the name is followed by
   "(mistake in sources.yaml)", that line has a typo and is being skipped.
2. **Page looks stale (yesterday's date)?** On GitHub open the repo, click the
   **Actions** tab. A red ✗ next to a run means it failed. Click it, click the
   red step, and read the last few lines. GitHub also emails you when a run fails.
3. **Run it right now:** Actions tab, click **Daily build** on the left, then
   **Run workflow**. Takes about a minute. If you're doing this because the
   automatic morning run didn't happen, tick **This is today's morning page**
   first, so the next morning carries on from where this one stopped.
4. **No Telegram alerts?** Send a test: Actions tab, **Hourly launch check**,
   **Run workflow**, tick **Send a test Telegram message**, **Run workflow**.
   If no message arrives, open that run. It says either "Telegram secrets are
   not set" or "Telegram refused the message", which means the token or chat ID
   in the repo secrets is wrong. Once the secrets are set, a wrong token or chat
   ID also turns the hourly run red, so GitHub emails you instead of alerts
   failing silently.
5. **Workflows stopped altogether?** GitHub pauses scheduled workflows on repos
   with no activity for 60 days. The daily commit normally prevents this. If it
   happens, the Actions tab shows a banner with an **Enable** button.

Things that fix themselves, so you don't need to do anything:

- One feed being down. The others still load and the page still builds.
- A missed morning run. GitHub's fallback, or the next morning, catches up (up to 2 days).
- A damaged `data/seen.json`. The build starts a fresh one and stays quiet on
  alerts for that run rather than risk sending duplicates.
- A setting deleted from `config.yaml`. The default is used.

The Anthropic feed is third-party (see the note in `sources.yaml`), so it is the
most likely one to break.

## Run it on your own computer

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python build.py daily --no-save --out preview
open preview/index.html
```

`--no-save` leaves `data/seen.json` alone, so a test run can't confuse the real one.
Add `--hours 168` to see a week of stories. `.venv/bin/python build.py check` checks
the two settings files for typos without fetching anything.
