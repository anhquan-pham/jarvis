import json

import httpx
from fastapi.testclient import TestClient

from backend import screen, tools, workspace
from backend.approvals import Approvals
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app


def sse(delta):
    return f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\ndata: [DONE]\n\n"


def call(name, arguments="{}"):
    return sse({"tool_calls": [{"index": 0, "id": "c", "function": {"name": name, "arguments": arguments}}]})


def fake_shot():
    shot = screen.Shot("A screenshot.")
    shot.image = "data:image/jpeg;base64,PIXELS"
    return shot


def chat(tmp_path, monkeypatch, replies, message="what is on my screen?", provider="local"):
    monkeypatch.setitem(tools.FILE_TOOLS, "see_screen", (fake_shot, "", {}, None))
    seen = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        seen.append(request.content.decode())
        reply = replies[min(len(seen), len(replies)) - 1]
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, text=reply)

    transport = httpx.MockTransport(handler)
    local = LMStudio("http://fake/v1", transport=transport)
    cloud = {name: LMStudio("http://fake/v1", "big", transport, name=name, api_key="k")
             for name in ("groq", "gemini")}
    app = create_app(Settings(8000, "t", "", "", tmp_path), local, Approvals(timeout=0.05), cloud)
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    body = client.post("/api/v1/chat", json={"message": message, "provider": provider}).text
    return body, seen


def test_picture_reaches_the_local_model(tmp_path, monkeypatch):
    body, seen = chat(tmp_path, monkeypatch, [call("see_screen"), sse({"content": "A terminal."})])
    assert "message.completed" in body and "PIXELS" in seen[-1]
    assert json.loads(seen[-1])["messages"][-2]["role"] == "tool"


def test_cloud_gets_no_picture_without_approval(tmp_path, monkeypatch):
    body, seen = chat(tmp_path, monkeypatch, [call("see_screen"), sse({"content": "ok"})], provider="gemini")
    assert "Send this to gemini?" in body and "PIXELS" not in "".join(seen)


def test_groq_cannot_see(tmp_path, monkeypatch):
    body, seen = chat(tmp_path, monkeypatch, [call("see_screen"), sse({"content": "ok"})], provider="groq")
    assert "PIXELS" not in "".join(seen) and "cannot see pictures" in seen[-1]


def test_no_screenshot_unless_the_message_is_about_the_screen(tmp_path, monkeypatch):
    body, seen = chat(tmp_path, monkeypatch, [call("see_screen"), sse({"content": "ok"})], message="hello")
    assert "PIXELS" not in "".join(seen) and "not available" in seen[-1]
    for text in ("what's on my screen", "explain this error", "can you see the chart?"):
        assert "see_screen" in tools.allowed_tools(text, False)
    assert "see_screen" not in tools.allowed_tools("open youtube", False)


def test_clicks_ask_after_looking_at_the_screen(tmp_path, monkeypatch):
    done = []
    click = workspace.Pending("Click", "x", lambda: done.append(1) or "ok", target="app:notepad")
    monkeypatch.setitem(tools.FILE_TOOLS, "app_click", (lambda ref: click, "", {"ref": ""}, None))
    body, _ = chat(tmp_path, monkeypatch,
                   [call("see_screen"), call("app_click", '{"ref": "1"}'), sse({"content": "ok"})])
    assert "approval.required" in body and done == []


def test_model_without_vision_gets_a_clear_error(tmp_path, monkeypatch):
    body, _ = chat(tmp_path, monkeypatch, [call("see_screen"), httpx.Response(400, text="no images")])
    assert "load a vision model" in body


def test_capture_is_shrunk_and_encoded(monkeypatch):
    from PIL import Image

    monkeypatch.setattr(screen, "_grab", lambda: Image.new("RGB", (3840, 2160)))
    shot = screen.see_screen()
    assert "1600x900" in shot and shot.image.startswith("data:image/jpeg;base64,")
