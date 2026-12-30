import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import memory, tools
from backend.approvals import Approvals
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app


def sse(delta):
    return f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\ndata: [DONE]\n\n"


def suggest(*notes):
    return sse({"tool_calls": [
        {"index": i, "id": f"c{i}", "function": {"name": "suggest_note", "arguments": json.dumps({"note": n})}}
        for i, n in enumerate(notes)]})


def run_chat(tmp_path, replies, approved=None):
    """approved: True or False answers the card; None lets it expire."""
    seen = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        seen.append(json.loads(request.content))
        return httpx.Response(200, text=replies[min(len(seen), len(replies)) - 1])

    class Answering(Approvals):
        async def wait(self, key):
            if approved is not None:
                self.decide(key, approved)
            return await super().wait(key)

    llm = LMStudio("http://fake/v1", transport=httpx.MockTransport(handler))
    app = create_app(Settings(8000, "t", "", "", tmp_path), llm, Answering(timeout=0.05))
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    body = client.post("/api/v1/chat", json={"message": "my class is on Mondays"},
                       headers={"X-Jarvis-Token": "t"}).text
    return body, seen


def test_approved_note_is_saved(tmp_path):
    body, _ = run_chat(tmp_path, [suggest("Class is on Mondays"), sse({"content": "Good luck."})], True)
    assert "Save this note?" in body and "Good luck." in body
    assert memory.notes() == ["Class is on Mondays"]


@pytest.mark.parametrize("approved", [False, None])
def test_refused_note_is_not_saved_and_reply_continues(tmp_path, approved):
    body, _ = run_chat(tmp_path, [suggest("Class is on Mondays"), sse({"content": "Good luck."})], approved)
    assert memory.notes() == []
    assert "Good luck." in body and "message.completed" in body and "did not do this" not in body


def test_only_one_suggestion_per_message(tmp_path):
    body, _ = run_chat(tmp_path, [suggest("One", "Two"), sse({"content": "ok"})], True)
    assert body.count("approval.required") == 1 and memory.notes() == ["One"]


def test_saved_note_is_not_suggested_again(tmp_path):
    memory.configure(tmp_path / "jarvis.db")
    memory.remember("Class is on Mondays")
    body, _ = run_chat(tmp_path, [suggest("class is on mondays"), sse({"content": "ok"})], True)
    assert "approval.required" not in body


@pytest.mark.parametrize("flags", [(True, False), (False, True)])
def test_blocked_after_untrusted_content(tmp_path, flags):
    memory.configure(tmp_path / "jarvis.db")
    ok, message = tools.run("suggest_note", '{"note": "x"}', *flags)
    assert not ok and message.startswith("Blocked")


def test_hidden_characters_are_refused(tmp_path):
    memory.configure(tmp_path / "jarvis.db")
    assert tools.run("suggest_note", json.dumps({"note": "a\u202eb"}), False)[0] is False
