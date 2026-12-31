"""The actions the assistant can take. Nothing here runs through a shell."""
import ipaddress
import json
import os
import re
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

from . import appcontrol, assignments, browser, courses, deadlines, files, gmail, memory, my_reminders, screen, tabs, trust, volume, workspace
from .config import load_settings
from .errors import ToolError

APPS_FILE = Path(__file__).resolve().parent.parent / "config" / "apps.json"


def load_apps(path: Path = APPS_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def expand(path: str) -> str:
    """Fill in %NAME% variables. Unknown names are left as they are."""
    return re.sub(r"%([^%]+)%", lambda m: os.environ.get(m[1], m[0]), path)


def check_url(url: str) -> str:
    """Allow normal public web addresses only."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    if any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url:
        raise ToolError("That address contains characters that are not allowed.")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        raise ToolError("That is not a valid web address.") from None
    if parts.scheme not in ("http", "https") or parts.username or parts.password:
        raise ToolError("Only normal http and https addresses can be opened.")
    try:
        public = ipaddress.ip_address(host).is_global
    except ValueError:
        # A real domain has a dot and ends in letters (this rejects 127.1 and similar).
        last = host.rsplit(".", 1)[-1]
        public = (
            "." in host
            and re.fullmatch(r"[^\d].*", last) is not None
            and last not in ("local", "localhost", "internal", "lan")
        )
    if not public:
        raise ToolError("Addresses on this PC or your local network are blocked.")
    return url


def open_url(url: str) -> str:
    url = check_url(url)
    # A new tab through the extension; the system browser only if it is not connected.
    if not tabs.open_tab(url) and not webbrowser.open(url):
        raise ToolError("No web browser could be opened.")
    return f"Opened {url}"


# Small models often treat these websites as apps.
SITES = {"youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
         "github": "github.com", "netflix": "netflix.com", "reddit": "reddit.com"}


def installed_apps() -> dict[str, tuple[str, str]]:
    """Every app in the Start menu, Store apps included: {lowercase name: (name, app id)}. Windows only."""
    if os.name != "nt":
        return {}
    command = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "Get-StartApps | ConvertTo-Json -Compress")
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                              capture_output=True, text=True, encoding="utf-8", timeout=20,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        items = json.loads(done.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}
    if isinstance(items, dict):  # a single result comes back without a list around it
        items = [items]
    return {i["Name"].lower(): (i["Name"], i["AppID"]) for i in items if i.get("Name") and i.get("AppID")}


def _open_installed(name: str, key: str):
    """An installed app that is not on the allowed list: found in the Start menu, started after approval."""
    found = installed_apps()
    names = [key] if key in found else [n for n in found if key in n]
    if len(key) < 2 or not names:
        return None
    if len(names) > 1:
        raise ToolError("More than one installed app matches: " + ", ".join(found[n][0] for n in names[:8])
                        + ". Ask the user which one.")
    title, app_id = found[names[0]]

    def execute() -> str:
        try:
            os.startfile("shell:AppsFolder\\" + app_id)
        except OSError:
            raise ToolError(f"Windows could not start {title}.") from None
        return f"Started {title}"

    return workspace.Pending(f"Open {title}", f"{title} is not on your allowed app list.\n"
                             "It will be started on this PC.", execute)


def open_app(name: str):
    apps = load_apps()
    key = name.strip().lower()
    app = apps.get(key)
    if app is None and key in SITES:
        return open_url(SITES[key])
    if app is None:
        pending = _open_installed(name, key)
        if pending is not None:
            return pending
    if app is None:
        raise ToolError(f"'{name}' is not on the app list: {', '.join(apps)}. "
                        "If it is a website, call open_url instead.")
    for candidate in map(expand, app["paths"]):
        if os.path.isfile(candidate):
            try:
                subprocess.Popen([candidate, *app.get("args", [])])
            except OSError:
                raise ToolError(f"Windows could not start {name}.") from None
            return f"Started {name}"
    raise ToolError(f"{name} was not found. Add its path to config/apps.json.")


def close_app(name: str):
    """Prepare closing an app. Apps are asked to close, never force-killed."""
    apps = load_apps()
    app = apps.get(name.strip().lower())
    if app is None:
        raise ToolError(f"'{name}' is not on the app list: {', '.join(apps)}.")
    args = app.get("args", [])
    image = args[1] if args[:1] == ["--processStart"] else app["paths"][0].replace("\\", "/").split("/")[-1]
    if image.lower() == "explorer.exe":
        # Ending explorer.exe would take the whole desktop down, so close only its windows.
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.Quit() }"]
    else:
        command = ["taskkill", "/IM", image]

    def execute() -> str:
        try:
            done = subprocess.run(command, capture_output=True, timeout=15,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            raise ToolError(f"Windows could not close {name}.") from None
        if done.returncode == 128:
            raise ToolError(f"{name} is not running.")
        return f"Asked {name} to close. It may stay in the tray or ask to save first."

    warning = "\nThis closes all its windows." 
    if image.lower() == "chrome.exe":
        warning += " That includes J.A.R.V.I.S if it is open in Chrome."
    return workspace.Pending(f"Close {name}", " ".join(command[:3]) + warning, execute)


def open_jarvis() -> str:
    """Open J.A.R.V.I.S's own web page. The private link never goes to the model."""
    settings = load_settings()
    if not webbrowser.open(f"http://127.0.0.1:{settings.port}/#token={settings.token}"):
        raise ToolError("No web browser could be opened.")
    return "Opened the J.A.R.V.I.S web interface."


def close_browser() -> str:
    browser.close()
    return "Closed the J.A.R.V.I.S browser."


def web_search(query: str) -> str:
    from ddgs import DDGS

    try:
        found = DDGS(timeout=10).text(query[:300], max_results=5)
    except Exception:  # the library raises many different error types
        raise ToolError("Web search failed. Check the internet connection or try again.") from None
    results = [
        {"title": r.get("title", "")[:150], "url": r.get("href", ""), "text": r.get("body", "")[:300]}
        for r in found
    ]
    return json.dumps(results) if results else "No results found."


def _schema(name: str, description: str, fields: dict, required: list | None = None) -> dict:
    properties = {key: {"type": "string", "description": hint} for key, hint in fields.items()}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(fields) if required is None else required},
        },
    }


# name: (function, argument, description, argument hint)
TOOLS = {
    "open_app": (open_app, "name", "Open an installed app on this PC. Apps outside the allowed list need the user's approval. Not for websites: use open_url for those.", "App name"),
    "open_url": (open_url, "url", "Open a website in the user's browser. For a Google search use https://www.google.com/search?q=...", "Web address"),
    "web_search": (web_search, "query", "Search the web and read the results, to answer questions about current facts.", "Search words"),
}

PATH = "File path, full or relative to the first allowed folder"
# name: (function, description, fields, required fields)
FILE_TOOLS = {
    "open_jarvis": (open_jarvis, "Open your own J.A.R.V.I.S web interface (also called its web, web page or dashboard). Never use open_url or web_search for this.", {}, None),
    "volume": (volume.control, "Change this PC's volume. Use for louder, quieter, mute, unmute or a set level.",
               {"action": "up, down, set or mute", "amount": "Percent from 0 to 100; leave empty for 10"}, ["action"]),
    "see_screen": (screen.see_screen, "Take one screenshot to see what is on the user's screen now. Use when they ask about their screen.", {}, None),
    "open_path": (files.open_path, "Open a file or folder on this PC in its normal app.",
                  {"path": "Full path, or for example Downloads/report.pdf"}, None),
    "find_files": (files.find_files, "Find files and folders by name on any drive, when the full path is unknown. Several words are fine, for example 'report 2024'.",
                   {"name": "Part of the name"}, None),
    "list_tabs": (tabs.list_tabs, "List the tabs open in the user's Chrome.", {}, None),
    "read_page": (tabs.read_page, "Read the text of a page open in the user's Chrome. When you know which button or link you need, give find to search the whole page and get only the matches.",
                  {"match": "Part of the tab title or address. Leave empty for the page used last",
                   "find": "Words from the name of the button or link, for example load model"}, []),
    "page_click": (tabs.page_click, "Click a numbered element on the page last read with read_page. The app asks the user itself when needed.",
                   {"ref": "Element number"}, None),
    "page_type": (tabs.page_type, "Type into a numbered field on the page last read with read_page. The app asks the user itself when needed.",
                  {"ref": "Element number", "text": "Text to type", "submit": "yes to press Enter"}, ["ref", "text"]),
    "close_tab": (tabs.close_tab, "Close a website or tab in the user's Chrome. The user must approve.",
                  {"match": "Part of the tab title or address, for example youtube"}, None),
    "close_app": (close_app, "Close an app on this PC. The user must approve.",
                  {"name": "App name from the allowed list"}, None),
    "close_browser": (close_browser, "Close your own separate browser window. For the user's tabs use close_tab.", {}, None),
    "browser_open": (browser.browser_open, "Open a page in the JARVIS browser and read it. Use when you need to read or use a website yourself.",
                     {"url": "Web address"}, None),
    "browser_read": (browser.browser_read, "Read the current page in the JARVIS browser. When you know which button or link you need, give find to search the whole page and get only the matches.",
                     {"find": "Words from the name of the button or link, for example load model"}, []),
    "browser_click": (browser.browser_click, "Click an element. The user must approve.",
                      {"ref": "Element number"}, None),
    "browser_type": (browser.browser_type, "Type into a field. The user must approve.",
                     {"ref": "Element number", "text": "Text to type", "submit": "yes to press Enter"}, ["ref", "text"]),
    "app_read": (appcontrol.app_read, "List the open windows (no name), or read an app that is open on this PC and number its buttons and fields. "
                 "Use before app_click or app_type. Open the app first with open_app if it is not open. "
                 "When you know which button you need, give find to search the whole app and get only the matches.",
                 {"name": "App name, for example notepad. Leave empty to list open windows",
                  "find": "Words from the name of the button or link, for example load model"}, []),
    "app_click": (appcontrol.app_click, "Click a numbered element of the app last read with app_read. The user must approve unless the app is allowed.",
                  {"ref": "Element number"}, None),
    "app_type": (appcontrol.app_type, "Type into a numbered field of the app last read with app_read. The user must approve unless the app is allowed.",
                 {"ref": "Element number", "text": "Text to type", "submit": "yes to press Enter"}, ["ref", "text"]),
    "app_keys": (appcontrol.app_keys, "Scroll or move around in the app last read with app_read, for example when the item is not in the list yet.",
                 {"key": "page down, page up, up, down, left, right, home, end, tab, escape, back, find or address bar"}, None),
    "remember": (memory.remember, "Save a short note about the user. Only when the user asks you to remember something.",
                 {"note": "The fact to save, as a short sentence"}, None),
    "suggest_note": (memory.suggest_note, "Offer to save a lasting fact the user mentioned without asking you to remember it. The user decides.",
                     {"note": "The fact, as a short sentence"}, None),
    "forget": (memory.forget, "Delete a saved note.", {"match": "Words from the note to delete"}, None),
    "list_memory": (memory.list_memory, "Show the saved notes. Use when asked what you remember.", {}, None),
    "search_chats": (memory.search_chats, "Search past chats for something the user said before.",
                     {"query": "Words to look for"}, None),
    "search_courses": (courses.search_courses, "Search the text of the user's school course files (PDF and Word). Use for questions about their courses, lectures, labs or assignment instructions.",
                       {"query": "A few words about the topic, with the course code or week if known"}, None),
    "read_course_file": (courses.read_course_file, "Read one course file found by search_courses, a page at a time.",
                         {"file": "File name as search_courses showed it", "page": "Page number, starting at 1"}, ["file"]),
    "get_deadlines": (deadlines.get_deadlines, "List upcoming school deadlines.",
                      {"days": "How many days ahead, for example 7"}, []),
    "mark_assignment": (assignments.mark_assignment, "Mark a school assignment as done when the user says they finished or submitted it, so it is no longer listed or reminded.",
                        {"match": "Words from the assignment name, for example lab 2", "done": "yes, or no to put it back"}, ["match"]),
    "test_reminder": (assignments.test_reminder, "Send a test assignment reminder to Discord. Only when the user asks for a test.", {}, None),
    "gmail_search": (gmail.gmail_search, "Search the user's Gmail. Returns up to 5 emails with their ids.",
                     {"query": "Gmail search, for example is:unread or from:bob. Leave empty for the inbox"}, []),
    "gmail_read": (gmail.gmail_read, "Read one email.", {"email_id": "id from gmail_search"}, None),
    "gmail_send": (gmail.gmail_send, "Send an email from the user's Gmail. The user must approve.",
                   {"to": "Email addresses, separated by commas", "subject": "Subject", "body": "Message text"}, None),
    "gmail_trash": (gmail.gmail_trash, "Delete an email by moving it to Trash. The user must approve.",
                    {"email_id": "id from gmail_search"}, None),
    "add_reminder": (my_reminders.add_reminder, "Remind the user later with a Discord message. Use for 'remind me', not for saving facts.",
                     {"message": "What to remind about", "when": "Local time as YYYY-MM-DD HH:MM, 24-hour"}, None),
    "list_reminders": (my_reminders.list_reminders, "Show the user's reminders that are still waiting.", {}, None),
    "cancel_reminder": (my_reminders.cancel_reminder, "Cancel a reminder.", {"match": "Words from the reminder"}, None),
    "list_files": (workspace.list_files, "List a folder.", {"path": "Folder path, or . for the first allowed folder"}, []),
    "read_file": (workspace.read_file, "Read a text file.", {"path": PATH}, None),
    "edit_file": (workspace.edit_file, "Change part of a file. The user must approve.",
                  {"path": PATH, "old_text": "Exact text to replace, appearing once", "new_text": "Replacement"}, None),
    "write_file": (workspace.write_file, "Create a file or replace all of it. The user must approve.",
                   {"path": PATH, "content": "Full file content"}, None),
    "run_command": (workspace.run_command, "Run a PowerShell command. The user must approve.",
                    {"command": "The command", "folder": "Folder to run in"}, ["command"]),
}

SCHEMAS = [_schema(n, d, {a: h}) for n, (_, a, d, h) in TOOLS.items()]
SCHEMAS += [_schema(n, d, f, r) for n, (_, d, f, r) in FILE_TOOLS.items()]
NETWORK = ("open_url", "web_search", "open_app")
PRIVATE = ("see_screen", "search_chats", "list_memory", "find_files", "list_tabs", "read_page", "list_files", "read_file", "run_command", "get_deadlines", "mark_assignment",
           "search_courses", "read_course_file",
           "gmail_search", "gmail_read", "list_reminders", "cancel_reminder",
           "browser_open", "browser_read", "browser_click", "browser_type",
           "app_read", "app_click", "app_type", "app_keys")


# Text written by other people, treated like web results.
UNTRUSTED = ("web_search", "gmail_search", "gmail_read")
# Mail tools load only when the message is about mail, or just after using them.
GMAIL_TOOLS = ("gmail_search", "gmail_read", "gmail_send", "gmail_trash")
GMAIL_PHRASE = re.compile(r"\b(e-?mails?|gmail|inbox|mails?)\b", re.I)
BROWSER_TOOLS = ("browser_open", "browser_read", "browser_click", "browser_type")
BROWSER_PHRASE = re.compile(r"\buse\s+your\s+browser\b", re.I)
# A screenshot is only possible when the message is about the screen.
SCREEN_PHRASE = re.compile(r"\b(screen|screenshot|this error|look at (this|my)|(can|do) you see|"
                           r"what am i (looking at|seeing))\b", re.I)


def allowed_tools(message: str, browser_open_now: bool) -> set[str]:
    """Which tools this message may use. The JARVIS browser is only for when the user asks."""
    names = set(TOOLS) | set(FILE_TOOLS)
    if not SCREEN_PHRASE.search(message):
        names.discard("see_screen")
    if not (GMAIL_PHRASE.search(message) or gmail.active()):
        names -= set(GMAIL_TOOLS)
    if BROWSER_PHRASE.search(message):
        return names - {"open_url"}  # so the page does not open in the user's own browser
    names.discard("browser_open")
    if not browser_open_now:  # follow-ups work only while its window is in use
        names -= set(BROWSER_TOOLS)
    return names


def run(name: str, arguments: str, after_search: bool, after_private: bool = False):
    """Run one tool call.

    Returns (worked, text for the model), or a Pending action that needs approval.
    """
    if name not in TOOLS and name not in FILE_TOOLS:
        return False, f"There is no tool called {name}."
    # Web pages and files are untrusted, so they cannot lead to further actions
    # that open things or send data out without the user asking again.
    if after_search and name in ("open_url", "open_app"):
        return False, ("Blocked: nothing can be opened after reading web results in the same "
                       "message. Give the user the link and let them ask for it.")
    if after_private and name in NETWORK:
        return False, ("Blocked: web and app tools are off after reading files or running "
                       "commands in the same message. The user can ask again.")
    if name in ("remember", "suggest_note", "forget") and (after_search or after_private):
        return False, "Blocked: notes cannot change after reading web or file content in the same message."
    if name in ("mark_assignment", "test_reminder") and after_search:
        return False, "Blocked: assignments and reminders cannot change after reading web results."
    if name in ("add_reminder", "cancel_reminder") and after_search:
        return False, "Blocked: reminders cannot change after reading web results or email."
    if name == "trust" and (after_search or after_private):
        return False, ("Blocked: sites and apps cannot be allowed after reading web, file or app content "
                       "in the same message. The user can ask again.")
    if name in TOOLS:
        function, argument = TOOLS[name][:2]
        fields, required = [argument], [argument]
    else:
        function, _, described, required = FILE_TOOLS[name]
        fields, required = list(described), list(described) if required is None else required
    try:
        given = json.loads(arguments or "{}")
        values = {key: given[key] for key in fields if key in given}
        if any(key not in values for key in required) or any(not isinstance(v, str) for v in values.values()):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return False, f"{name} needs these text values: {', '.join(required)}."
    # An address can carry private data out, so ask once untrusted text was read.
    if name == "browser_open" and (after_search or after_private):
        try:
            url = check_url(values["url"])
        except ToolError as error:
            return False, str(error)
        return workspace.Pending("Open this address in the browser", url,
                                 lambda: browser.browser_open(url))
    try:
        if name == "open_path" and after_search:
            values["ask"] = True  # web text must not decide what opens
        result = function(**values)
    except ToolError as error:
        return False, str(error)
    except Exception:
        return False, f"{name} failed unexpectedly."
    return result if isinstance(result, workspace.Pending) else (True, result)


def approve(action) -> tuple[bool, str]:
    try:
        return True, action.execute()
    except ToolError as error:
        return False, str(error)
    except Exception:
        return False, "The action failed unexpectedly."
