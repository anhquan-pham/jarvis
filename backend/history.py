"""What JARVIS has done, for the history window."""
import json
import re
from urllib.parse import urlsplit

LABELS = {
    "open_app": "Opened app", "open_url": "Opened website", "web_search": "Searched the web",
    "open_jarvis": "Opened the web interface", "volume": "Volume", "see_screen": "Looked at the screen",
    "open_path": "Opened file or folder", "find_files": "Searched for files",
    "close_tab": "Closed tab", "close_app": "Closed app", "run_command": "Ran command",
    "write_file": "Wrote file", "edit_file": "Edited file", "read_file": "Read file",
    "gmail_search": "Searched email", "gmail_read": "Read email",
    "gmail_send": "Sent email", "gmail_trash": "Trashed email",
    "add_reminder": "Added reminder", "cancel_reminder": "Cancelled reminder",
}
# Only these are shown. Typed text, email bodies and file contents never are.
TARGETS = ("name", "app", "url", "path", "file", "command", "to", "query", "match",
           "message", "action", "key")
REFUSED = ("Not done: the request was", "The note was not saved")


def target(arguments: str) -> str:
    try:
        values = json.loads(arguments)
    except ValueError:  # long arguments are cut when saved, so pick the value out by hand
        values = {}
        for key in TARGETS:
            found = re.search(rf'"{key}"\s*:\s*("(?:[^"\\]|\\.)*")', arguments)
            if found:
                values[key] = json.loads(found.group(1), strict=False)
    if not isinstance(values, dict):
        return ""
    for key in TARGETS:
        value = values.get(key)
        if isinstance(value, str) and value.strip():
            if key == "url":  # the part after ? can hold sign-in codes
                parts = urlsplit(value if "//" in value else "//" + value)
                value = parts.netloc.split("@")[-1] + parts.path
            return " ".join(value.split())[:120]
    return ""


def describe(rows: list) -> list[dict]:
    items = []
    for tool, arguments, ok, result, created_at in rows:
        status = "done" if ok else "not approved" if result.startswith(REFUSED) else "failed"
        items.append({"time": created_at, "action": LABELS.get(tool, tool.replace("_", " ").capitalize()),
                      "target": target(arguments), "status": status})
    return items
