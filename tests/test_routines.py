import pytest

from backend import routines
from test_phase1 import chat, make_client


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    ran = []
    monkeypatch.setattr(routines, "os", type("Os", (), {"name": "nt"}))
    monkeypatch.setattr(routines.subprocess, "run", lambda args, **kw: ran.append(args))
    yield ran
    routines.cancel()


@pytest.mark.parametrize("said", ["Good night.", "goodnight Jarvis", "Hey Jarvis, good night"])
def test_good_night_starts_the_countdown(said, windows):
    assert "2 minutes" in routines.answer(said)
    assert routines._timer.interval == 120 and windows == []


@pytest.mark.parametrize("said", ["how do I say good night in French", "good night light ideas", "cancel shutdown"])
def test_other_messages_are_left_alone(said):
    assert routines.answer(said) is None and routines._timer is None


def test_cancel(windows):
    routines.answer("goodnight")
    timer = routines._timer
    assert routines.answer("Cancel the shutdown.") == "Shutdown cancelled."
    assert timer.finished.is_set() and windows == []


def test_shutdown_never_forces_apps_closed(windows):
    routines._shut_down()
    assert windows == [["shutdown", "/s", "/t", "0"]]


def test_chat_replies_without_the_model(tmp_path):
    client = make_client(tmp_path, offline=True)
    reply = chat(client, message="good night").text
    assert "turn off in 2 minutes" in reply and "message.completed" in reply
    client.app.state.stop_all()  # the kill switch
    assert routines._timer is None
