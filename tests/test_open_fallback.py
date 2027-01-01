from backend import routines, tabs, tools
from backend.errors import ToolError


def silent(command, timeout=8):
    raise ToolError(tabs.NOT_CONNECTED)


def test_silent_extension_falls_back_to_the_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(tabs.bridge, "connected", lambda: True)
    monkeypatch.setattr(tabs.bridge, "call", silent)
    monkeypatch.setattr(tools.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(tools, "open_app", lambda name: f"Started {name}")
    monkeypatch.setenv("D2L_URL", "https://d2l.example.com")
    reply = routines.answer("study mode")
    assert opened == ["https://d2l.example.com"] and "not connected" not in reply
