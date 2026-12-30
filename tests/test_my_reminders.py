import json
from datetime import datetime, timedelta

import pytest

from backend import assignments, my_reminders, tools
from backend.errors import ToolError


@pytest.fixture(autouse=True)
def db(tmp_path):
    my_reminders.configure(tmp_path / "jarvis.db")


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(assignments, "send", messages.append)
    return messages


def at(**offset):
    return f"{datetime.now() + timedelta(**offset):%Y-%m-%d %H:%M}"


def test_sent_once_when_due(sent):
    my_reminders.add_reminder("call the bank", at(hours=1))
    assert my_reminders.send_due() == 0
    later = datetime.now().astimezone() + timedelta(hours=1)
    assert my_reminders.send_due(later) == 1 and my_reminders.send_due(later) == 0
    assert sent == ["JARVIS reminder: call the bank"]


def test_late_one_says_when_it_was_set(sent):
    my_reminders.add_reminder("orientation", at(hours=1))
    my_reminders.send_due(datetime.now().astimezone() + timedelta(days=1))
    assert "was set for" in sent[0]


def test_failed_send_is_tried_again(monkeypatch):
    def broken(message):
        raise ToolError("Hermes was not found.")

    monkeypatch.setattr(assignments, "send", broken)
    my_reminders.add_reminder("x", at(hours=1))
    with pytest.raises(ToolError):
        my_reminders.send_due(datetime.now().astimezone() + timedelta(hours=2))
    assert "x" in my_reminders.list_reminders()


@pytest.mark.parametrize("when", ["2000-01-01 10:00", "Friday at 3", ""])
def test_bad_times_are_refused(when):
    assert tools.run("add_reminder", json.dumps({"message": "x", "when": when}), False)[0] is False


def test_list_and_cancel():
    my_reminders.add_reminder("call the bank", at(days=1))
    my_reminders.add_reminder("call mom", at(days=2))
    assert "More than one" in my_reminders.cancel_reminder("call")
    assert my_reminders.cancel_reminder("bank").startswith("Cancelled")
    assert "bank" not in my_reminders.list_reminders()


def test_web_and_email_text_cannot_set_reminders():
    ok, message = tools.run("add_reminder", json.dumps({"message": "x", "when": at(days=1)}), True)
    assert not ok and message.startswith("Blocked")


def test_clock_only_for_reminder_talk():
    assert my_reminders.time_note(["open youtube"]) == ""
    assert "local time" in my_reminders.time_note(["Remind me tomorrow", "at 3"])
