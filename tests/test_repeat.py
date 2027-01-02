import json

import httpx
from fastapi.testclient import TestClient

from backend import tools
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app, saved_call
from backend.store import Store


def call(arguments='{"name": "vscode"}'):
    return {"id": "call_0", "type": "function", "function": {"name": "open_app", "arguments": arguments}}


def test_past_actions_come_back_as_tool_calls(tmp_path):
    store = Store(tmp_path / "db")
    for _ in range(2):
        store.add("c", "user", "open vscode")
        store.add("c", "assistant", "Opened.", [(call(), True)])
    history = store.history("c")
    assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"] * 2
    ids = [m["tool_call_id"] for m in history if m["role"] == "tool"]
    assert len(set(ids)) == 2 and history[1]["tool_calls"][0]["id"] == ids[0]


def test_replies_without_actions_and_old_databases_still_work(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "db")
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL, "
               "role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
    db.execute("INSERT INTO messages (conversation_id, role, content) VALUES ('c', 'user', 'hi')")
    db.commit()
    db.close()
    assert Store(tmp_path / "db").history("c") == [{"role": "user", "content": "hi"}]


def test_long_or_broken_arguments_are_dropped():
    assert saved_call(call("x" * 2000))["function"]["arguments"] == "{}"
    assert saved_call(call("{bad"))["function"]["arguments"] == "{}"
    assert saved_call(call()) == call()


def test_a_repeated_request_shows_the_model_what_really_ran(tmp_path, monkeypatch):
    sent, ran = [], []
    monkeypatch.setattr(tools, "run", lambda name, *args: (ran.append(name), (True, "Opened."))[1])

    def reply(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        messages = json.loads(request.content)["messages"]
        sent.append(messages)
        delta = ({"content": "Done."} if messages[-1]["role"] == "tool"
                 else {"tool_calls": [{"index": 0, **call()}]})
        line = json.dumps({"choices": [{"delta": delta}]})
        return httpx.Response(200, text=f"data: {line}\n\ndata: [DONE]\n\n")

    app = create_app(Settings(8000, "t", "", "", tmp_path),
                     LMStudio("http://fake/v1", transport=httpx.MockTransport(reply)))
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    for _ in range(2):
        assert "message.completed" in client.post(
            "/api/v1/chat", json={"message": "open vscode", "conversation_id": "a" * 32}).text
    assert ran == ["open_app", "open_app"]
    assert [m["role"] for m in sent[2]] == ["system", "user", "assistant", "tool", "assistant", "user"]
