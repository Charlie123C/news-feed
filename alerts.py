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


def telegram_is_configured() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def send_telegram_message(text: str) -> bool:
    """Returns True if Telegram accepted the message."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    payload = urllib.parse.urlencode(
        {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text}
    ).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=payload)
    try:
        with urllib.request.urlopen(request, timeout=SEND_TIMEOUT_SECONDS):
            return True
    except urllib.error.HTTPError as error:
        # Only the status code is logged: the request URL contains the bot token.
        print(f"  Telegram refused the message (HTTP {error.code}). Check the two secrets.")
    except (urllib.error.URLError, TimeoutError):
        print("  Could not reach Telegram. Will try again next run.")
    return False


def send_launch_alerts(state: dict, now: datetime, max_age_hours: int) -> int:
    """Alerts for launch stories that haven't been alerted yet. Returns how many were sent.

    Each story carries an "alerted" flag in seen.json, which is what prevents duplicates.
    A failed send leaves the flag off, so the next hourly run retries it.
    """
    newest_allowed_age = (now - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
    pending = sorted(
        (item for item in state["items"].values() if item["launch"] and not item["alerted"]),
        key=lambda item: item["published"],
    )

    sent = 0
    for item in pending:
        if item["published"] < newest_allowed_age:
            item["alerted"] = True  # too old to be news, quietly mark as handled
            continue
        if not telegram_is_configured():
            print(f"  Telegram secrets not set, alert skipped for now: {item['title']}")
            continue
        if send_telegram_message(f"🚀 {item['source']}\n{item['title']}\n{item['url']}"):
            item["alerted"] = True
            sent += 1
    return sent
