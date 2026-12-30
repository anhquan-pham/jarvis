import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import tools
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app

REPLY = 'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n'


def make(tmp_path, cloud=False):
    seen = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        seen.append(json.loads(request.content))
        return httpx.Response(200, text=REPLY)

    llm = LMStudio("http://fake/v1", "m", httpx.MockTransport(handler), name="Groq", api_key="k" if cloud else None)
    app = create_app(Settings(8000, "t", "", "", tmp_path), llm)
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    return client, seen


def system_prompt(client, seen):
    client.post("/api/v1/chat", json={"message": "hi"})
    return seen[-1]["messages"][0]["content"]


@pytest.mark.parametrize("cloud,allow,sent", [(False, False, True), (True, False, False), (True, True, True)])
def test_saved_and_sent_to_the_right_models(tmp_path, cloud, allow, sent):
    client, seen = make(tmp_path, cloud)
    client.post("/api/v1/instructions", json={"text": "Call me Sam {x}", "cloud": allow})
    assert client.get("/api/v1/instructions").json() == {"text": "Call me Sam {x}", "cloud": allow}
    assert ("Call me Sam {x}" in system_prompt(client, seen)) == sent


def test_protected_and_limited(tmp_path):
    client, _ = make(tmp_path)
    assert client.get("/api/v1/instructions", headers={"X-Jarvis-Token": "no"}).status_code == 401
    assert client.post("/api/v1/instructions", json={"text": "x" * 2001}).status_code == 422


def test_no_tool_can_change_them():
    assert not [name for name in [*tools.TOOLS, *tools.FILE_TOOLS] if "instruction" in name]
