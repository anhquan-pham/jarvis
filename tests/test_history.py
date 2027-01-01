"""The saved activity history."""
from backend import history
from backend.store import Store


def test_newest_first_with_status(tmp_path):
    store = Store(tmp_path / "jarvis.db")
    store.log_tool("c", "open_app", '{"name": "VS Code"}', True, "Opened.")
    store.log_tool("c", "run_command", '{"command": "dir"}', False, "Not done: the request was rejected.")
    store.log_tool("c", "open_path", '{"path": "Z:/x"}', False, "Not found.")
    items = history.describe(store.recent_tools())
    assert [(i["action"], i["target"], i["status"]) for i in items] == [
        ("Opened file or folder", "Z:/x", "failed"),
        ("Ran command", "dir", "not approved"),
        ("Opened app", "VS Code", "done"),
    ]
    assert len(store.recent_tools(2)) == 2


def test_private_text_is_not_shown():
    assert history.target('{"ref": 3, "text": "secret"}') == ""
    assert history.target('{"to": "a@b.ca", "body": "secret"}') == "a@b.ca"
    assert history.target('{"url": "https://u:pw@example.com/a?code=secret#t"}') == "example.com/a"


def test_cut_off_arguments_keep_the_path():
    assert history.target('{"path": "D:\\\\a.txt", "content": "long') == "D:\\a.txt"
    assert history.target("not json") == ""
