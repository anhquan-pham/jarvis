"""The user's own one-time reminders, sent to Discord through Hermes (like assignment alerts)."""
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from . import assignments
from .errors import ToolError

CHECK_SECONDS = 60
MAX_WAITING = 100
MAX_TEXT = 300
LATE = timedelta(minutes=5)
path: Path | None = None


def configure(db_path: Path) -> None:
    global path
    path = db_path
    _run("CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY, message TEXT NOT NULL, "
         "due TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0)")


def _run(sql: str, args: tuple = ()) -> list:
    if path is None:
        raise ToolError("Reminders are not available.")
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(sql, args).fetchall()


def _show(when: datetime) -> str:
    return when.strftime("%A %b %d %Y, %I:%M %p")


def _waiting() -> list[tuple[int, str, datetime]]:
    rows = [(i, m, datetime.fromisoformat(d)) for i, m, d in
            _run("SELECT id, message, due FROM reminders WHERE sent = 0")]
    return sorted(rows, key=lambda row: row[2])


def add_reminder(message: str, when: str) -> str:
    text = " ".join(message.split())[:MAX_TEXT]
    if not text:
        raise ToolError("Say what to remind about.")
    try:
        due = datetime.strptime(when.strip().replace("T", " "), "%Y-%m-%d %H:%M").astimezone()
    except ValueError:
        raise ToolError("Give the time as YYYY-MM-DD HH:MM (24-hour). Ask the user if it is unclear.") from None
    now = datetime.now().astimezone()
    if due <= now:
        raise ToolError(f"That time has passed. It is now {_show(now)}.")
    if len(_waiting()) >= MAX_WAITING:
        raise ToolError("There are too many reminders. Ask the user which to cancel.")
    _run("INSERT INTO reminders (message, due) VALUES (?, ?)", (text, due.isoformat()))
    return f"Reminder set for {_show(due)}: {text}"


def list_reminders() -> str:
    return "\n".join(f"- {_show(due)}: {text}" for _, text, due in _waiting()) or "No reminders are set."


def cancel_reminder(match: str) -> str:
    words = match.lower().split()
    if not words:
        raise ToolError("Say which reminder.")
    hits = [row for row in _waiting() if all(w in f"{row[1]} {_show(row[2])}".lower() for w in words)]
    if not hits:
        return "No reminder matches that."
    if len(hits) > 1:
        return "More than one reminder matches. Ask which one:\n" + "\n".join(
            f"- {_show(due)}: {text}" for _, text, due in hits)
    _run("DELETE FROM reminders WHERE id = ?", (hits[0][0],))
    return f"Cancelled: {hits[0][1]}"


def time_note(messages: list[str]) -> str:
    """The clock, only for talk about reminders, so other replies are unchanged."""
    if not any(re.search(r"\bremind", m, re.I) for m in messages):
        return ""
    return f"\nThe local time is now {datetime.now():%A %Y-%m-%d %H:%M}."


def send_due(now: datetime | None = None) -> int:
    """Send every reminder whose time has come. A failed one stays and is tried again."""
    now = now or datetime.now().astimezone()
    sent = 0
    for key, text, due in _waiting():
        if due > now:
            break
        late = f" (was set for {_show(due)})" if now - due > LATE else ""
        assignments.send(f"JARVIS reminder: {text}{late}")
        _run("UPDATE reminders SET sent = 1 WHERE id = ?", (key,))
        sent += 1
    return sent


class Watcher:
    """Checks for due reminders while JARVIS runs."""

    def __init__(self):
        self.stop_event = threading.Event()
        self.problem = ""

    def start(self) -> None:
        self.stop_event.clear()
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        self.stop_event.set()

    def check(self) -> None:
        problem = ""
        try:
            send_due()
        except ToolError as error:
            problem = str(error)
        except Exception as error:  # the thread must keep running
            problem = f"Reminder check failed: {type(error).__name__}"
        if problem and problem != self.problem:  # say it once, not every minute
            print(f"[JARVIS] Reminders: {problem}")
        self.problem = problem

    def _run(self) -> None:
        while not self.stop_event.is_set():
            self.check()
            self.stop_event.wait(CHECK_SECONDS)
