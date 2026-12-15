import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app

TOKEN = "test-token"
AUTH = {"X-Jarvis-Token": TOKEN}
DONE = 'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\ndata: {"choices":[{"delta":{"content":"lo"}}]}\n\ndata: [DONE]\n\n'


def make_client(tmp_path, stream=DONE, offline=False, status=200, seen=None):
    def handler(request):
        if offline:
            raise httpx.ConnectError("offline")
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "embed-x"}, {"id": "chat-x"}]})
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(status, text=stream)

    settings = Settings(8000, TOKEN, "http://fake/v1", "", tmp_path)
    llm = LMStudio("http://fake/v1", transport=httpx.MockTransport(handler))
    return TestClient(create_app(settings, llm), base_url="http://127.0.0.1:8000")


def chat(client, **body):
    return client.post("/api/v1/chat", json={"message": "hi", **body}, headers=AUTH)


def test_streams_reply_and_remembers_history(tmp_path):
    seen = []
    client = make_client(tmp_path, seen=seen)
    first = chat(client).text
    assert '"Hel"' in first and "message.completed" in first
    conversation = json.loads(first.split("data: ")[1].split("\n")[0])["conversation_id"]
    chat(client, conversation_id=conversation)
    assert [m["role"] for m in seen[1]["messages"]] == ["system", "user", "assistant", "user"]
    assert seen[0]["model"] == "chat-x"


@pytest.mark.parametrize("kwargs,expected", [
    ({"offline": True}, "not reachable"),
    ({"status": 400, "stream": "context too long"}, "context too long"),
    ({"stream": "data: [DONE]\n\n"}, "empty reply"),
    ({"stream": 'data: {"choices":[{"delta":{"content":"x"}}]}\n\n'}, "cut off"),
])
def test_errors_are_shown(tmp_path, kwargs, expected):
    body = chat(make_client(tmp_path, **kwargs)).text
    assert "system.error" in body and expected in body
    assert "message.completed" not in body


@pytest.mark.parametrize("headers,status", [
    ({}, 401),
    ({"X-Jarvis-Token": "wrong"}, 401),
    ({**AUTH, "Origin": "http://evil.example"}, 403),
    ({**AUTH, "Host": "evil.example:8000"}, 403),
    ({**AUTH, "Origin": "http://127.0.0.1:8000"}, 200),
])
def test_security(tmp_path, headers, status):
    assert make_client(tmp_path).get("/api/v1/health", headers=headers).status_code == status


def test_only_frontend_files_are_served(tmp_path):
    client = make_client(tmp_path)
    for path in ("/", "/app.js", "/styles.css"):
        assert client.get(path).status_code == 200
    for path in ("/.env", "/data/token", "/backend/main.py"):
        assert client.get(path).status_code == 404
