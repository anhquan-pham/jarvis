import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend import assignments, briefing, deadlines, gmail, my_reminders
from backend.config import Settings
from backend.errors import ToolError
from backend.main import create_app
from backend.store import Store

NOW = datetime(2026, 1, 12, 8, 0).astimezone()


@pytest.mark.parametrize("message, yes", [
    ("good morning", True), ("Good morning, JARVIS.", True), ("Hey Jarvis good morning", True),
    ("good morning, open discord", False), ("how do I say good morning in French", False),
])
def test_only_the_whole_phrase(message, yes):
    assert briefing.wanted(message) is yes


@pytest.fixture
def sources(tmp_path, monkeypatch):
    assignments.configure(tmp_path / "jarvis.db")
    my_reminders.configure(tmp_path / "jarvis.db")
    monkeypatch.setattr(deadlines, "fetch", lambda: [
        (NOW + timedelta(hours=10), "Lab 1 - Due", "CPRG"),
        (NOW + timedelta(hours=2), "Lecture", "CPRG"),
        (NOW + timedelta(days=30), "Final - Due", "CPRG"),
    ])
    monkeypatch.setattr(my_reminders, "_waiting", lambda: [(1, "Call the bank", NOW + timedelta(days=1))])
    monkeypatch.setattr(gmail, "gmail_search", lambda query: json.dumps(
        [{"from": "Bob <bob@example.com>", "subject": "Lunch"}]))


def test_contents(sources):
    text = briefing.build(NOW)
    assert "Lab 1 (CPRG), today 6:00 PM" in text
    assert "Lecture" not in text and "Final" not in text
    assert "Call the bank, tomorrow 8:00 AM" in text
    assert "Bob: Lunch" in text


def test_one_failure_keeps_the_rest(sources, monkeypatch):
    def broken(query):
        raise ToolError("Gmail is not set up.")

    monkeypatch.setattr(gmail, "gmail_search", broken)
    text = briefing.build(NOW)
    assert "Email: Gmail is not set up." in text and "Call the bank" in text


def test_chat_shows_it_but_does_not_keep_it(tmp_path, monkeypatch):
    monkeypatch.setattr(briefing, "build", lambda: "secret subject")
    client = TestClient(create_app(Settings(8000, "t", "", "", tmp_path)), base_url="http://127.0.0.1:8000")
    chat = "a" * 32
    body = client.post("/api/v1/chat", json={"message": "good morning", "conversation_id": chat},
                       headers={"X-Jarvis-Token": "t"}).text
    assert "secret subject" in body and "message.completed" in body
    history = Store(tmp_path / "jarvis.db").history(chat)
    assert history[-1]["content"] == briefing.NOTE and "secret" not in str(history)
