"""News feed: fetch the sources, remember what's new, build the page, send launch alerts.

How to run (from this folder, using the local virtual environment):

    .venv/bin/python build.py daily        Fetch every source and build the page into site/
    .venv/bin/python build.py launches     Fetch only "launch" sources and send Telegram alerts
    .venv/bin/python build.py test-alert   Send one test Telegram message
    .venv/bin/python build.py check        Check config.yaml and sources.yaml for mistakes (no internet needed)

Handy options for trying things out on your own computer:

    --hours 168      Show the last 7 days on the page instead of the last 24 hours
    --out preview    Write the page to a different folder
    --no-save        Don't update data/seen.json (a dry run)

GitHub Actions runs these on a schedule. See README.md.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import alerts
import fetcher
import page
import settings
import store

# If the morning build is skipped for a day or two, the next one reaches back to the
# last morning build so nothing falls through the gap, but never further back than this.
MAX_CATCH_UP_HOURS = 48
# A story that shows up in its feed late can still make the page if it's newer than this.
LATE_ARRIVAL_MAX_AGE_HOURS = 72
# If someone triggers the morning edition again within this many hours (an outside timer,
# or you pressing the button with the box ticked), it does nothing.
SAME_MORNING_HOURS = 3
# GitHub starts scheduled jobs 3 to 6 hours late, so the workflow asks several times from
# 2am Sydney. A run that starts before this hour leaves the page to the next one, and once
# a page has been built after it, the later runs that day do nothing.
MORNING_STARTS_AT_HOUR = 5


def fetch_all(sources: list[dict], state: dict, now: datetime, lookback_days: int) -> list[str]:
    """Fetches each source and stores new stories. Returns the names of sources that failed."""
    failed = []
    for source in sources:
        try:
            stories = fetcher.fetch_source(source, now, lookback_days)
            new_stories = store.add_new_stories(state, stories, now)
        except Exception as error:  # one broken feed must never stop the others
            print(f"  FAILED  {source['name']}: {type(error).__name__}: {error}")
            failed.append(source["name"])
            continue
        print(f"  ok      {source['name']}: {len(stories)} recent, {len(new_stories)} new")
    return failed


def pick_daily_stories(state: dict, now: datetime, window_hours: int, scheduled: bool) -> list[dict]:
    """The stories for today's page.

    The scheduled morning build shows everything since the PREVIOUS morning build. GitHub
    starts scheduled jobs anywhere from on time to 40 minutes late, so "the last 24 hours"
    would repeat or drop the stories published in that wobble. Measuring from the last
    morning build means every story lands on exactly one morning page.

    A build started by hand (the Run workflow button, or on your computer) simply shows
    the last 24 hours and doesn't count as a morning edition.
    """
    last_morning_build = state.get("last_scheduled_build")
    window_start = now - timedelta(hours=window_hours)

    if scheduled and last_morning_build:
        catch_up_limit = now - timedelta(hours=MAX_CATCH_UP_HOURS)
        window_start = max(datetime.fromisoformat(last_morning_build), catch_up_limit)

    window_start_text = window_start.isoformat(timespec="seconds")
    late_cutoff = (now - timedelta(hours=LATE_ARRIVAL_MAX_AGE_HOURS)).isoformat(timespec="seconds")

    picked = []
    for item in state["items"].values():
        posted_in_window = item["published"] >= window_start_text
        # Some feeds list a story hours after its official post time (the third-party
        # Anthropic feed does), and a newly added source arrives with a few days of
        # history. Without this, those stories would never be shown.
        arrived_late = (
            last_morning_build is not None
            and item["first_seen"] > last_morning_build
            and item["published"] >= late_cutoff
        )
        if posted_in_window or arrived_late:
            picked.append(item)
    return picked


def keep_newest_per_source(stories: list[dict], limit: int) -> list[dict]:
    """Trims the page to the newest `limit` stories from each source, so one busy feed
    can't bury the rest. Trimmed stories aren't lost: they still appear in Past days."""
    shown_per_source: dict = {}
    kept = []
    for story in sorted(stories, key=lambda item: item["published"], reverse=True):
        shown_so_far = shown_per_source.get(story["source"], 0)
        if shown_so_far < limit:
            shown_per_source[story["source"]] = shown_so_far + 1
            kept.append(story)
    return kept


def add_builders_week(todays_stories: list[dict], state: dict, now: datetime, days: int, limit: int) -> list[dict]:
    """Writers post once or twice a week, so a 24-hour window often leaves Builders empty.
    Builders instead shows each writer's latest posts from the last `days` days, and marks
    the ones that are new on this page. The other sections stay as they are."""
    new_urls = {story["url"] for story in todays_stories}
    cutoff = (now - timedelta(days=days)).isoformat(timespec="seconds")
    recent_builders = [
        item for item in state["items"].values()
        if item["section"] == "builders" and (item["published"] >= cutoff or item["url"] in new_urls)
    ]
    # Copies, so the "new" flag never ends up saved in seen.json.
    builders = [{**item, "new": item["url"] in new_urls} for item in keep_newest_per_source(recent_builders, limit)]
    return [story for story in todays_stories if story["section"] != "builders"] + builders


def morning_build_already_done(state: dict, now: datetime, within_hours: int) -> bool:
    last_morning_build = state.get("last_scheduled_build")
    if not last_morning_build:
        return False
    return now - datetime.fromisoformat(last_morning_build) < timedelta(hours=within_hours)


def morning_page_is_due(state: dict, now: datetime, timezone_name: str) -> bool:
    """For GitHub's own schedule: is it morning in Sydney, with today's page not built yet?"""
    local_now = now.astimezone(ZoneInfo(timezone_name))
    morning = local_now.replace(hour=MORNING_STARTS_AT_HOUR, minute=0, second=0)
    last_morning_build = state.get("last_scheduled_build")
    already_built = last_morning_build and datetime.fromisoformat(last_morning_build) >= morning
    return local_now >= morning and not already_built


def stay_quiet_after_recovery(state: dict) -> None:
    """After seen.json had to be rebuilt from empty, we can't tell which launches were
    already alerted. Staying quiet for one run is better than sending duplicates."""
    if state.pop("recovered_from_damage", False):
        alerts.mark_all_as_alerted(state)
        print("  Alerts skipped for this run because the seen-stories file was rebuilt.")


def report_rejected_alerts(rejected: int) -> None:
    """Ends with an error so the run shows a red cross and GitHub emails you."""
    if rejected:
        sys.exit(
            f"Telegram rejected {rejected} alert(s). The bot token or chat ID in the repo "
            f"secrets is wrong. Everything else worked, and the alerts will be retried next run."
        )


def run_daily(args, config: dict, now: datetime) -> None:
    sources, skipped_sources = settings.load_sources()
    state = store.load_state()
    if args.fallback and not morning_page_is_due(state, now, config["TIMEZONE"]):
        print("It's before 5am or today's morning page is already built, so this run has nothing to do.")
        return
    if args.scheduled and not args.fallback and morning_build_already_done(state, now, SAME_MORNING_HOURS):
        print("Today's morning page was already built, so this run has nothing to do.")
        return

    print("Fetching all sources")
    failed = fetch_all(sources, state, now, config["LOOKBACK_DAYS"]) + skipped_sources
    stay_quiet_after_recovery(state)

    in_window = pick_daily_stories(state, now, args.hours or config["DAILY_WINDOW_HOURS"], args.scheduled)
    todays_stories = keep_newest_per_source(in_window, config["MAX_STORIES_PER_SOURCE"])
    page_stories = add_builders_week(
        todays_stories, state, now, config["BUILDERS_DAYS"], config["MAX_STORIES_PER_SOURCE"]
    )

    # The page is written before any alert goes out, so if building the page fails
    # nothing has been sent that we'd then forget about.
    output_dir = settings.PROJECT_DIR / args.out
    page.write_site(
        output_dir,
        page.render_daily_page(page_stories, failed, now, config),
        page.render_archive_page(list(state["items"].values()), now, config),
        config,
    )
    page.write_edition(output_dir, page_stories, now, config)
    print(
        f"Page built in {output_dir}: {len(todays_stories)} stories shown, "
        f"{len(in_window) - len(todays_stories)} more in Past days, {len(failed)} failed sources"
    )
    if not config["X_LIST_URL"]:
        print("Reminder: X_LIST_URL in config.yaml is empty, so the X List button just opens x.com")

    # Launches spotted by the daily build get alerted too, in case the hourly check hasn't run yet.
    sent, rejected = alerts.send_launch_alerts(state, now, config["ALERT_MAX_AGE_HOURS"], config["ALERT_KEYWORDS"])
    print(f"{sent} alerts sent")

    if not args.no_save:
        if args.scheduled:
            state["last_scheduled_build"] = now.isoformat(timespec="seconds")
        store.forget_old_stories(state, now, config["ARCHIVE_DAYS"] + config["LOOKBACK_DAYS"])
        store.save_state(state)
    report_rejected_alerts(rejected)


def run_launches(args, config: dict, now: datetime) -> None:
    sources, _ = settings.load_sources()
    state = store.load_state()
    print("Checking launch sources")
    fetch_all([source for source in sources if source["launch"]], state, now, config["LOOKBACK_DAYS"])
    stay_quiet_after_recovery(state)

    sent, rejected = alerts.send_launch_alerts(state, now, config["ALERT_MAX_AGE_HOURS"], config["ALERT_KEYWORDS"])
    print(f"{sent} alerts sent")

    if not args.no_save:
        store.save_state(state)
    report_rejected_alerts(rejected)


def run_test_alert() -> None:
    if not alerts.telegram_is_configured():
        sys.exit("Telegram secrets are not set: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to the repo secrets.")
    if alerts.send_telegram_message("✅ News feed alerts are working.") != alerts.SENT:
        sys.exit("The test message was not delivered.")
    print("Test message sent. Check Telegram.")


def run_check() -> None:
    """Used by GitHub on every pull request, so a typo is caught before it's merged."""
    settings.load_config()
    sources, skipped_sources = settings.load_sources()
    if skipped_sources:
        sys.exit(f"sources.yaml has a mistake in: {', '.join(skipped_sources)}. See the warnings above.")
    launch_count = sum(1 for source in sources if source["launch"])
    print(f"config.yaml and sources.yaml look fine: {len(sources)} sources, {launch_count} of them send alerts.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Personal AI + business news feed")
    parser.add_argument("mode", choices=["daily", "launches", "test-alert", "check"])
    parser.add_argument("--hours", type=int, help="how far back the daily page looks (default: config.yaml)")
    parser.add_argument("--out", default="site", help="folder to write the page into (default: site)")
    parser.add_argument("--no-save", action="store_true", help="don't update data/seen.json")
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="this is the morning edition (the workflow adds this itself, you never need to)",
    )
    parser.add_argument(
        "--fallback",
        action="store_true",
        help="with --scheduled: only build from 5am Sydney, once a day (used by GitHub's own schedule)",
    )
    args = parser.parse_args()

    if args.mode == "check":
        run_check()
        return
    if args.mode == "test-alert":
        run_test_alert()
        return

    config = settings.load_config()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if args.mode == "daily":
        run_daily(args, config, now)
    else:
        run_launches(args, config, now)


if __name__ == "__main__":
    main()
