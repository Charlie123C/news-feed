"""News feed: fetch the sources, remember what's new, build the page, send launch alerts.

How to run (from this folder, using the local virtual environment):

    .venv/bin/python build.py daily        Fetch every source and build the page into site/
    .venv/bin/python build.py launches     Fetch only "launch" sources and send Telegram alerts
    .venv/bin/python build.py test-alert   Send one test Telegram message

Handy options for trying things out on your own computer:

    --hours 168      Show the last 7 days on the page instead of the last 24 hours
    --out preview    Write the page to a different folder
    --no-save        Don't update data/seen.json (a dry run)

GitHub Actions runs the first two commands on a schedule. See README.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

import alerts
import fetcher
import page
import store

PROJECT_DIR = Path(__file__).parent

# If a daily build runs late, the page reaches back to the previous build so nothing
# falls through the gap, but never further back than this.
MAX_CATCH_UP_HOURS = 48
# A story that shows up in its feed late can still make the page if it's newer than this.
LATE_ARRIVAL_MAX_AGE_HOURS = 72


def load_yaml(filename: str) -> dict:
    return yaml.safe_load((PROJECT_DIR / filename).read_text(encoding="utf-8"))


def load_sources() -> list[dict]:
    sources = load_yaml("sources.yaml")["sources"]
    for source in sources:
        missing = {"name", "url", "section"} - source.keys()
        if missing:
            sys.exit(f"sources.yaml: a source is missing {sorted(missing)}: {source}")
        if source["section"] not in page.SECTION_KEYS:
            sys.exit(
                f"sources.yaml: '{source['name']}' has section '{source['section']}'. "
                f"It must be one of: {', '.join(page.SECTION_KEYS)}"
            )
    return sources


def fetch_all(sources: list[dict], state: dict, now: datetime, lookback_days: int) -> list[str]:
    """Fetches each source and stores new stories. Returns the names of sources that failed."""
    failed = []
    for source in sources:
        try:
            stories = fetcher.fetch_source(source, now, lookback_days)
        except Exception as error:  # one broken feed must never stop the others
            print(f"  FAILED  {source['name']}: {type(error).__name__}: {error}")
            failed.append(source["name"])
            continue
        new_stories = store.add_new_stories(state, stories, now)
        print(f"  ok      {source['name']}: {len(stories)} recent, {len(new_stories)} new")
    return failed


def pick_daily_stories(state: dict, now: datetime, window_hours: int) -> list[dict]:
    """The stories for today's page: posted in the window, or only just discovered."""
    window_start = now - timedelta(hours=window_hours)
    last_build = state.get("last_daily_build")
    late_arrivals_from = None

    if last_build:
        last_build_time = datetime.fromisoformat(last_build)
        catch_up_limit = now - timedelta(hours=max(window_hours, MAX_CATCH_UP_HOURS))
        window_start = max(min(window_start, last_build_time), catch_up_limit)
        late_arrivals_from = last_build_time.isoformat(timespec="seconds")

    window_start_text = window_start.isoformat(timespec="seconds")
    late_cutoff = (now - timedelta(hours=LATE_ARRIVAL_MAX_AGE_HOURS)).isoformat(timespec="seconds")

    picked = []
    for item in state["items"].values():
        posted_in_window = item["published"] >= window_start_text
        # Some feeds list a story hours after its official post time (the third-party
        # Anthropic feed does). Without this, those stories would never be shown.
        arrived_late = (
            late_arrivals_from is not None
            and item["first_seen"] > late_arrivals_from
            and item["published"] >= late_cutoff
        )
        if posted_in_window or arrived_late:
            picked.append(item)
    return picked


def run_daily(args, config: dict, now: datetime) -> None:
    state = store.load_state()
    print("Fetching all sources")
    failed = fetch_all(load_sources(), state, now, config["LOOKBACK_DAYS"])

    todays_stories = pick_daily_stories(state, now, args.hours or config["DAILY_WINDOW_HOURS"])
    # Launches spotted by the daily build get alerted too, in case the hourly check hasn't run yet.
    sent = alerts.send_launch_alerts(state, now, config["ALERT_MAX_AGE_HOURS"])

    output_dir = PROJECT_DIR / args.out
    page.write_site(
        output_dir,
        page.render_daily_page(todays_stories, failed, now, config),
        page.render_archive_page(list(state["items"].values()), now, config),
        config,
    )
    print(f"Page built in {output_dir}: {len(todays_stories)} stories, {len(failed)} failed sources, {sent} alerts sent")

    if not config.get("X_LIST_URL"):
        print("Reminder: X_LIST_URL in config.yaml is empty, so the X List button just opens x.com")

    if not args.no_save:
        state["last_daily_build"] = now.isoformat(timespec="seconds")
        store.forget_old_stories(state, now, config["ARCHIVE_DAYS"] + config["LOOKBACK_DAYS"])
        store.save_state(state)


def run_launches(args, config: dict, now: datetime) -> None:
    state = store.load_state()
    launch_sources = [source for source in load_sources() if source.get("launch")]
    print("Checking launch sources")
    fetch_all(launch_sources, state, now, config["LOOKBACK_DAYS"])

    sent = alerts.send_launch_alerts(state, now, config["ALERT_MAX_AGE_HOURS"])
    print(f"{sent} alerts sent")

    if not args.no_save:
        store.save_state(state)


def run_test_alert() -> None:
    if not alerts.telegram_is_configured():
        sys.exit("Telegram secrets are not set: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to the repo secrets.")
    if not alerts.send_telegram_message("✅ News feed alerts are working."):
        sys.exit("The test message was not delivered.")
    print("Test message sent. Check Telegram.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Personal AI + business news feed")
    parser.add_argument("mode", choices=["daily", "launches", "test-alert"])
    parser.add_argument("--hours", type=int, help="how far back the daily page looks (default: config.yaml)")
    parser.add_argument("--out", default="site", help="folder to write the page into (default: site)")
    parser.add_argument("--no-save", action="store_true", help="don't update data/seen.json")
    args = parser.parse_args()

    config = load_yaml("config.yaml")
    now = datetime.now(timezone.utc).replace(microsecond=0)

    if args.mode == "daily":
        run_daily(args, config, now)
    elif args.mode == "launches":
        run_launches(args, config, now)
    else:
        run_test_alert()


if __name__ == "__main__":
    main()
