"""Websites and apps that may be used without asking each time.

Trust never covers risky actions (send, buy, delete...), and it can only be added
with the user's confirmation, so a web page cannot grant itself access.
"""
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ToolError
from .workspace import Pending

path: Path | None = None

# These can do anything (terminals) or guard secrets, so they always ask and cannot be allowed.
NEVER_APPS = {
    "powershell", "pwsh", "cmd", "conhost", "openconsole", "windowsterminal", "wt", "wsl", "bash",
    "regedit", "mmc", "taskmgr", "sechealthui", "windowsdefender",
    "keepass", "keepassxc", "1password", "bitwarden", "lastpass", "dashlane", "enpass", "nordpass",
}
RISKY_WORDS = (
    "buy", "purchase", "pay", "payment", "order", "checkout", "check out", "send", "post", "publish",
    "reply", "submit", "delete", "remove", "erase", "confirm", "transfer", "withdraw", "donate",
    "subscribe", "unsubscribe", "sign out", "log out", "logout", "install", "uninstall", "format",
    "accept", "agree", "authorize", "allow", "grant", "share", "invite", "save", "overwrite",
    "yes", "ok", "continue", "proceed", "run", "apply", "password", "terminal", "console",
    "powershell", "command prompt",
)
RISKY = re.compile(r"\b(" + "|".join(w.replace(" ", r"\s+") for w in RISKY_WORDS) + r")\b", re.I)


# Banking and email: clicks and typing there always ask.
BLOCKED_SITES = (
    "rbc.com", "rbcroyalbank.com", "royalbank.com", "td.com", "tdcanadatrust.com", "scotiabank.com",
    "bmo.com", "cibc.com", "atb.com", "nbc.ca", "tangerine.ca", "simplii.com", "servus.ca",
    "wealthsimple.com", "paypal.com",
)
EMAIL_SITES = (
    "mail.google.com", "outlook.live.com", "outlook.office.com", "outlook.office365.com",
    "mail.yahoo.com", "mail.proton.me",
)
# Email apps, and web browsers, which could be showing a bank or an inbox.
PRIVATE_APPS = {"outlook", "olk", "hxoutlook", "thunderbird", "chrome", "msedge", "firefox", "brave", "opera"}
# A field label or typed text that looks like personal information.
PERSONAL = re.compile(
    r"password|passcode|e-?mail|phone|address|birth|passport|social insurance|\bsin\b|"
    r"credit|debit|card number|\bcvv\b|bank|account number|(first|last|full) ?name|"
    r"[\w.+-]+@[\w-]+\.\w+|\d[\d ()-]{5,}\d", re.I)


def on_sites(url: str, sites: tuple) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(host == s or host.endswith("." + s) for s in sites)


def is_personal(text: str) -> bool:
    return bool(PERSONAL.search(text))


def is_risky(text: str) -> bool:
    """True if a button, link or field looks like it sends, buys, deletes or confirms something."""
    return bool(RISKY.search(text.replace("_", " ")))


def configure(db_path: Path) -> None:
    global path
    path = db_path
    _run("CREATE TABLE IF NOT EXISTS trusted ("
         "target TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")


def _run(sql: str, args: tuple = ()) -> list:
    if path is None:
        raise ToolError("The trust list is not available.")
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute(sql, args).fetchall()


def site_target(url: str) -> str:
    """'site:github.com' for a web address. www. is ignored; other subdomains stay separate."""
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    if on_sites(url, BLOCKED_SITES + EMAIL_SITES):
        return ""
    host = host.removeprefix("www.")
    return f"site:{host}" if "." in host else ""


def app_target(process: str) -> str:
    """'app:notepad' for a process name, or '' for apps that must always ask."""
    stem = process.strip().lower().removesuffix(".exe")
    return "" if not stem or stem in NEVER_APPS | PRIVATE_APPS else f"app:{stem}"


def trusted() -> list[str]:
    return [t for (t,) in _run("SELECT target FROM trusted ORDER BY target")]


def is_trusted(target: str) -> bool:
    if not target or path is None:
        return False
    try:
        return bool(_run("SELECT 1 FROM trusted WHERE target = ?", (target,)))
    except (ToolError, sqlite3.Error):
        return False


def _label(target: str) -> str:
    return target.split(":", 1)[1]


def _resolve(name: str) -> str:
    name = name.strip()
    if not name:
        raise ToolError("Say which website or app.")
    if "://" in name or ("." in name and not name.lower().endswith(".exe")):
        from .tools import check_url  # imported here because tools imports this module

        target = site_target(check_url(name))
        if not target:
            raise ToolError("That is not a valid website.")
        return target
    from . import appcontrol

    target = app_target(appcontrol.process_stem(name))
    if not target:
        raise ToolError(f"{name} always asks for approval and cannot be allowed.")
    return target


def trust(name: str):
    """Prepare allowing a website or app. Always needs the user's confirmation."""
    target = _resolve(name)
    if is_trusted(target):
        return f"{_label(target)} is already allowed."
    kind = "website" if target.startswith("site:") else "app"

    def execute() -> str:
        _run("INSERT OR IGNORE INTO trusted (target) VALUES (?)", (target,))
        return f"Done. JARVIS no longer asks before clicking or typing in {_label(target)}."

    return Pending(
        f"Stop asking about {_label(target)}?",
        f"From now on clicks and typing in the {kind} {_label(target)} run without asking.\n"
        "Sending, buying, deleting and similar actions still ask every time.\n"
        f"To undo: say 'stop trusting {_label(target)}'.",
        execute)


def untrust(name: str) -> str:
    """Take a website or app off the list. Removing trust is always safe, so no approval."""
    word = name.strip().lower()
    if not word:
        raise ToolError("Say which website or app.")
    hits = [t for t in trusted() if word in _label(t)]
    if not hits:
        return "Nothing on the list matches that."
    if len(hits) > 1:
        return "More than one matches. Ask which one:\n" + "\n".join(f"- {_label(t)}" for t in hits)
    _run("DELETE FROM trusted WHERE target = ?", (hits[0],))
    return f"JARVIS will ask again for {_label(hits[0])}."


def list_trusted() -> str:
    found = trusted()
    if not found:
        return "Nothing is allowed without asking yet."
    return "\n".join(f"- {_label(t)} ({'website' if t.startswith('site:') else 'app'})" for t in found)
