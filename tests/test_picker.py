import pytest

from backend import picker, tools

ALL = set(tools.TOOLS) | set(tools.FILE_TOOLS)


def pick(message, earlier=()):
    return picker.pick(message, list(earlier), tools.allowed_tools(message, False))


@pytest.mark.parametrize("message, needed", [
    ("open discord", "open_app"),
    ("turn the volume down", "volume"),
    ("make it louder", "volume"),
    ("what's due this week?", "get_deadlines"),
    ("I finished lab 2", "mark_assignment"),
    ("remind me Friday at 3pm to call the bank", "add_reminder"),
    ("what do you remember about me? check your memory", "list_memory"),
    ("forget that note", "forget"),
    ("read main.py", "read_file"),
    ("run git status", "run_command"),
    ("close Discord", "close_app"),
    ("open LM Studio, go to the library and load a model", "app_click"),
    ("open my ChatGPT chat", "page_click"),
    ("open the web interface", "open_jarvis"),
    ("check my email", "gmail_search"),
    ("what's on my screen?", "see_screen"),
    ("use your browser to check the news", "browser_open"),
])
def test_needed_tool_is_shown(message, needed):
    assert needed in pick(message)


def test_list_is_shorter():
    assert len(pick("turn the volume down")) < len(tools.allowed_tools("turn the volume down", False)) / 2


def test_follow_up_keeps_earlier_tools():
    assert "app_click" in pick("yes, the second one", ["click load model in LM Studio"])


def test_unknown_message_shows_everything():
    assert pick("hmm, do the thing") == tools.allowed_tools("hmm, do the thing", False)


def test_never_shows_more_than_is_allowed():
    for message in ("click it", "read my file", "use your browser", "check my inbox"):
        assert pick(message) <= tools.allowed_tools(message, False)


def test_every_listed_name_is_a_real_tool():
    listed = picker.CORE | picker.GATED | {name for _, group in picker.GROUPS for name in group}
    assert listed == ALL


def test_more_tools_brings_back_the_full_list(tmp_path):
    from test_phase2 import run_chat, sse, tool_call

    _, seen = run_chat(tmp_path, [tool_call(picker.MORE, "{}"), sse({"content": "Done."})])
    first, second = ([t["function"]["name"] for t in body["tools"]] for body in seen)
    assert picker.MORE not in first  # "go" is not recognised, so nothing was hidden
    assert second == first


def test_hidden_tools_come_back_on_request(tmp_path, monkeypatch):
    from test_phase2 import run_chat, sse, tool_call

    monkeypatch.setattr(picker, "pick", lambda message, earlier, allowed: {"open_app"})
    _, seen = run_chat(tmp_path, [tool_call(picker.MORE, "{}"), sse({"content": "Done."})])
    first, second = ([t["function"]["name"] for t in body["tools"]] for body in seen)
    assert first == ["open_app", picker.MORE]
    assert "read_file" in second and len(second) > len(first)
