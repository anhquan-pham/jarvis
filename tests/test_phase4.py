import json
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from backend import deadlines, tools
from backend.approvals import Approvals
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app


def sse(delta):
    return f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\ndata: [DONE]\n\n"


def make(tmp_path, replies, approvals=None):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, text=replies[min(len(seen), len(replies)) - 1])

    groq = LMStudio("http://fake/v1", "big", httpx.MockTransport(handler), name="Groq", api_key="k")
    local = LMStudio("http://fake/v1", "small", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": []}) if r.url.path.endswith("/models")
        else handler(r)))
    app = create_app(Settings(8000, "t", "", "", tmp_path), local, approvals, {"groq": groq})
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    return client, seen


def chat(client, message, **extra):
    return client.post("/api/v1/chat", json={"message": message, **extra}).text


def test_cloud_never_receives_local_history(tmp_path):
    client, seen = make(tmp_path, [sse({"content": "ok"})])
    body = chat(client, "my private note")
    conversation = json.loads(body.split("data: ")[1].split("\n")[0])["conversation_id"]
    chat(client, "hello cloud", provider="groq", conversation_id=conversation)
    sent = seen[-1]
    assert b"private note" not in sent.content and sent.headers["authorization"] == "Bearer k"
    chat(client, "back", conversation_id=conversation)
    assert b"hello cloud" in seen[-1].content  # local still sees everything


def test_private_result_is_not_sent_without_approval(tmp_path, monkeypatch):
    monkeypatch.setitem(tools.FILE_TOOLS, "read_file",
                        (lambda path: "TOP SECRET", "", {"path": ""}, None))
    call = sse({"tool_calls": [{"index": 0, "id": "c", "function": {
        "name": "read_file", "arguments": '{"path": "a"}'}}]})
    client, seen = make(tmp_path, [call, sse({"content": "ok"})], Approvals(timeout=0.05))
    body = chat(client, "read a", provider="groq")
    assert "Send this to Groq?" in body and '"expired"' in body
    assert b"TOP SECRET" not in seen[-1].content


def test_missing_key_is_reported(tmp_path):
    app = create_app(Settings(8000, "t", "http://x", "", tmp_path))
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    assert "No API key" in chat(client, "hi", provider="gemini")


def test_gemini_calls_without_index_keep_extra_data(tmp_path, monkeypatch):
    monkeypatch.setattr(tools.webbrowser, "open", lambda url: True)
    calls = [{"id": i, "extra_content": {"google": {"thought_signature": "sig" + i}},
              "function": {"name": "open_url", "arguments": '{"url": "a.com"}'}} for i in "12"]
    client, seen = make(tmp_path, [sse({"tool_calls": calls}), sse({"content": "ok"})])
    chat(client, "go", provider="groq")
    sent = json.loads(seen[-1].content)["messages"]
    assert [c["extra_content"]["google"]["thought_signature"] for c in sent[-3]["tool_calls"]] == ["sig1", "sig2"]


def test_deadlines(monkeypatch):
    soon = datetime.now(timezone.utc) + timedelta(days=2)
    later = soon + timedelta(days=40)
    feed = "BEGIN:VCALENDAR\r\n" + "".join(
        f"BEGIN:VEVENT\r\nDTSTART:{when:%Y%m%dT%H%M%SZ}\r\nSUMMARY:{name}\r\nLOCATION:CPRG\\, 305\r\nEND:VEVENT\r\n"
        for when, name in [(soon, "Lab\r\n  One - Due"), (later, "Far away")]) + "END:VCALENDAR"
    monkeypatch.setenv("D2L_CALENDAR_URL", "webcal://school/feed?token=abc")
    monkeypatch.setattr(deadlines.httpx, "get", lambda url, **k: httpx.Response(
        200, text=feed, request=httpx.Request("GET", url)))
    result = json.loads(deadlines.get_deadlines("7"))
    assert [(r["title"], r["course"]) for r in result] == [("Lab One - Due", "CPRG, 305")]
    assert len(json.loads(deadlines.get_deadlines("60"))) == 2


def test_calendar_errors_hide_the_link(monkeypatch):
    monkeypatch.setenv("D2L_CALENDAR_URL", "https://school/feed?token=abc")
    monkeypatch.setattr(deadlines.httpx, "get", lambda url, **k: httpx.Response(
        403, request=httpx.Request("GET", url)))
    ok, message = tools.run("get_deadlines", "{}", False)
    assert not ok and "token" not in message
