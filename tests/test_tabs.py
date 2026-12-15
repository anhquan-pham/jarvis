import threading

import pytest
from fastapi.testclient import TestClient

from backend import tabs, tools
from backend.config import Settings
from backend.main import create_app


@pytest.fixture
def chrome(monkeypatch):
    """A stand-in extension that answers the bridge."""
    open_tabs = [
        {"id": 1, "title": "YouTube", "url": "https://youtube.com/watch?v=1"},
        {"id": 2, "title": "J.A.R.V.I.S YouTube", "url": "http://127.0.0.1:8000/"},
        {"id": 3, "title": "Docs", "url": "https://docs.example.com/"},
    ]
    closed = []

    def call(command, timeout=8):
        if command["action"] == "close":
            closed.extend(command["ids"])
            return True
        return [dict(t) for t in open_tabs]  # fresh data each time, like Chrome

    monkeypatch.setattr(tabs.bridge, "call", call)
    return open_tabs, closed


def test_close_waits_for_approval_and_skips_jarvis(chrome):
    action = tools.run("close_tab", '{"match": "youtube"}', False)
    assert chrome[1] == [] and "1 Chrome tab" in action.title
    assert tools.approve(action) == (True, "Closed 1 tab(s).") and chrome[1] == [1]


def test_tab_that_moved_is_not_closed(chrome):
    action = tools.run("close_tab", '{"match": "youtube"}', False)
    chrome[0][0]["url"] = "https://bank.example/"
    assert not tools.approve(action)[0] and chrome[1] == []


def test_not_connected():
    with pytest.raises(tools.ToolError, match="not connected"):
        tabs.Bridge().call({"action": "list"})


@pytest.mark.parametrize("headers,status", [
    ({}, 401),
    ({"X-Jarvis-Token": "main"}, 401),
    ({"X-Jarvis-Extension": "ext", "Origin": "http://evil.example"}, 403),
])
def test_extension_endpoint_is_protected(tmp_path, headers, status):
    app = create_app(Settings(8000, "main", "http://x", "", tmp_path, extension_token="ext"))
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    assert client.post("/ext/poll", json={}, headers=headers).status_code == status


def test_extension_token_cannot_use_the_api(tmp_path):
    app = create_app(Settings(8000, "main", "http://x", "", tmp_path, extension_token="ext"))
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    assert client.get("/api/v1/health", headers={"X-Jarvis-Token": "ext"}).status_code == 401
