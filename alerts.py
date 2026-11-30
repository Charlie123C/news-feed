"""Sends Telegram alerts for new launches.

The bot token and chat ID come from environment variables (GitHub repo secrets
TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID). They are never written to the logs.

Used by build.py. Not meant to be run on its own.
"""

from __future__ import annotations

import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

SEND_TIMEOUT_SECONDS = 20

SENT = "sent"
REJECTED = "rejected"        # Telegram said no: the token or chat ID is wrong. Needs fixing by hand.
UNREACHABLE = "unreachable"  # A network hiccup or Telegram being busy. Fixes itself, so we just retry.


def telegram_is_configured() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def send_telegram_message(text: str) -> str:
    """Returns SENT, REJECTED or UNREACHABLE. Never raises, so one bad send can't lose the others."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    payload = urllib.parse.urlencode(
        {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text}
    ).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=payload)
    try:
        with urllib.request.urlopen(request, timeout=SEND_TIMEOUT_SECONDS):
            return SENT
    except urllib.error.HTTPError as error:
        # Only the status code is logged: the request URL contains the bot token.
        too_busy = error.code == 429 or error.code >= 500
        if too_busy:
            print(f"  Telegram is busy (HTTP {error.code}). Will try again next run.")
            return UNREACHABLE
        print(f"  Telegram refused the message (HTTP {error.code}). Check the two secrets.")
        return REJECTED
    except Exception as error:
        # Deliberately broad, and only the error's type is printed (its text could include the URL).
        print(f"  Could not reach Telegram ({type(error).__name__}). Will try again next run.")
        return UNREACHABLE


def mark_all_as_alerted(state: dict) -> None:
    for item in state["items"].values():
        item["alerted"] = True


def title_is_alert_worthy(title: str, keywords: list[str]) -> bool:
    """True if the title contains any alert word. An empty word list means "alert on everything"."""
    wanted = [word.strip().lower() for word in keywords if word.strip()]
    if not wanted:
        return True
    lowered = title.lower()
    return any(word in lowered for word in wanted)


def send_launch_alerts(state: dict, now: datetime, max_age_hours: int, keywords: list[str]) -> tuple[int, int]:
    """Alerts for launch stories that haven't been alerted yet. Returns (sent, rejected).

    Each story carries an "alerted" flag in seen.json, which is what prevents duplicates.
    A failed send leaves the flag off, so the next hourly run retries it.
    """
    newest_allowed_age = (now - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
    pending = sorted(
        (item for item in state["items"].values() if item["launch"] and not item["alerted"]),
        key=lambda item: item["published"],
    )

    sent = rejected = 0
    for item in pending:
        if item["published"] < newest_allowed_age:
            item["alerted"] = True  # too old to be news, quietly mark as handled
            continue
        if not title_is_alert_worthy(item["title"], keywords):
            # Customer stories, research notes and routine version bumps land here.
            # They still appear on the page; they just don't ping the phone.
            item["alerted"] = True
            print(f"  no alert (no alert word in the title): {item['title']}")
            continue
        if not telegram_is_configured():
            print(f"  Telegram secrets not set, alert skipped for now: {item['title']}")
            continue
        outcome = send_telegram_message(f"🚀 {item['source']}\n{item['title']}\n{item['url']}")
        if outcome == SENT:
            item["alerted"] = True
            sent += 1
        elif outcome == REJECTED:
            rejected += 1
    return sent, rejected
