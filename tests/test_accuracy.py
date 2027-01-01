"""The accuracy check, with a stand-in model."""
import asyncio

import accuracy
from backend import picker, tools
from backend.llm import LLMError


class Fake:
    cloud = False

    def __init__(self, *replies):
        self.replies = list(replies)

    async def stream(self, model, messages, schemas=None):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if reply:
            yield [{"id": "1", "type": "function", "function": {"name": reply, "arguments": "{}"}}]
        else:
            yield "96"


def test_every_expected_tool_exists():
    known = set(tools.TOOLS) | set(tools.FILE_TOOLS) | {accuracy.NONE}
    for message, right in accuracy.CASES:
        assert right <= known, message
        assert right - {accuracy.NONE} <= tools.allowed_tools(message, False), message


def test_score_asks_for_more_tools_and_retries_a_limit():
    cases = [("open Discord", {"open_app"}), ("what is 12 times 8?", {accuracy.NONE}),
             ("turn the volume down", {"volume"}), ("check my email", {"gmail_search"})]
    model = Fake(picker.MORE, "open_app", None, LLMError("Groq limit reached"), "open_url",
                 LLMError("offline"))
    results = asyncio.run(accuracy.run(model, "m", wait=0, cases=cases))
    assert [r["ok"] for r in results.values()] == [True, True, False, False]
    assert results["check my email"]["got"] is None


def test_runs_are_saved_and_compared(tmp_path):
    right = {"a": {"got": "volume", "ok": True}, "b": {"got": "volume", "ok": False}}
    wrong = {"a": {"got": "open_url", "ok": False}, "b": {"got": "volume", "ok": True}}
    assert accuracy.save_and_compare(tmp_path, "local", "m", right) == ["local (m): 1 of 2 right"]
    lines = accuracy.save_and_compare(tmp_path, "local", "m", wrong)
    assert "1 better, 1 worse" in lines[1]
    assert lines[2:] == ["  now wrong: a", "  now right: b"]
    offline = {"a": {"got": None, "ok": False, "error": "x"}}
    accuracy.save_and_compare(tmp_path, "local", "m", offline)
    assert len((tmp_path / "results.jsonl").read_text().splitlines()) == 2
