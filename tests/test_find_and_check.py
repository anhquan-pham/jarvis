"""Finding items by name, and checking that a click did something."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import appcontrol, browser, elements, tabs, tools

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(elements, "CHANGE_WAIT", 1.0)
    monkeypatch.setattr(elements, "STEP", 0.05)


# --- Windows apps, with stand-ins for the window and its buttons ---

class Button:
    def __init__(self, name, on_click=lambda: None, kind="Button"):
        self.element_info = SimpleNamespace(control_type=kind, name=name, automation_id="")
        self.invoke = on_click

    def window_text(self):
        return ""

    def is_visible(self):
        return True

    def is_enabled(self):
        return True


@pytest.fixture
def app(monkeypatch):
    items = [Button(f"Item {n}") for n in range(200)]
    items.append(Button("Load Model", lambda: items.insert(0, Button("Eject"))))
    items.append(Button("Load nothing"))
    window = SimpleNamespace(descendants=lambda: list(items), window_text=lambda: "Studio")
    monkeypatch.setattr(appcontrol, "_check_ready", lambda: None)
    monkeypatch.setattr(appcontrol, "_windows", lambda: [(window, "Studio", "studio.exe")])
    monkeypatch.setattr(appcontrol, "_current", None)
    return items


def test_find_reaches_past_the_first_120_items(app):
    assert "Load Model" not in appcontrol.app_read("studio")
    found = appcontrol.app_read("studio", "load MODEL")
    assert '[1] Button "Load Model"' in found and "Item" not in found
    assert "Nothing named like" in appcontrol.app_read("studio", "zebra")


def test_find_stops_at_ten_and_can_reuse_the_last_app(app):
    appcontrol.app_read("studio")
    found = appcontrol.app_read(find="item")
    assert "[10]" in found and "[11]" not in found


def test_app_click_reports_whether_anything_changed(app):
    appcontrol.app_read("studio", "load model")
    changed = appcontrol.app_click("1").execute()
    assert "Eject" in changed and elements.NO_CHANGE not in changed
    appcontrol.app_read("studio", "load nothing")
    assert appcontrol.app_click("1").execute().startswith(elements.NO_CHANGE)


# --- The user's Chrome, with a stand-in extension ---

def chrome(monkeypatch, states):
    sent = []

    def call(command, timeout=8):
        sent.append(command)
        action = command["action"]
        if action == "list":
            return [{"id": 1, "title": "Shop", "url": "https://shop.example/"}]
        if action == "read":
            return {"text": "long page text", "elements": ['[1] button "Next"']}
        if action == "describe":
            return {"element": 'button button "Next"', "secret": False}
        if action == "state":
            return states.pop(0) if len(states) > 1 else states[0]
        return True

    monkeypatch.setattr(tabs.bridge, "call", call)
    monkeypatch.setattr(tabs, "_last_read", {})
    return sent


def test_chrome_search_sends_the_words_and_leaves_out_page_text(monkeypatch):
    sent = chrome(monkeypatch, [None])
    result = tabs.read_page("shop", "Next Page")
    assert sent[-1]["find"] == ["next", "page"] and sent[-1]["limit"] == 10
    assert "long page text" not in result and '"Next"' in result
    assert "long page text" in tabs.read_page("shop") and "find" not in sent[-1]


@pytest.mark.parametrize("states,unchanged", [
    (["a"], True),
    (["a", "b"], False),
    ([None], False),  # an extension that has not been reloaded
])
def test_chrome_click_reports_whether_anything_changed(monkeypatch, states, unchanged):
    chrome(monkeypatch, states)
    tabs.read_page("shop")
    result = tabs.page_click("1").execute()
    assert result.startswith(elements.NO_CHANGE) is unchanged


# --- A real browser: the JARVIS browser and the extension's in-page code ---

PAGE = ('<title>Shop</title><p>Welcome</p>' + '<a href="/load-model">Other</a>' * 80 +
        '<button onclick="document.querySelector(\'p\').textContent=\'Loaded\'">Load model</button>'
        '<button>Dead button</button>').encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


@pytest.fixture
def site(tmp_path, monkeypatch):
    pytest.importorskip("playwright")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("BROWSER_HEADLESS", "1")
    monkeypatch.setenv("BROWSER_CHANNEL", "")
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "profile")
    monkeypatch.setattr(tools, "check_url", lambda url: url)  # allow the local test page
    try:
        browser._on_thread(browser._page)
    except tools.ToolError:
        server.shutdown()
        pytest.skip("No test browser is installed (as on the GitHub runner).")
    yield f"http://127.0.0.1:{server.server_port}/"
    browser.close()
    server.shutdown()


def test_browser_search_and_click_check(site):
    assert "Load model" not in browser.browser_open(site).split("Elements (")[1]  # past the first 60
    found = browser.browser_read("load model")
    assert '[1] button submit "Load model"' in found and "Other" not in found and "Welcome" not in found
    result = browser.browser_click("1").execute()
    assert "Loaded" in result and elements.NO_CHANGE not in result
    browser.browser_read("dead")
    assert browser.browser_click("1").execute().startswith(elements.NO_CHANGE)


def test_extension_code_in_a_real_page(site):
    source = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    in_page = source[source.index("function inPage"):source.index("async function handle")]
    browser.browser_open(site)

    def run(job):
        script = f"job => {{ {in_page}\nreturn inPage({{...job, url: job.url || location.href}}); }}"
        return browser._on_thread(lambda: browser._page().evaluate(script, job))

    assert len(run({"action": "read"})["elements"]) == 60
    found = run({"action": "read", "find": ["load", "model"], "limit": 10})
    assert found["elements"] == ['[1] button submit "Load model"']  # link addresses do not count
    before = run({"action": "state", "url": "https://elsewhere.example/"})
    assert before == run({"action": "state"})
    run({"action": "click", "ref": "1", "element": 'button submit "Load model"'})
    browser._on_thread(lambda: browser._page().wait_for_timeout(200))
    assert run({"action": "state"}) != before
