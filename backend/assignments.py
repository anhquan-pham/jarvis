"""Keeps track of D2L assignments and sends a Discord reminder through Hermes before they are due."""
import os
import re
import shutil
import sqlite3
import subprocess
import threading
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from . import deadlines
from .errors import ToolError

REMIND_BEFORE = timedelta(hours=6)
CHECK_SECONDS = 600
# D2L names calendar entries "Lab 1 - Due". Classes and "- Available" entries are not deadlines.
ENDING = re.compile(r"\s*-\s*(due|availability ends)\s*$", re.I)
path: Path | None = None


def configure(db_path: Path) -> None:
    global path
    path = db_path
    _run("CREATE TABLE IF NOT EXISTS assignments (title TEXT NOT NULL, course TEXT NOT NULL, "
         "due TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, reminded INTEGER NOT NULL DEFAULT 0, "
         "PRIMARY KEY (title, course, due))")


def _run(sql: str, args: tuple = ()) -> list:
    if path is None:
        raise ToolError("Assignment tracking is not available.")
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(sql, args).fetchall()


def _key(when: datetime, title: str, course: str) -> tuple[str, str, str]:
    return ENDING.sub("", title), course, when.astimezone().isoformat()


def assignments(events) -> list[tuple[str, str, str]]:
    """The deadlines in the feed. "Availability Ends" counts only when the item has no "Due" entry."""
    has_due = {(ENDING.sub("", title), course) for _, title, course in events
               if (found := ENDING.search(title)) and found[1].lower() == "due"}
    listed = []
    for when, title, course in events:
        ending = ENDING.search(title)
        if ending and (ending[1].lower() == "due" or (ENDING.sub("", title), course) not in has_due):
            listed.append(_key(when, title, course))
    return list(dict.fromkeys(listed))


def sync(now: datetime | None = None) -> None:
    """Copy the feed into the list. Done marks and sent reminders are kept."""
    now = now or datetime.now().astimezone()
    listed = assignments(deadlines.fetch())
    for key in listed:
        _run("INSERT OR IGNORE INTO assignments (title, course, due) VALUES (?, ?, ?)", key)
    # Anything upcoming that left the feed was deleted or moved by the instructor.
    for title, course, due in _run("SELECT title, course, due FROM assignments"):
        if datetime.fromisoformat(due) > now and (title, course, due) not in listed:
            _run("DELETE FROM assignments WHERE title = ? AND course = ? AND due = ?", (title, course, due))


def unfinished(events) -> list:
    """The feed entries without the ones marked done, including their "Availability Ends" entry."""
    if path is None or not path.exists():
        return events
    done = [(title, course, datetime.fromisoformat(due)) for title, course, due in
            _run("SELECT title, course, due FROM assignments WHERE done = 1")]
    listed = set(assignments(events))

    def finished(when, title, course) -> bool:
        key = _key(when, title, course)
        # A closing date belongs to the done item with the same name due shortly before it.
        gap = timedelta(0) if key in listed else timedelta(days=14)
        return any((t, c) == key[:2] and timedelta(0) <= when - due <= gap for t, c, due in done)

    return [event for event in events if not finished(*event)]


def _line(title: str, course: str, due: str) -> str:
    when = datetime.fromisoformat(due).strftime("%A %b %d, %I:%M %p")
    return f"{title} ({course}), due {when}" if course else f"{title}, due {when}"


def mark_assignment(match: str, done: str = "yes") -> str:
    words = re.findall(r"[a-z0-9]+", match.lower())
    if not words:
        raise ToolError("Say which assignment.")
    value = 0 if done.strip().lower() in ("no", "false", "not done") else 1
    try:
        sync()
    except ToolError:
        if not _run("SELECT 1 FROM assignments"):
            raise
    since = datetime.now().astimezone() - timedelta(days=7)
    hits, dated = [], []
    for title, course, due in _run("SELECT title, course, due FROM assignments WHERE done = ?", (1 - value,)):
        when = datetime.fromisoformat(due)
        if when <= since:
            continue
        name = set(re.findall(r"[a-z0-9]+", f"{title} {course}".lower()))
        day = {when.strftime(f).lower() for f in ("%a", "%A", "%b", "%B")}
        if all(word in name for word in words):
            hits.append((title, course, due))
        # "quiz jan 5" tells repeated items apart. A month or weekday is needed, so numbers alone never match a date.
        elif day.intersection(words) and name.intersection(words) and all(
                word in name | day | {str(when.day), f"{when.day:02}"} for word in words):
            dated.append((title, course, due))
    hits = hits or dated
    if not hits:
        return "No assignment matches that."
    if len(hits) > 1:
        return "More than one assignment matches. Ask which one:\n" + "\n".join(
            f"- {_line(*hit)}" for hit in sorted(hits, key=lambda h: datetime.fromisoformat(h[2])))
    _run("UPDATE assignments SET done = ?, reminded = 0 WHERE title = ? AND course = ? AND due = ?",
         (value, *hits[0]))
    return f"{'Marked done' if value else 'Back on the list'}: {_line(*hits[0])}"


def send(message: str) -> None:
    """Send one Discord message with the Hermes app on this PC."""
    command = os.getenv("HERMES_COMMAND", "").strip() or "hermes"
    found = shutil.which(command)
    words = [found] if found else command.split()
    target = os.getenv("REMINDER_TARGET", "").strip() or "discord"
    # Feed text must not attach files (MEDIA:) or reach a Windows command shell.
    safe = re.sub(r'[&|<>^%!"]', " ", re.sub(r"(?i)media:", "media ", message))
    try:
        done = subprocess.run([*words, "send", "--to", target, safe], capture_output=True, text=True,
                              errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise ToolError("Hermes was not found. Set HERMES_COMMAND in the .env file.") from None
    except (OSError, subprocess.TimeoutExpired):
        raise ToolError("Hermes could not be started or took too long.") from None
    if done.returncode != 0:
        reason = (done.stderr or done.stdout or "").strip()[-300:]
        raise ToolError(f"Hermes could not send the message. {reason}".strip())


def test_reminder() -> str:
    send("JARVIS test reminder. Assignment alerts can reach you here.")
    return "Test reminder sent."


def remind(now: datetime | None = None) -> int:
    """Send one message for everything due soon that is not done. Returns how many it covered."""
    now = now or datetime.now().astimezone()
    due_soon = sorted(
        (row for row in _run("SELECT title, course, due FROM assignments WHERE done = 0 AND reminded = 0")
         if now < datetime.fromisoformat(row[2]) <= now + REMIND_BEFORE),
        key=lambda row: datetime.fromisoformat(row[2]))
    if not due_soon:
        return 0
    send("JARVIS reminder, due soon:\n" + "\n".join(f"- {_line(*row)}" for row in due_soon)
         + "\nTell JARVIS when it is done.")
    for row in due_soon:  # only after it was sent, so a failure is tried again
        _run("UPDATE assignments SET reminded = 1 WHERE title = ? AND course = ? AND due = ?", row)
    return len(due_soon)


class Watcher:
    """Checks the calendar in the background while JARVIS runs."""

    def __init__(self):
        self.stop_event = threading.Event()
        self.thread = None
        self.problem = ""

    def start(self) -> None:
        if not os.getenv("D2L_CALENDAR_URL", "").strip():
            print("[JARVIS] Assignment alerts are OFF: add D2L_CALENDAR_URL to the .env file.")
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def check(self) -> None:
        problems = []
        for step in (sync, remind):  # a calendar outage must not stop a reminder already known
            try:
                step()
            except ToolError as error:
                problems.append(str(error))
            except Exception as error:  # the thread must keep running
                problems.append(f"Assignment check failed: {type(error).__name__}")
        problem = " ".join(problems)
        if problem and problem != self.problem:  # say it once, not every ten minutes
            print(f"[JARVIS] Assignment alerts: {problem}")
        self.problem = problem

    def _run(self) -> None:
        while not self.stop_event.is_set():
            self.check()
            self.stop_event.wait(CHECK_SECONDS)
