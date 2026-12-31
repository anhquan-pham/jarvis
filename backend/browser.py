"""Controls a separate Chrome profile. Clicking and typing are only prepared here."""
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor

from . import elements as shared
from . import trust
from .errors import ToolError
from .workspace import ROOT, Pending, check_visible

PROFILE = ROOT / "data" / "browser-profile"
# Playwright only works on the thread that started it, so use one thread for everything.
_thread = ThreadPoolExecutor(max_workers=1)
_playwright = None
_context = None

SNAPSHOT = """([words, limit]) => {
  document.querySelectorAll('[data-jarvis-ref]').forEach(e => e.removeAttribute('data-jarvis-ref'));
  const found = [];
  const query = 'a[href],button,input,textarea,select,[role=button],[role=link],[contenteditable=true]';
  for (const e of document.querySelectorAll(query)) {
    const box = e.getBoundingClientRect(), style = getComputedStyle(e);
    if (!box.width || !box.height || style.visibility === 'hidden' || e.type === 'hidden') continue;
    if (words.length) {
      const name = (e.tagName + ' ' + (e.type || '') + ' ' + (e.getAttribute('aria-label')
        || (e.labels && e.labels[0] && e.labels[0].innerText) || e.innerText || e.placeholder
        || e.name || e.title || (e.type === 'submit' ? e.value : '') || '')).replace(/\\s+/g, ' ').toLowerCase();
      if (!words.every(word => name.includes(word))) continue;
    }
    e.setAttribute('data-jarvis-ref', found.length + 1);
    found.push(1);
    if (found.length >= limit) break;
  }
  return document.body ? document.body.innerText.slice(0, 3000) : '';
}"""
# Everything a click could visibly change.
STATE = """() => location.href + '\\n' + (document.body ? document.body.innerText : '') + '\\n'
  + [...document.querySelectorAll('input,textarea,select,[aria-expanded],[aria-pressed],[aria-selected],[aria-checked],details')]
    .map(e => [e.value, e.checked, e.open, e.getAttribute('aria-expanded'), e.getAttribute('aria-pressed'),
               e.getAttribute('aria-selected'), e.getAttribute('aria-checked')].join()).join(';')"""
DESCRIBE = """e => {
  const kind = e.tagName.toLowerCase() + (e.type ? ' ' + e.type : '');
  const label = e.getAttribute('aria-label') || (e.labels && e.labels[0] && e.labels[0].innerText)
    || e.innerText || e.placeholder || e.name || e.title || (e.type === 'submit' ? e.value : '') || '';
  const link = e.href ? ' -> ' + e.href.slice(0, 120) : '';
  return kind + ' "' + label.trim().replace(/\\s+/g, ' ').slice(0, 80) + '"' + link;
}"""


def _allowed(url: str) -> bool:
    from .tools import check_url

    if not url.startswith(("http:", "https:")):
        return True  # data:, blob: and about: never leave the browser
    try:
        check_url(url)
        return True
    except ToolError:
        return False


def _page():
    global _playwright, _context
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ToolError("Browser control is not installed. Install requirements.txt.") from None
    if _context is not None:
        try:
            return _context.pages[-1] if _context.pages else _context.new_page()
        except Exception:
            _context = None  # the user closed the window
    if _playwright is None:
        _playwright = sync_playwright().start()
    try:
        _context = _playwright.chromium.launch_persistent_context(
            str(PROFILE),
            channel=os.getenv("BROWSER_CHANNEL", "chrome") or None,
            headless=os.getenv("BROWSER_HEADLESS") == "1",
            accept_downloads=False,
        )
    except Exception:
        raise ToolError("Chrome could not start. Close other JARVIS Chrome windows and try again.") from None
    _context.on("close", lambda _: _forget())  # the user closed the window
    # Pages must not reach this PC or your local network, even through links or redirects.
    _context.route("**/*", lambda route: route.continue_() if _allowed(route.request.url) else route.abort())
    return _context.pages[-1] if _context.pages else _context.new_page()


def _forget() -> None:
    global _context
    _context = None


def _on_thread(function, *args):
    try:
        return _thread.submit(function, *args).result(timeout=60)
    except ToolError:
        raise
    except Exception:
        raise ToolError("The browser action failed. Read the page again.") from None


def _snapshot(page, find: str = "") -> str:
    try:
        page.wait_for_load_state("domcontentloaded", timeout=10_000)
    except Exception:
        pass  # read whatever has loaded
    text = page.evaluate(SNAPSHOT, [shared.words(find), shared.FIND_LIMIT if find else 60])
    elements = [f"[{e.get_attribute('data-jarvis-ref')}] {e.evaluate(DESCRIBE)}"
                for e in page.query_selector_all("[data-jarvis-ref]")]
    if find:  # only the matching items, without the page text
        text = "" if elements else f"Nothing named like '{find}' was found. Try other words, or read without find."
    return (f"Page: {page.title()[:150]}\nAddress: {page.url[:300]}\n\n{text}\n\n"
            "Elements (use the number to click or type):\n" + "\n".join(elements))


def browser_open(url: str) -> str:
    from .tools import check_url

    url = check_url(url)

    def go():
        page = _page()
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        return _snapshot(page)

    return _on_thread(go)


def browser_read(find: str = "") -> str:
    return _on_thread(lambda: _snapshot(_page(), find.strip()))


def _state():
    try:
        return _page().evaluate(STATE)
    except Exception:  # the page is loading
        return None


def _find(ref: str):
    """Return (page, element, description) for a numbered element."""
    if not re.fullmatch(r"\d{1,3}", ref):
        raise ToolError("ref must be an element number from the page.")
    page = _page()
    element = page.query_selector(f'[data-jarvis-ref="{ref}"]')
    if element is None:
        raise ToolError("That element is not on the page. Use browser_read again.")
    return page, element, element.evaluate(DESCRIBE)


def _prepare(ref: str, title: str, extra: str, act, risky: bool = False, check: bool = False) -> Pending:
    def look():
        page, _, description = _find(ref)
        return page.url, description

    address, description = _on_thread(look)
    # Buttons that send, buy or delete always ask. Other actions can be allowed per site.
    risky = risky or trust.is_risky(description) or description.startswith("input submit")

    def execute() -> str:
        def go():
            page, element, now = _find(ref)
            # Do only what was shown on the approval card.
            if page.url != address or now != description:
                raise ToolError("The page changed while waiting, so nothing was done.")
            before = _state() if check else None
            act(element)
            if before is None:
                page.wait_for_timeout(1000)
                return _snapshot(_page())
            # wait_for_timeout, not sleep, so the browser keeps loading while we wait.
            changed, _ = shared.wait_for_change(
                _state, before, lambda seconds: _page().wait_for_timeout(seconds * 1000))
            text = _snapshot(_page())
            return f"{shared.NO_CHANGE}\n\n{text}" if changed is False else text

        return _on_thread(go)

    return Pending(title, f"Element: {description}{extra}\nPage: {address}", execute,
                   "" if risky or trust.is_personal(description + extra) else trust.site_target(address), risky)


def browser_click(ref: str) -> Pending:
    return _prepare(ref, "Click in the browser", "", lambda element: element.click(timeout=10_000), check=True)


def browser_type(ref: str, text: str, submit: str = "no") -> Pending:
    check_visible(text)
    if "\n" in text or len(text) > 2000:
        raise ToolError("Type one line of at most 2000 characters.")
    send = submit.strip().lower() in ("yes", "true")

    def is_password():
        return _find(ref)[1].get_attribute("type") == "password"

    if _on_thread(is_password):
        raise ToolError("JARVIS does not type passwords. The user signs in themselves.")

    def act(element):
        element.fill(text, timeout=10_000)
        if send:
            element.press("Enter")

    return _prepare(ref, "Type and SUBMIT in the browser" if send else "Type in the browser",
                    f"\nText: {text}", act, risky=send)


def is_open() -> bool:
    return _context is not None


def close() -> None:
    def stop():
        global _context
        if _context is not None:
            _context.close()
            _context = None

    _thread.submit(stop).result(timeout=20)


def chrome_path() -> str | None:
    paths = [os.path.join(os.environ.get(v, ""), "Google", "Chrome", "Application", "chrome.exe")
             for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    return next((p for p in paths if os.path.isfile(p)), shutil.which("chrome"))
