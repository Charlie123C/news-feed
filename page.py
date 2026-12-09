"""Turns stories into the HTML pages: the daily page and the archive page.

Used by build.py. Not meant to be run on its own.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

STATIC_DIR = Path(__file__).parent / "static"
BACKGROUND_COLOUR = "#141b2d"  # keep in step with --night in static/style.css

# key used in sources.yaml -> (emoji, heading on the page).
# The ORDER they appear on the page is the SECTION_ORDER setting in config.yaml.
SECTIONS = {
    "launches": ("🚀", "Launches"),
    "builders": ("🛠", "Builders"),
    "business": ("📈", "Business"),
}
SECTION_KEYS = list(SECTIONS)


def clock_time(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def long_date(moment: datetime) -> str:
    return f"{moment.day} {moment.strftime('%B')}"


def posted_label(published: datetime, now: datetime) -> str:
    """'7:42 am' for today, 'Yesterday, 3:10 pm', or 'Tue 24 Nov, 3:10 pm' for older."""
    if published.date() == now.date():
        return clock_time(published)
    if published.date() == now.date() - timedelta(days=1):
        return f"Yesterday, {clock_time(published)}"
    return f"{published.strftime('%a')} {published.day} {published.strftime('%b')}, {clock_time(published)}"


def story_count_label(count: int) -> str:
    if count == 0:
        return "No new stories"
    return "1 new story" if count == 1 else f"{count} new stories"


def page_shell(config: dict, title: str, body: str) -> str:
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    home_name = escape(config["HOME_SCREEN_NAME"])
    return f"""<!doctype html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{escape(title)}</title>
<meta name="robots" content="noindex">
<meta name="referrer" content="no-referrer">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="{BACKGROUND_COLOUR}">
<!-- These make the page behave like an app when saved to the iPhone home screen. -->
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="{home_name}">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
<link rel="icon" type="image/png" href="icon-192.png">
<link rel="manifest" href="manifest.webmanifest">
<style>
{css}</style>
</head>
<body>
{body}
</body>
</html>
"""


def story_html(item: dict, time_label: str, timezone: ZoneInfo) -> str:
    published = datetime.fromisoformat(item["published"]).astimezone(timezone)
    tags = ""
    if item.get("new"):
        tags += '<span class="tag tag-new">New</span>'
    if links_to_code(item["url"]):
        tags += '<span class="tag">code</span>'
    # The link wraps the title AND the source/time line, so the whole row is tappable.
    return (
        f'<li><a class="story" href="{escape(item["url"], quote=True)}" rel="noopener">'
        f'<span class="story-title">{escape(item["title"])}</span>'
        f'<span class="story-meta">{tags}<span class="source">{escape(item["source"])}</span>'
        f'<time datetime="{published.isoformat()}">{escape(time_label)}</time></span>'
        "</a></li>"
    )


def links_to_code(url: str) -> bool:
    """GitHub links open code or release notes, not an article, so they get a "code" tag."""
    return (urlparse(url).hostname or "").removeprefix("www.") == "github.com"


def count_new(items: list[dict]) -> int:
    """Builders also shows older posts from this week. Only stories without "new": False count as new."""
    return sum(1 for item in items if item.get("new", True))


def tally_html(count: int) -> str:
    """The small number beside a heading. Sighted readers see "5"; a screen reader says "5 stories"."""
    noun = "story" if count == 1 else "stories"
    return f'<span class="tally">{count}<span class="visually-hidden"> {noun}</span></span>'


def sections_html(items: list[dict], timezone: ZoneInfo, label_for, show_empty: bool, order: list[str]) -> str:
    """One block per section in the given order, newest story first within each."""
    blocks = []
    for key in order:
        emoji, heading = SECTIONS[key]
        in_section = sorted(
            (item for item in items if item["section"] == key),
            key=lambda item: item["published"],
            reverse=True,
        )
        if not in_section and not show_empty:
            continue
        if in_section:
            rows = "\n".join(
                story_html(item, label_for(datetime.fromisoformat(item["published"]).astimezone(timezone)), timezone)
                for item in in_section
            )
            content = f'<ol class="stories">\n{rows}\n</ol>'
            tally = tally_html(len(in_section))
        else:
            content = '<p class="nothing">Nothing new</p>'
            tally = ""
        # aria-hidden: a screen reader says "Launches", not "rocket Launches".
        blocks.append(
            f'<section class="section">\n<h2><span><span class="emoji" aria-hidden="true">{emoji}</span>'
            f"{heading}</span> {tally}</h2>\n{content}\n</section>"
        )
    return "\n".join(blocks)


def render_daily_page(items: list[dict], failed_sources: list[str], now: datetime, config: dict) -> str:
    timezone = ZoneInfo(config["TIMEZONE"])
    local_now = now.astimezone(timezone)
    x_list_url = config.get("X_LIST_URL") or "https://x.com"

    failed_note = ""
    if failed_sources:
        noun = "source" if len(failed_sources) == 1 else "sources"
        names = escape(", ".join(failed_sources))
        failed_note = f'\n<p class="failed">{len(failed_sources)} {noun} failed today: {names}</p>'

    body = f"""<header class="masthead">
<h1>{local_now.strftime('%A')} <span class="date">{long_date(local_now)}</span></h1>
<p class="count">{story_count_label(count_new(items))}</p>
<nav class="actions">
<a class="button" href="{escape(x_list_url, quote=True)}" rel="noopener">Check my X List</a>
<a class="quiet-link" href="archive.html">Past days</a>
</nav>
</header>
<main>
{sections_html(items, timezone, lambda published: posted_label(published, local_now), True, config["SECTION_ORDER"])}
</main>
<footer class="closing">
<span class="horizon"><span class="sun"></span></span>
<p>That's everything for today.</p>{failed_note}
</footer>"""
    return page_shell(config, config["SITE_TITLE"], body)


def render_archive_page(all_items: list[dict], now: datetime, config: dict) -> str:
    timezone = ZoneInfo(config["TIMEZONE"])
    local_now = now.astimezone(timezone)
    oldest_day = local_now.date() - timedelta(days=config["ARCHIVE_DAYS"])

    by_day: dict = {}
    for item in all_items:
        day = datetime.fromisoformat(item["published"]).astimezone(timezone).date()
        if day >= oldest_day:
            by_day.setdefault(day, []).append(item)

    day_blocks = []
    for position, day in enumerate(sorted(by_day, reverse=True)):
        heading = f"{day.strftime('%A')} {day.day} {day.strftime('%B')}"
        opened = " open" if position == 0 else ""  # the newest day starts expanded
        day_blocks.append(
            f'<details class="day"{opened}>\n<summary><span class="day-name">{heading}</span> '
            f"{tally_html(len(by_day[day]))}</summary>\n"
            f"{sections_html(by_day[day], timezone, clock_time, False, config["SECTION_ORDER"])}\n</details>"
        )
    days_html = "\n".join(day_blocks) or '<p class="nothing">No past days yet.</p>'

    body = f"""<header class="masthead">
<h1>Past days <span class="date">Last {config['ARCHIVE_DAYS']} days</span></h1>
<nav class="actions">
<a class="button" href="./">Back to today</a>
</nav>
</header>
<main class="day-list">
{days_html}
</main>"""
    return page_shell(config, f"Past days | {config['SITE_TITLE']}", body)


def write_site(output_dir: Path, daily_html: str, archive_html: str, config: dict) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "index.html").write_text(daily_html, encoding="utf-8")
    (output_dir / "archive.html").write_text(archive_html, encoding="utf-8")

    for icon in STATIC_DIR.glob("*.png"):
        shutil.copy(icon, output_dir / icon.name)

    # The manifest is what lets Android/Chrome "install" the page. iPhones mostly
    # use the apple-* meta tags above, but read the icon and name from here too.
    manifest = {
        "name": config["SITE_TITLE"],
        "short_name": config["HOME_SCREEN_NAME"],
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": BACKGROUND_COLOUR,
        "theme_color": BACKGROUND_COLOUR,
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    (output_dir / "manifest.webmanifest").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def write_edition(output_dir: Path, stories: list[dict], now: datetime, config: dict) -> None:
    """edition.json: the morning page's stories as data, read by HQ's News tab.
    Same sections, same order, same "new" rule as the page, so the two never disagree."""
    sections = []
    for key in config["SECTION_ORDER"]:
        in_section = sorted(
            (story for story in stories if story["section"] == key),
            key=lambda story: story["published"],
            reverse=True,
        )
        sections.append({
            "key": key,
            "heading": SECTIONS[key][1],
            "stories": [
                {
                    "title": story["title"],
                    "url": story["url"],
                    "source": story["source"],
                    "published": story["published"],
                    "new": story.get("new", True),
                }
                for story in in_section
            ],
        })
    edition = {"version": 1, "built_at": now.isoformat(timespec="seconds"), "sections": sections}
    (output_dir / "edition.json").write_text(json.dumps(edition, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
