import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend import assignments, deadlines, tools
from backend.approvals import Approvals
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app


class School:
    def __init__(self):
        self.events, self.sent, self.fail = [], [], False

    def add(self, title, hours, course="CPRG 305"):
        when = datetime.now(timezone.utc) + timedelta(hours=hours)
        self.events.append((when.astimezone().replace(microsecond=0), title, course))

    def send(self, message):
        if self.fail:
            raise assignments.ToolError("Hermes could not send the message.")
        self.sent.append(message)


@pytest.fixture
def school(tmp_path, monkeypatch):
    school = School()
    assignments.configure(tmp_path / "jarvis.db")
    monkeypatch.setattr(deadlines, "fetch", lambda: sorted(school.events))
    monkeypatch.setattr(assignments, "send", school.send)
    return school


def test_reminds_once_within_six_hours(school):
    school.add("Lab 1 - Due", 5)
    school.add("Lab 2 - Due", 30)
    school.add("Lecture", 2)
    school.add("Lab 3 - Available", 2)
    assignments.sync()
    assert assignments.remind() == 1 and assignments.remind() == 0
    assert "Lab 1" in school.sent[0] and "Lab 2" not in school.sent[0] and "Lab 3" not in school.sent[0]
    assignments.sync()
    assert assignments.remind() == 0  # still once after the next calendar check


def test_done_is_not_reminded_or_listed(school):
    school.add("Lab 1 - Due", 5)
    school.add("Lab 2 - Due", 30)
    assert assignments.mark_assignment("lab 1").startswith("Marked done")
    assert assignments.remind() == 0 and not school.sent
    assert [r["title"] for r in json.loads(deadlines.get_deadlines("7"))] == ["Lab 2 - Due"]
    assert assignments.mark_assignment("lab 1", "no").startswith("Back on the list")
    assert assignments.remind() == 1


def test_asks_which_one_when_several_match(school):
    school.add("Lab 1 - Due", 5)
    school.add("Lab 2 - Due", 30)
    assert "Ask which one" in assignments.mark_assignment("lab")
    assert assignments.mark_assignment("essay") == "No assignment matches that."
    assert assignments.remind() == 1  # nothing was marked


def test_due_date_wins_over_closing_date(school):
    school.add("Quiz - Availability Ends", 3)
    school.add("Quiz - Due", 40)
    school.add("Survey - Availability Ends", 4)
    assignments.sync()
    assert assignments.remind() == 1 and "Survey" in school.sent[0] and "Quiz" not in school.sent[0]


def test_repeated_names_stay_separate(school):
    school.add("Quiz - Due", 5)
    school.add("Quiz - Due", 24 * 8)
    assert "Ask which one" in assignments.mark_assignment("quiz")
    later = max(school.events)[0]
    assert assignments.mark_assignment(f"quiz {later:%b} {later.day}").startswith("Marked done")
    assert len(json.loads(deadlines.get_deadlines("30"))) == 1
    assert assignments.remind() == 1  # the earlier one is still open


def test_done_also_hides_the_closing_entry(school):
    school.add("Lab 1 - Due", 5)
    school.add("Lab 1 - Availability Ends", 50)
    assignments.mark_assignment("lab 1")
    assert deadlines.get_deadlines("7").startswith("Nothing")


def test_a_failed_send_is_tried_again(school):
    school.add("Lab 1 - Due", 5)
    school.fail = True
    watcher = assignments.Watcher()
    watcher.check()
    assert "Hermes" in watcher.problem
    school.fail = False
    watcher.check()
    assert len(school.sent) == 1 and not watcher.problem


def test_a_removed_or_moved_deadline_is_not_reminded(school):
    school.add("Lab 1 - Due", 5)
    assignments.sync()
    school.events.clear()
    school.add("Lab 1 - Due", 48)
    assignments.sync()
    assert assignments.remind() == 0


def test_calendar_outage_still_sends_what_is_known(school, monkeypatch):
    school.add("Lab 1 - Due", 5)
    assignments.sync()

    def down():
        raise assignments.ToolError("The calendar could not be downloaded.")

    monkeypatch.setattr(deadlines, "fetch", down)
    watcher = assignments.Watcher()
    watcher.check()
    assert len(school.sent) == 1 and "calendar" in watcher.problem


def test_hermes_command_and_feed_text(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0 if len(calls) == 1 else 1, "", "no token")

    monkeypatch.setattr(assignments.subprocess, "run", run)
    monkeypatch.setattr(assignments.shutil, "which", lambda name: None)
    monkeypatch.setenv("HERMES_COMMAND", "wsl -e hermes")
    monkeypatch.setenv("REMINDER_TARGET", "")
    assignments.send('Essay MEDIA:/secret & "x"')
    assert calls[0][:5] == ["wsl", "-e", "hermes", "send", "--to"] and calls[0][5] == "discord"
    assert "MEDIA:" not in calls[0][6] and "&" not in calls[0][6] and '"' not in calls[0][6]
    with pytest.raises(assignments.ToolError, match="no token"):
        assignments.send("hello")


def test_web_results_cannot_change_assignments(school):
    school.add("Lab 1 - Due", 5)
    assert not tools.run("mark_assignment", '{"match": "lab 1"}', True)[0]
    assert not tools.run("test_reminder", "{}", True)[0]
    assert tools.run("mark_assignment", '{"match": "lab 1"}', False, True)[0]  # fine after listing


def test_only_the_real_app_starts_the_watcher(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(assignments.Watcher, "start", lambda self: started.append(True))
    for reminders, expected in ((False, 0), (True, 1)):
        app = create_app(Settings(8000, "t", "", "", tmp_path), LMStudio("http://fake/v1"),
                         Approvals(timeout=0.05), reminders=reminders)
        with TestClient(app, base_url="http://127.0.0.1:8000"):
            pass
        assert len(started) == expected
