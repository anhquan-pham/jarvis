import asyncio
import json

import pytest

from backend import tools, workspace
from backend.approvals import Approvals


@pytest.fixture
def folder(tmp_path, monkeypatch):
    allowed = tmp_path / "work"
    allowed.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps([str(allowed)]))
    monkeypatch.setattr(workspace, "FOLDERS_FILE", config)
    return allowed


def call(name, after_search=False, after_private=False, **values):
    return tools.run(name, json.dumps(values), after_search, after_private)


def test_nothing_changes_until_executed(folder):
    action = call("write_file", path="a.py", content="print(1)\n")
    assert isinstance(action, workspace.Pending) and not (folder / "a.py").exists()
    assert tools.approve(action)[0] and (folder / "a.py").read_text() == "print(1)\n"


def test_edit_keeps_windows_line_endings(folder):
    (folder / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    action = call("edit_file", path="a.txt", old_text="two", new_text="2")
    assert "+2" in action.detail and tools.approve(action)[0]
    assert (folder / "a.txt").read_bytes() == b"one\r\n2\r\n"


def test_file_changed_while_waiting_is_not_overwritten(folder):
    (folder / "a.txt").write_text("old")
    action = call("write_file", path="a.txt", content="new")
    (folder / "a.txt").write_text("changed by user")
    assert not tools.approve(action)[0]
    assert (folder / "a.txt").read_text() == "changed by user"


@pytest.mark.parametrize("path", [
    "../secret.txt", "/etc/passwd", ".env", ".ENV.local", ".env.", ".git/config",
    "key.pem", "a.txt:hidden",
])
def test_blocked_paths(folder, path):
    assert call("write_file", path=path, content="x")[0] is False
    assert call("read_file", path=path)[0] is False


def test_link_out_of_folder_is_blocked(folder):
    (folder / "out").symlink_to(folder.parent)
    assert call("read_file", path="out/folders.json")[0] is False


def test_own_folder_and_no_folders_are_blocked(folder, monkeypatch):
    monkeypatch.setattr(workspace, "ROOT", folder)
    assert call("list_files")[0] is False
    monkeypatch.setattr(workspace, "FOLDERS_FILE", folder / "missing.json")
    assert "No folders" in call("list_files")[1]


def test_command_needs_approval_and_reports_output(folder):
    action = call("run_command", command="echo hi > made.txt; echo done")
    assert not (folder / "made.txt").exists()
    ok, output = tools.approve(action)
    assert ok and "done" in output and (folder / "made.txt").exists()


def test_command_timeout(folder, monkeypatch):
    monkeypatch.setattr(workspace, "COMMAND_TIMEOUT", 1)
    assert "Stopped" in tools.approve(call("run_command", command="sleep 20 | cat"))[1]


def test_hidden_characters_are_refused(folder):
    assert call("run_command", command="echo a\u202eb")[0] is False


def test_no_network_after_private_reads(folder):
    for name, values in [("web_search", {"query": "x"}), ("open_url", {"url": "a.com"})]:
        assert call(name, after_private=True, **values)[1].startswith("Blocked")


def test_approval_answers():
    async def scenario():
        approvals = Approvals(timeout=0.05)
        assert await approvals.wait(approvals.create()) == "expired"
        key = approvals.create()
        assert approvals.decide(key, False)
        assert not approvals.decide(key, True)  # only the first answer counts
        assert await approvals.wait(key) == "rejected"
        assert not approvals.decide(key, True)

    asyncio.run(scenario())
