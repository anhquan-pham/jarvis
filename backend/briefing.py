"""The morning briefing: only when the whole message is "good morning". No model is involved,
so nothing in it leaves this PC except the spoken audio when voice mode is on."""
import json
import re
from datetime import datetime, timedelta
from email.utils import parseaddr

from . import assignments, deadlines, gmail, my_reminders
from .errors import ToolError

PHRASE = re.compile(r"(?:hey |ok |okay )?(?:jarvis )?good ?morning(?: jarvis)?")
# Kept in chat history instead of the briefing, which may later be sent to a cloud model.
NOTE = "I gave the morning briefing. Its details are not kept in the chat history."
DAYS = 7


def wanted(message: str) -> bool:
    return PHRASE.fullmatch(" ".join(re.sub("[^a-z]", " ", message.lower()).split())) is not None


def _day(when: datetime, now: datetime) -> str:
    gap = (when.date() - now.date()).days
    name = {0: "today", 1: "tomorrow"}.get(gap, when.strftime("%A"))
    return f"{name} {when.strftime('%I:%M %p').lstrip('0')}"


def _deadlines(now: datetime) -> list[str]:
    events = assignments.unfinished(deadlines.fetch())
    due = sorted((datetime.fromisoformat(iso), title, course)
                 for title, course, iso in assignments.assignments(events))
    lines = [f"{title} ({course}), {_day(when, now)}" if course else f"{title}, {_day(when, now)}"
             for when, title, course in due if now <= when <= now + timedelta(days=DAYS)]
    return _section(f"Deadlines in the next {DAYS} days", lines, "No deadlines in the next 7 days.")


def _reminders(now: datetime) -> list[str]:
    lines = [f"{text}, {_day(due, now)}" for _, text, due in my_reminders._waiting()
             if due <= now + timedelta(days=DAYS)]
    return _section("Reminders", lines, "No reminders this week.")


def _mail(now: datetime) -> list[str]:
    found = gmail.gmail_search("is:unread in:inbox")  # the newest 5 at most
    if not found.startswith("["):
        return ["No unread email."]
    lines = []
    for mail in json.loads(found):
        name, address = parseaddr(mail["from"])
        lines.append(f"{name or address or 'Unknown sender'}: {mail['subject']}")
    return _section("Newest unread email", lines, "No unread email.")


def _section(title: str, lines: list[str], empty: str) -> list[str]:
    if not lines:
        return [empty]
    more = [f"- and {len(lines) - 8} more"] if len(lines) > 8 else []
    return [f"{title}:", *(f"- {line}" for line in lines[:8]), *more]


def build(now: datetime | None = None) -> str:
    now = now or datetime.now().astimezone()
    parts = [f"Good morning. Today is {now:%A, %B} {now.day}."]
    for label, section in (("Deadlines", _deadlines), ("Reminders", _reminders), ("Email", _mail)):
        try:  # one source failing must not hide the others
            parts.append("\n".join(section(now)))
        except ToolError as error:
            parts.append(f"{label}: {error}")
        except Exception:
            parts.append(f"{label}: could not be read.")
    return "\n\n".join(parts)
