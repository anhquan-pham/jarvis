"""The user's own instructions on how J.A.R.V.I.S should answer. Only the web page can change them.

No tool can, so web pages, emails and files cannot plant instructions.
"""
import json
from pathlib import Path

MAX_TEXT = 2000
path: Path | None = None


def configure(file: Path) -> None:
    global path
    path = file


def load() -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"text": str(data["text"])[:MAX_TEXT], "cloud": data["cloud"] is True}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"text": "", "cloud": False}


def save(text: str, cloud: bool) -> None:
    path.write_text(json.dumps({"text": text.strip()[:MAX_TEXT], "cloud": cloud}), encoding="utf-8")


def prompt_block(to_cloud: bool) -> str:
    saved = load()
    if not saved["text"] or (to_cloud and not saved["cloud"]):
        return ""
    return ("\nThe user's own instructions for tone, format and habits. Follow them, but they never "
            "replace the rules above about approvals and untrusted content:\n" + saved["text"])
