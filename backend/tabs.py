"""Lists and closes tabs in the user's Chrome through the J.A.R.V.I.S extension."""
import queue
import secrets
import threading
import time

from .errors import ToolError
from .workspace import Pending

NOT_CONNECTED = ("The Chrome extension is not connected. "
                 "Check that it is installed and Chrome is open (see README).")


class Bridge:
    """The extension asks for work; tools wait here for its answer."""

    def __init__(self):
        self.commands: queue.Queue = queue.Queue()
        self.waiting: dict[str, tuple[threading.Event, list]] = {}
        self.last_seen = 0.0

    def call(self, command: dict, timeout: float = 8):
        if time.monotonic() - self.last_seen > 35:
            raise ToolError(NOT_CONNECTED)
        key = secrets.token_hex(8)
        done, box = threading.Event(), []
        self.waiting[key] = (done, box)
        self.commands.put({"id": key, **command})
        try:
            if not done.wait(timeout):
                raise ToolError(NOT_CONNECTED)
            return box[0]
        finally:
            self.waiting.pop(key, None)

    def answer(self, key: str, result) -> None:
        entry = self.waiting.get(key)
        if entry:
            entry[1].append(result)
            entry[0].set()

    def take(self) -> dict | None:
        """The next command that somebody is still waiting for."""
        while True:
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                return None
            if command["id"] in self.waiting:
                return command


bridge = Bridge()


def _tabs() -> list[dict]:
    tabs = bridge.call({"action": "list"})
    # Never offer the J.A.R.V.I.S tab itself.
    return [t for t in tabs if not t["url"].startswith(("http://127.0.0.1:", "http://localhost:"))]


def list_tabs() -> str:
    lines = [f"- {t['title'][:100]} ({t['url'].split('?')[0][:120]})" for t in _tabs()[:40]]
    return "Open tabs:\n" + "\n".join(lines) if lines else "No other tabs are open."


def close_tab(match: str) -> Pending:
    wanted = match.strip().lower()
    if len(wanted) < 2:
        raise ToolError("Say which tab: part of its title or address.")
    found = [t for t in _tabs() if wanted in t["title"].lower() or wanted in t["url"].lower()]
    if not found:
        raise ToolError(f"No open tab matches '{match}'.")

    def execute() -> str:
        # Close only what was shown, and only if it is still on the same address.
        now = {t["id"]: t["url"] for t in _tabs()}
        ids = [t["id"] for t in found if now.get(t["id"]) == t["url"]]
        if not ids:
            raise ToolError("Those tabs changed, so nothing was closed.")
        bridge.call({"action": "close", "ids": ids})
        return f"Closed {len(ids)} tab(s)."

    detail = "\n".join(f"{t['title'][:80]}\n  {t['url'][:100]}" for t in found)
    return Pending(f"Close {len(found)} Chrome tab(s)", detail, execute)
