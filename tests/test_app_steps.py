from types import SimpleNamespace

import pytest

from backend import appcontrol, main
from backend.errors import ToolError


def test_old_app_views_are_dropped():
    messages = [{"role": "user", "content": "Window: not a view"},
                {"role": "tool", "content": "Window: Explorer\n[1] Button"},
                {"role": "tool", "content": "Started lm studio"}]
    main.drop_old_views(messages)
    assert [m["content"] for m in messages] == ["Window: not a view", main.OLD_VIEW, "Started lm studio"]


def test_only_safe_keys(monkeypatch):
    monkeypatch.setattr(appcontrol, "_check_ready", lambda: None)
    for key in ("enter", "delete", "^a"):
        with pytest.raises(ToolError):
            appcontrol.app_keys(key)


@pytest.mark.parametrize("process,double", [("explorer.exe", True), ("LM Studio.exe", False)])
def test_explorer_items_open_with_a_double_click(monkeypatch, process, double):
    done = []
    element = SimpleNamespace(element_info=SimpleNamespace(control_type="ListItem"),
                              click_input=lambda **kw: done.append(kw), invoke=lambda: done.append("invoke"))
    monkeypatch.setattr(appcontrol, "_check_ready", lambda: None)
    monkeypatch.setattr(appcontrol, "_current", {"process": process})
    monkeypatch.setattr(appcontrol, "_prepare", lambda ref, verb, extra, act, **kw: act(element))
    appcontrol.app_click("1")
    assert done == ([{"double": True}] if double else ["invoke"])
