"""Upcoming deadlines from the D2L calendar feed (iCalendar format)."""
import json
import os
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from .errors import ToolError


def _text(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: " " if m[1] in "nN" else m[1], value).strip()[:200]


def _when(params: str, value: str) -> datetime:
    if len(value) == 8:  # date only: due by the end of that day
        return datetime.combine(datetime.strptime(value, "%Y%m%d"), time(23, 59)).astimezone()
    parsed = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return parsed.replace(tzinfo=timezone.utc).astimezone()
    zone = re.search(r"TZID=([^;:]+)", params)
    if zone:
        try:
            return parsed.replace(tzinfo=ZoneInfo(zone[1].strip('"'))).astimezone()
        except (KeyError, ValueError):
            pass  # unknown zone name: treat as this PC's time
    return parsed.astimezone()


def parse(feed: str) -> list[tuple[datetime, str, str]]:
    feed = re.sub(r"\r?\n[ \t]", "", feed)  # join folded lines
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", feed, re.S):
        fields = {}
        for line in block.splitlines():
            match = re.match(r"(SUMMARY|LOCATION|DTSTART)((?:;[^:]*)?):(.*)", line)
            if match:
                fields.setdefault(match[1], (match[2], match[3]))
        try:
            when = _when(*fields["DTSTART"])
        except (KeyError, ValueError):
            continue
        events.append((when, _text(fields.get("SUMMARY", ("", "Untitled"))[1]),
                       _text(fields.get("LOCATION", ("", ""))[1])))
    return sorted(events)


def fetch() -> list[tuple[datetime, str, str]]:
    url = os.getenv("D2L_CALENDAR_URL", "").strip()
    if not url:
        raise ToolError("The calendar is not set up. Add D2L_CALENDAR_URL to the .env file.")
    url = re.sub(r"^webcal://", "https://", url)
    try:
        response = httpx.get(url, timeout=15, follow_redirects=True)
        response.raise_for_status()
        feed = response.text
    except (httpx.HTTPError, httpx.InvalidURL):
        # The message leaves out the address because it contains a private token.
        raise ToolError("The calendar could not be downloaded. Check D2L_CALENDAR_URL.") from None
    if "BEGIN:VCALENDAR" not in feed:
        raise ToolError("That address did not return a calendar.")
    return parse(feed)


def get_deadlines(days: str = "7") -> str:
    from . import assignments  # it reads the feed through this module

    try:
        span = min(max(int(days), 1), 120)
    except ValueError:
        span = 7
    events = assignments.unfinished(fetch())
    now = datetime.now().astimezone()
    upcoming = [
        {"due": when.strftime("%A %b %d, %I:%M %p"), "title": title, "course": course}
        for when, title, course in events
        if now <= when <= now + timedelta(days=span)
    ]
    if not upcoming:
        return f"Nothing is listed in the next {span} days."
    return json.dumps(upcoming[:30])
