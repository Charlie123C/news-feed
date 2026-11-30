"""Downloads one RSS/Atom feed and turns it into a simple list of stories.

Used by build.py. Not meant to be run on its own.
"""

from __future__ import annotations

import calendar
import gzip
import html
import re
import urllib.request
from datetime import datetime, timedelta, timezone

# Some sites block Python's default User-Agent, so we look like a normal browser.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT_SECONDS = 25
GZIP_MAGIC_BYTES = b"\x1f\x8b"

# Entries with no date can't be filtered by age, so we only take the first few
# (feeds list newest first) to avoid swallowing a feed's whole history.
MAX_UNDATED_ENTRIES = 10
MAX_TITLE_LENGTH = 200


def download(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
            "Accept-Encoding": "gzip",
        },
    )
    # urlopen follows redirects by itself (needed for the Google AI feed).
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        body = response.read()

    # Python doesn't unzip responses for us, and some servers (DeepMind's) send gzip
    # whether or not it was asked for. Checking the first two bytes catches every case.
    if body[:2] == GZIP_MAGIC_BYTES:
        body = gzip.decompress(body)
    return body


def clean_title(raw_title: str) -> str:
    text = re.sub(r"<[^>]+>", "", raw_title or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_TITLE_LENGTH:
        text = text[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
    return text


def entry_time(entry) -> datetime | None:
    """When the entry was posted, in UTC. None if the feed doesn't say."""
    for field in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(field)
        if parsed:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    return None


def fetch_source(source: dict, now: datetime, lookback_days: int) -> list[dict]:
    """Returns recent stories from one source. Raises an exception if the feed is broken."""
    import feedparser  # imported here so the page builder can be tested without it installed

    parsed = feedparser.parse(download(source["url"]))
    if not parsed.entries:
        problem = getattr(parsed, "bozo_exception", None)
        raise RuntimeError(f"feed had no readable entries ({problem})" if problem else "feed had no entries")

    oldest_allowed = now - timedelta(days=lookback_days)
    stories = []
    undated_taken = 0

    for entry in parsed.entries:
        title = clean_title(entry.get("title", ""))
        link = (entry.get("link") or "").strip()
        if not title or not link.startswith("http"):
            continue

        published = entry_time(entry)
        if published is None:
            if undated_taken >= MAX_UNDATED_ENTRIES:
                continue
            undated_taken += 1
            published = now
        elif published < oldest_allowed:
            continue

        stories.append(
            {
                "title": title,
                "url": link,
                "source": source["name"],
                "section": source["section"],
                "launch": bool(source.get("launch", False)),
                # A feed with a wrong clock shouldn't be able to post from the future.
                "published": min(published, now).isoformat(timespec="seconds"),
            }
        )
    return stories
