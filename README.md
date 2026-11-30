# News Feed

One calm page of AI and business news, rebuilt every morning, plus a Telegram
message whenever a major AI lab ships something. Costs $0: it runs on GitHub
Actions and GitHub Pages, with no AI and no paid services.

## How it works

- **`sources.yaml`** lists the feeds. **`config.yaml`** holds the settings (including `X_LIST_URL`).
- **Daily build** (`.github/workflows/daily-build.yml`) runs at 19:00 UTC. That is
  **6am Sydney during daylight saving and 5am in winter**, because GitHub's clock
  ignores daylight saving. It fetches every feed, builds the page and publishes it.
- **Hourly launch check** (`.github/workflows/launch-check.yml`) looks only at the
  sources marked `launch: true` and sends a Telegram alert for anything new.
- **`data/seen.json`** is the memory: every story already seen, and whether it has
  been alerted. Both workflows update it. Don't edit it by hand.

The page shows the last 24 hours. "Past days" keeps the last 30 days.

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
   **Propose changes**, then **Create pull request**, then **Merge pull request**.

The change takes effect on the next run. A new source shows up to 3 days of its
recent stories on its first morning. `config.yaml` (for example `X_LIST_URL`) is
edited the same way.

If you edit on your computer instead, run `git pull` first. The workflows commit to
`data/seen.json` on GitHub every day, so your local copy is always behind.

## Check if something broke

1. **Look at the bottom of the page.** If a feed couldn't be read, it says
   "1 source failed today" with the name. One bad day is usually the site's
   problem. Several days in a row means the feed address has changed or died:
   find the new address and update `sources.yaml`.
2. **Page looks stale (yesterday's date)?** On GitHub open the repo, click the
   **Actions** tab. A red ✗ next to a run means it failed. Click it, click the
   red step, and read the last few lines. GitHub also emails you when a run fails.
3. **Run it right now:** Actions tab, click **Daily build** on the left, then
   **Run workflow**. Takes about a minute.
4. **No Telegram alerts?** Send a test: Actions tab, **Hourly launch check**,
   **Run workflow**, tick **Send a test Telegram message**, **Run workflow**.
   If no message arrives, open that run. It says either "Telegram secrets are
   not set" or "Telegram refused the message", which means the token or chat ID
   in the repo secrets is wrong.
5. **Workflows stopped altogether?** GitHub pauses scheduled workflows on repos
   with no activity for 60 days. The daily commit normally prevents this. If it
   happens, the Actions tab shows a banner with an **Enable** button.

The Anthropic feed is third-party (see the note in `sources.yaml`), so it is the
most likely one to break.

## Run it on your own computer

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python build.py daily --no-save --out preview
open preview/index.html
```

`--no-save` leaves `data/seen.json` alone, so a test run can't confuse the real one.
Add `--hours 168` to see a week of stories.
