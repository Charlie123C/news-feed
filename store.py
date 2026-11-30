"""Remembers every story we've already seen, in data/seen.json.

This file is the project's memory. It's what stops a story showing up twice,
stops duplicate Telegram alerts, and feeds the archive page.

Used by build.py. Not meant to be run on its own.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SEEN_FILE = Path(__file__).parent / "data" / "seen.json"

# Two titles this alike (0 to 1) count as the same story.
TITLE_SIMILARITY_THRESHOLD = 0.9
# Short titles like "v2.1.50" vs "v2.1.51" look alike but aren't duplicates,
# so the similar-title check only applies to longer titles.
MIN_TITLE_LENGTH_FOR_SIMILARITY = 25
SIMILAR_TITLE_MAX_GAP = timedelta(days=3)
# Tracking junk that sites add to links (BBC adds at_medium=RSS, for example).
TRACKING_PARAM_PREFIXES = ("utm_", "at_")

REQUIRED_TEXT_FIELDS = ("title", "url", "source", "section", "published")


def is_timestamp(value) -> bool:
    try:
        datetime.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def usable_item(item) -> dict | None:
    """Returns the item with any missing optional fields filled in, or None if it's unusable."""
    if not isinstance(item, dict):
        return None
    if any(not isinstance(item.get(field), str) for field in REQUIRED_TEXT_FIELDS):
        return None
    if not is_timestamp(item["published"]):
        return None
    if not is_timestamp(item.get("first_seen")):
        item["first_seen"] = item["published"]
    item["launch"] = item.get("launch") is True
    # An item with no "alerted" flag is treated as already handled: a missed alert
    # is better than a duplicate one.
    item["alerted"] = item.get("alerted", True) is not False
    return item


def load_state() -> dict:
    """Reads data/seen.json. A damaged file never stops the build: we start again from empty."""
    if not SEEN_FILE.exists():
        return {"last_scheduled_build": None, "items": {}}

    try:
        saved = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        saved_items = saved["items"]
        if not isinstance(saved_items, dict):
            raise TypeError("items is not a dictionary")
    except (OSError, ValueError, KeyError, TypeError):
        print("WARNING: data/seen.json is damaged and could not be read. Starting again from empty.")
        print("         The last good copy is still in the repo's history on GitHub.")
        return {"last_scheduled_build": None, "items": {}, "recovered_from_damage": True}

    items = {}
    for key, item in saved_items.items():
        cleaned = usable_item(item)
        if cleaned is not None:
            items[key] = cleaned

    last_build = saved.get("last_scheduled_build")
    return {"last_scheduled_build": last_build if is_timestamp(last_build) else None, "items": items}


def save_state(state: dict) -> None:
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    to_save = {"last_scheduled_build": state.get("last_scheduled_build"), "items": state["items"]}
    # sort_keys keeps the file in a stable order so git diffs stay small.
    text = json.dumps(to_save, indent=1, sort_keys=True, ensure_ascii=False)
    # Written to a temporary file first, then swapped in, so a crash mid-write
    # can't leave a half-written seen.json behind.
    temporary = SEEN_FILE.with_suffix(".json.tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    os.replace(temporary, SEEN_FILE)


def normalise_url(url: str) -> str:
    """Same story, same key: ignores tracking parameters, #fragments and trailing slashes."""
    parts = urlsplit(url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith(TRACKING_PARAM_PREFIXES)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def normalise_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def titles_match(title_a: str, title_b: str) -> bool:
    if title_a == title_b:
        return True
    # "Weekly roundup #41" and "Weekly roundup #42" are different posts, not duplicates.
    if re.findall(r"\d+", title_a) != re.findall(r"\d+", title_b):
        return False
    matcher = SequenceMatcher(None, title_a, title_b)
    # quick_ratio is a cheap upper bound, so most pairs are ruled out without the slow check.
    return matcher.quick_ratio() >= TITLE_SIMILARITY_THRESHOLD and matcher.ratio() >= TITLE_SIMILARITY_THRESHOLD


def is_similar_to_known(title: str, published: str, known: list[tuple[str, str]]) -> bool:
    """True if a recently published story already has (nearly) this title."""
    if len(title) < MIN_TITLE_LENGTH_FOR_SIMILARITY:
        return False
    published_at = datetime.fromisoformat(published)
    for known_title, known_published in known:
        gap = abs(published_at - datetime.fromisoformat(known_published))
        # Only compare stories from around the same time, so a regular column
        # with a repeating headline isn't hidden forever.
        if gap <= SIMILAR_TITLE_MAX_GAP and titles_match(title, known_title):
            return True
    return False


def add_new_stories(state: dict, stories: list[dict], now: datetime) -> list[dict]:
    """Adds stories we haven't seen before to the state. Returns just the new ones."""
    items = state["items"]
    known = [
        (normalise_title(item["title"]), item["published"])
        for item in items.values()
        if len(normalise_title(item["title"])) >= MIN_TITLE_LENGTH_FOR_SIMILARITY
    ]

    added = []
    for story in stories:
        key = normalise_url(story["url"])
        if key in items:
            continue

        title = normalise_title(story["title"])
        if is_similar_to_known(title, story["published"], known):
            continue

        items[key] = {
            **story,
            "first_seen": now.isoformat(timespec="seconds"),
            "alerted": False,
        }
        known.append((title, story["published"]))
        added.append(items[key])
    return added


def forget_old_stories(state: dict, now: datetime, keep_days: int) -> None:
    """Drops stories too old for the archive, so the file doesn't grow forever."""
    cutoff = (now - timedelta(days=keep_days)).isoformat(timespec="seconds")
    state["items"] = {
        key: item for key, item in state["items"].items() if item["published"] >= cutoff
    }
