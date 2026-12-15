import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend import browser, tools

PAGE = b"""<title>Shop</title><p>Welcome</p>
<input aria-label="Search" onkeydown="if(event.key==='Enter')document.title='sent '+this.value">
<input type="password" aria-label="Password">
<button onclick="document.title='bought'">Buy now</button>"""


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
    yield f"http://127.0.0.1:{server.server_port}/"
    browser.close()
    server.shutdown()


def call(name, after_private=False, **values):
    return tools.run(name, json.dumps(values), False, after_private)


def ref(page, label):
    return next(line for line in page.splitlines() if line.startswith("[") and label in line).split("]")[0][1:]


def test_click_and_type_wait_for_approval(site):
    ok, page = call("browser_open", url=site)
    assert ok and "Welcome" in page
    click = call("browser_click", ref=ref(page, "Buy now"))
    assert "Buy now" in click.detail and "Page: Shop" in call("browser_read")[1]
    typing = call("browser_type", ref=ref(call("browser_read")[1], "Search"), text="hats", submit="yes")
    assert "SUBMIT" in typing.title and "hats" in typing.detail
    assert "sent hats" in tools.approve(typing)[1]


def test_changed_page_and_passwords_are_refused(site):
    page = call("browser_open", url=site)[1]
    assert "passwords" in call("browser_type", ref=ref(page, "Password"), text="x")[1]
    click = call("browser_click", ref=ref(page, "Buy now"))
    call("browser_open", url=site + "other")
    ok, message = tools.approve(click)
    assert not ok and ("changed" in message or "not on the page" in message)


def test_address_needs_approval_after_reading_private_data():
    action = call("browser_open", after_private=True, url="example.com/?q=secret")
    assert action.detail == "https://example.com/?q=secret"


def test_local_addresses_are_blocked_in_the_browser():
    assert not browser._allowed("http://127.0.0.1:8000/")
    assert not browser._allowed("http://192.168.0.1/")
    assert browser._allowed("https://example.com/")


def test_jarvis_browser_only_when_asked():
    normal = tools.allowed_tools("open youtube", False)
    assert "open_url" in normal and not normal & set(tools.BROWSER_TOOLS)
    asked = tools.allowed_tools("Use your browser to open youtube", False)
    assert "open_url" not in asked and set(tools.BROWSER_TOOLS) <= asked
    follow_up = tools.allowed_tools("click the first result", True)
    assert "browser_click" in follow_up and "browser_open" not in follow_up
