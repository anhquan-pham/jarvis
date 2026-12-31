"""Controls open Windows apps through UI Automation: the app's buttons and fields as text.

Reading is immediate. Clicking and typing are only prepared here, like in browser.py.
"""
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import elements as shared
from . import trust
from .errors import ToolError
from .workspace import Pending, check_visible

# UI Automation must stay on one thread.
_thread = ThreadPoolExecutor(max_workers=1)
_current: dict | None = None  # the app read last: window, title, process, elements, descriptions
MAX_ELEMENTS = 120
OPEN_WAIT = 8  # seconds to wait for an app that was only just started
MAX_TEXT = 1500
KINDS = ("Button", "SplitButton", "CheckBox", "RadioButton", "ComboBox", "Edit", "Document",
         "Hyperlink", "MenuItem", "TabItem", "ListItem", "TreeItem", "DataItem")
# Keys that move around without sending, deleting or confirming anything.
SAFE_KEYS = {"escape": "{ESC}", "tab": "{TAB}", "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}", "right": "{RIGHT}",
             "page up": "{PGUP}", "page down": "{PGDN}", "home": "{HOME}", "end": "{END}", "back": "%{LEFT}",
             "find": "^f", "address bar": "^l"}
TEXT_KINDS = ("Edit", "Document")


def supported() -> bool:
    return os.name == "nt"


def _check_ready() -> None:
    if not supported():
        raise ToolError("App control works on Windows only.")
    try:
        import pywinauto  # noqa: F401
    except ImportError:
        raise ToolError("App control is not installed. Install requirements.txt (pywinauto).") from None


def _on_thread(function, *args):
    try:
        return _thread.submit(function, *args).result(timeout=60)
    except ToolError:
        raise
    except Exception:
        raise ToolError("The app action failed. Read the app again.") from None


def stem(process: str) -> str:
    return process.lower().removesuffix(".exe")


def _is_self(title: str) -> bool:
    return "j.a.r.v.i.s" in title.lower()  # the JARVIS page must not control itself


def _windows() -> list[tuple]:
    """Visible top-level windows as (window, title, process name)."""
    import psutil
    from pywinauto import Desktop

    found = []
    for window in Desktop(backend="uia").windows():
        try:
            title = window.window_text().strip()
            if not title or not window.is_visible():
                continue
            process = psutil.Process(window.process_id()).name()
        except Exception:  # the window closed while reading it
            continue
        found.append((window, title, process))
    return found


def _alias(key: str) -> str:
    """The program name behind a name from config/apps.json, such as 'vs code' -> 'code'."""
    from .tools import load_apps  # imported here because tools imports this module

    try:
        app = load_apps().get(key)
    except (OSError, ValueError):
        return ""
    if not app:
        return ""
    args = app.get("args", [])
    image = args[1] if args[:1] == ["--processStart"] else app["paths"][0].replace("\\", "/").split("/")[-1]
    return stem(image)


def _pick(name: str, windows: list[tuple]) -> list[tuple]:
    key = stem(name.strip().lower())
    want = _alias(key) or key
    exact = [w for w in windows if stem(w[2]) in (want, key)]
    loose = [w for w in windows if key in w[1].lower() or want in stem(w[2])]
    hits = [w for w in (exact or loose) if not _is_self(w[1])]
    if not hits:
        raise ToolError(f"No open window matches '{name}'. Open the app first, or call app_read "
                        "without a name to list the open windows.")
    return hits


def process_stem(name: str) -> str:
    """The program name for an app name, used to remember which apps are allowed."""
    key = stem(name.strip().lower())
    if supported():
        try:
            return stem(_on_thread(lambda: _pick(key, _windows()))[0][2])
        except ToolError:
            pass  # not open, or UI Automation is not installed: fall back to the name
    return _alias(key) or key.replace(" ", "")


def _kind(element) -> str:
    return element.element_info.control_type


def _label(element) -> str:
    info = element.element_info
    text = info.name or element.window_text()
    if not text:
        try:
            text = element.element_info.element.CurrentHelpText  # the tooltip of an icon-only button
        except Exception:
            text = ""
    text = text or info.automation_id or ""
    return " ".join(text.split())[:80]


def _describe(element) -> str:
    return f'{_kind(element)} "{_label(element)}"'


def _is_password(element) -> bool:
    try:
        return bool(element.element_info.element.CurrentIsPassword)
    except Exception:
        return False


def _value(element) -> str:
    reads = (lambda: element.get_value(), lambda: element.iface_text.DocumentRange.GetText(MAX_TEXT),
             lambda: element.window_text())
    for read in reads:
        try:
            text = read()
        except Exception:
            continue
        if isinstance(text, str) and text.strip():
            return text.strip()[:MAX_TEXT]
    return ""


def _marked(element) -> str:
    """Whether a box is ticked or an item selected, so a click that only does that is noticed."""
    for read in ("get_toggle_state", "is_selected"):
        try:
            return str(getattr(element, read)())
        except Exception:
            continue
    return ""


def _collect(window, find: str = "") -> list[tuple]:
    """The usable items as (element, description, text in it). With find, only matching ones."""
    items = []
    limit = shared.FIND_LIMIT if find else MAX_ELEMENTS
    for element in window.descendants():
        try:
            if _kind(element) not in KINDS:
                continue
            # The name is checked first, so a search reads little from the items it skips.
            description = _describe(element)
            if find and not shared.matches(description, find):
                continue
            if not element.is_visible() or not element.is_enabled():
                continue
        except Exception:  # an element vanished while reading
            continue
        value = ""
        if not find and _kind(element) in TEXT_KINDS and not _is_password(element):
            value = _value(element)
        items.append((element, description, value))
        if len(items) >= limit:
            break
    return items


def _render(window, title: str, process: str, items: list[tuple], find: str = "") -> str:
    global _current
    elements, descriptions, lines, texts = {}, {}, [], []
    for number, (element, description, value) in enumerate(items, 1):
        elements[number], descriptions[number] = element, description
        lines.append(f"[{number}] {description}")
        if value:
            texts.append(f"[{number}] contains:\n{value}")
    _current = {"window": window, "title": title, "process": process,
                "elements": elements, "descriptions": descriptions}
    head = f"Window: {title[:150]}\nApp: {stem(process)}\n\n"
    if find and not items:
        return head + f"Nothing named like '{find}' was found. Try other words, or read without find."
    return (head + "\n\n".join(texts)
            + "\n\nElements (use the number to click or type):\n" + "\n".join(lines))


def _snapshot(window, title: str, process: str, find: str = "") -> str:
    return _render(window, title, process, _collect(window, find), find)


def _state(window):
    """What the window shows now, to tell whether a click changed it. None if it cannot be read."""
    try:
        items = _collect(window)
        return (window.window_text(), [(d, v, _marked(e)) for e, d, v in items]), items
    except Exception:
        return None


def _click_and_check(element, act) -> str:
    window, process = _current["window"], _current["process"]
    first = _state(window)
    act(element)
    if first is None:
        time.sleep(0.7)
        return _reread()
    latest = {}

    def read():
        now = _state(window)
        if now is None:
            return None
        latest["items"] = now[1]
        return now[0]

    changed, seen = shared.wait_for_change(read, first[0])
    if changed is None:
        return "Done. Read the app again to see the result."
    text = _render(window, seen[0], process, latest["items"])
    return text if changed else f"{shared.NO_CHANGE}\n\n{text}"


def _reread() -> str:
    try:
        window = _current["window"]
        return _snapshot(window, window.window_text(), _current["process"])
    except Exception:
        return "Done. Read the app again to see the result."


def app_read(name: str = "", find: str = "") -> str:
    """List the open windows, or read one app and number its buttons and fields."""
    _check_ready()
    find = find.strip()

    def go():
        windows = [w for w in _windows() if not _is_self(w[1])]
        if not name.strip():
            if not (find and _current):
                return "Open windows:\n" + "\n".join(f"- {t[:80]} ({stem(p)})" for _, t, p in windows[:40])
            window = _current["window"]  # search the app read last
            return _snapshot(window, window.window_text(), _current["process"], find)
        # An app that was just opened needs a moment to show its window and buttons.
        deadline = time.monotonic() + OPEN_WAIT
        while True:
            try:
                window, title, process = _pick(name, windows)[0]
                break
            except ToolError:
                if time.monotonic() >= deadline:
                    raise
            time.sleep(1)
            windows = [w for w in _windows() if not _is_self(w[1])]
        text = _snapshot(window, title, process, find)
        # Apps like LM Studio build their list on the first read.
        if len(_current["elements"]) < (1 if find else 5):
            time.sleep(1.5)
            text = _snapshot(window, title, process, find)
        return text

    return _on_thread(go)


def _find(ref: str):
    """Return (element, description) for a numbered element of the app read last."""
    if not re.fullmatch(r"\d{1,3}", ref):
        raise ToolError("ref must be an element number from the app.")
    if _current is None:
        raise ToolError("Use app_read first.")
    element = _current["elements"].get(int(ref))
    if element is None:
        raise ToolError("That element is not in the app. Use app_read again.")
    try:
        description = _describe(element)
    except Exception:
        raise ToolError("That element is gone. Use app_read again.") from None
    if description != _current["descriptions"][int(ref)]:
        raise ToolError("That element changed. Use app_read again.")
    return element, description


def _prepare(ref: str, verb: str, extra: str, act, risky: bool = False, check: bool = False) -> Pending:
    description = _on_thread(lambda: _find(ref)[1])
    process, title = _current["process"], _current["title"]
    risky = risky or trust.is_risky(description)

    def execute() -> str:
        def go():
            element, now = _find(ref)
            # Do only what was shown on the approval card.
            if now != description or _current["process"] != process:
                raise ToolError("The app changed while waiting, so nothing was done.")
            if check:
                return _click_and_check(element, act)
            act(element)
            time.sleep(0.7)
            return _reread()

        return _on_thread(go)

    return Pending(f"{verb} in {stem(process)}", f"Element: {description}{extra}\nWindow: {title[:150]}",
                   execute,
                   "" if risky or trust.is_personal(description + extra) else trust.app_target(process), risky)


def _click(element) -> None:
    for method in ("invoke", "toggle", "select"):
        try:
            getattr(element, method)()
            return
        except Exception:
            continue
    element.click_input()


def app_click(ref: str) -> Pending:
    _check_ready()

    def act(element):
        # In File Explorer one click only selects; a folder or file opens with two.
        if stem(_current["process"]) == "explorer" and _kind(element) in ("ListItem", "DataItem"):
            element.click_input(double=True)
        else:
            _click(element)

    return _prepare(ref, "Click", "", act, check=True)


def app_keys(key: str) -> str:
    """Scroll or move around in the app read last."""
    _check_ready()
    name = " ".join(key.lower().split())
    if name not in SAFE_KEYS:
        raise ToolError("Use one of: " + ", ".join(SAFE_KEYS) + ".")
    if _current is None:
        raise ToolError("Use app_read first.")

    def go():
        from pywinauto import keyboard

        _current["window"].set_focus()
        keyboard.send_keys(SAFE_KEYS[name])
        time.sleep(0.5)
        return _reread()

    return _on_thread(go)


def _escape(text: str) -> str:
    """Typed text must not be read as key commands such as ^ (Ctrl) or % (Alt)."""
    return re.sub(r"([{}()+^%~])", lambda m: "{" + m[1] + "}", text)


def _type(element, text: str, replace: bool, send: bool) -> None:
    from pywinauto import keyboard

    done = False
    if replace:
        try:
            element.set_edit_text(text)
            done = True
        except Exception:
            pass
    if not done:
        element.set_focus()
        if replace:
            keyboard.send_keys("^a", pause=0.01)  # select the old text so the new text replaces it
        keyboard.send_keys(_escape(text), with_spaces=True, with_tabs=True, pause=0.01)
    if send:
        element.set_focus()
        keyboard.send_keys("{ENTER}")


def app_type(ref: str, text: str, submit: str = "no") -> Pending:
    _check_ready()
    check_visible(text)
    if "\n" in text or len(text) > 2000:
        raise ToolError("Type one line of at most 2000 characters.")
    send = submit.strip().lower() in ("yes", "true")

    def inspect() -> str:
        element = _find(ref)[0]
        if _is_password(element):
            raise ToolError("JARVIS does not type passwords. The user signs in themselves.")
        return _kind(element)

    replace = _on_thread(inspect) == "Edit"
    note = "\nThis replaces the text in the field." if replace else "\nTyped where the cursor is."
    return _prepare(ref, "Type and SUBMIT" if send else "Type", f"\nText: {text}{note}",
                    lambda element: _type(element, text, replace, send), risky=send)
