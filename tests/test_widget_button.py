import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.config import load_settings


@pytest.mark.parametrize("code,status,word", [(None, 200, "opened"), (0, 200, "already"), (1, 503, "could not")])
def test_open_widget(monkeypatch, code, status, word):
    started = []

    class Process:
        def __init__(self, args, **kw):
            started.append(args)

        def poll(self):
            return code

    async def no_wait(_):
        pass

    monkeypatch.setattr(main.subprocess, "Popen", Process)
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)
    monkeypatch.setattr(main.importlib.util, "find_spec", lambda name: object())
    settings = load_settings()
    client = TestClient(main.create_app(settings), base_url=f"http://127.0.0.1:{settings.port}")
    assert client.post("/api/v1/widget").status_code == 401
    assert not started
    reply = client.post("/api/v1/widget", headers={"X-Jarvis-Token": settings.token})
    assert reply.status_code == status and word in reply.text
    assert started[0][1].endswith("widget.py")
