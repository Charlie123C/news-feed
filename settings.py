"""Reads config.yaml and sources.yaml, and copes with mistakes in them.

Both files are edited by hand, so this is where typos get caught:
  - a mistake in ONE source skips just that source (it shows in the "sources failed" note)
  - a missing or wrong setting falls back to its default
  - a file that can't be read at all stops the build with a plain-English message

Used by build.py. Not meant to be run on its own.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

import page

PROJECT_DIR = Path(__file__).parent

# What each setting falls back to if it's missing from config.yaml or has a wrong value.
DEFAULT_CONFIG = {
    "X_LIST_URL": "",
    "SITE_TITLE": "News Feed",
    "HOME_SCREEN_NAME": "Feed",
    "TIMEZONE": "Australia/Sydney",
    "DAILY_WINDOW_HOURS": 24,
    "LOOKBACK_DAYS": 7,
    "ARCHIVE_DAYS": 30,
    "MAX_STORIES_PER_SOURCE": 4,
    "BUILDERS_DAYS": 7,
    "SECTION_ORDER": ["builders", "business", "launches"],
    "ALERT_MAX_AGE_HOURS": 48,
    "ALERT_KEYWORDS": [
        "introducing", "introduce", "announcing", "announce", "launch", "release",
        "now available", "generally available", "rolling out", "rolls out", "new model", "unveil",
    ],
}


def warn(message: str) -> None:
    print(f"WARNING: {message}")
    if os.environ.get("GITHUB_ACTIONS"):
        # This makes the warning show up as a yellow note on the run's summary page.
        print(f"::warning::{message}")


def read_yaml_file(filename: str):
    path = PROJECT_DIR / filename
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        sys.exit(f"{filename} is missing or can't be opened. It should sit next to build.py.")
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "context_mark", None) or getattr(error, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        sys.exit(
            f"{filename} has a formatting mistake{where}. Look for a missing quote, comma or "
            f"curly bracket on that line. Nothing was built."
        )


def tidy_x_list_url(value: str) -> str:
    url = value.strip()
    if not url or url.startswith(("https://", "http://")):
        return url
    if re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.IGNORECASE):
        return "https://" + url  # pasted without the https:// part
    warn(f"X_LIST_URL in config.yaml doesn't look like a web address ({url[:40]!r}). Using x.com instead.")
    return ""


def load_config() -> dict:
    loaded = read_yaml_file("config.yaml")
    if not isinstance(loaded, dict):
        warn("config.yaml has no settings in it. Using the defaults for everything.")
        loaded = {}

    config = dict(DEFAULT_CONFIG)
    for key, default in DEFAULT_CONFIG.items():
        value = loaded.get(key)
        if value is None:
            if key not in loaded:
                warn(f"config.yaml is missing {key}. Using the default: {default!r}")
            continue
        if isinstance(default, list):
            valid = isinstance(value, list) and all(isinstance(word, str) for word in value)
        elif isinstance(default, int):
            valid = isinstance(value, int) and not isinstance(value, bool) and value > 0
        else:
            valid = isinstance(value, str)
        if not valid:
            warn(f"config.yaml: {key} has an unusable value ({value!r}). Using the default: {default!r}")
            continue
        config[key] = value

    try:
        ZoneInfo(config["TIMEZONE"])
    except Exception:
        warn(f"config.yaml: TIMEZONE {config['TIMEZONE']!r} isn't a real timezone. Using Australia/Sydney.")
        config["TIMEZONE"] = DEFAULT_CONFIG["TIMEZONE"]

    if sorted(config["SECTION_ORDER"]) != sorted(page.SECTION_KEYS):
        warn(
            "config.yaml: SECTION_ORDER must list builders, business and launches once each. "
            f"Using the default order: {', '.join(DEFAULT_CONFIG['SECTION_ORDER'])}"
        )
        config["SECTION_ORDER"] = list(DEFAULT_CONFIG["SECTION_ORDER"])

    config["X_LIST_URL"] = tidy_x_list_url(config["X_LIST_URL"])
    return config


def source_problem(entry) -> str | None:
    """What's wrong with one line of sources.yaml, or None if it's fine."""
    if not isinstance(entry, dict):
        return "it isn't written as {name: ..., url: ..., section: ..., launch: ...}"
    missing = [key for key in ("name", "url", "section") if not entry.get(key)]
    if missing:
        return f"it has no {' or '.join(missing)}"
    if not str(entry["url"]).startswith(("https://", "http://")):
        return f"its url doesn't start with https:// ({str(entry['url'])[:40]!r})"
    if entry["section"] not in page.SECTION_KEYS:
        return f"its section is {entry['section']!r}, which must be one of: {', '.join(page.SECTION_KEYS)}"
    return None


def load_sources() -> tuple[list[dict], list[str]]:
    """Returns (usable sources, labels of sources skipped because of a mistake)."""
    loaded = read_yaml_file("sources.yaml")
    entries = loaded.get("sources") if isinstance(loaded, dict) else None
    if not isinstance(entries, list) or not entries:
        sys.exit("sources.yaml has no sources in it. It needs a 'sources:' line with at least one source under it.")

    usable, skipped, seen_urls = [], [], set()
    for position, entry in enumerate(entries, start=1):
        has_name = isinstance(entry, dict) and entry.get("name")
        label = str(entry["name"]) if has_name else f"source number {position}"

        problem = source_problem(entry)
        if problem:
            warn(f"sources.yaml: skipping {label} because {problem}.")
            skipped.append(f"{label} (mistake in sources.yaml)")
            continue

        url = str(entry["url"]).strip()
        if url in seen_urls:
            warn(f"sources.yaml: {label} is listed twice with the same url. Using it once.")
            continue
        seen_urls.add(url)

        launch = entry.get("launch", False)
        if not isinstance(launch, bool):
            warn(f"sources.yaml: {label} has launch: {launch!r}. It must be true or false. Treating it as false.")
            launch = False

        usable.append({"name": label, "url": url, "section": entry["section"], "launch": launch})

    if not usable:
        sys.exit("sources.yaml: every source has a mistake in it, so there is nothing to fetch. See the warnings above.")
    return usable, skipped
