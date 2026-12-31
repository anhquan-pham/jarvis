import pytest

from backend import routines, tools
from backend.errors import ToolError


@pytest.fixture
def opened(monkeypatch):
    done = []
    monkeypatch.setattr(tools, "open_url", lambda url: done.append(url) or f"Opened {url}")
    monkeypatch.setattr(tools, "open_app", lambda name: done.append(name) or f"Started {name}")
    monkeypatch.delenv("D2L_URL", raising=False)
    monkeypatch.setenv("D2L_CALENDAR_URL", "webcal://learn.example.com/d2l/feed.ics?token=secret")
    return done


@pytest.mark.parametrize("said", ["study mode", "Hey Jarvis, start study mode.", "turn on study mode please"])
def test_opens_d2l_and_vs_code(said, opened):
    reply = routines.answer(said)
    assert opened == ["https://learn.example.com", "vs code"] and "secret" not in reply


@pytest.mark.parametrize("said", ["what is study mode", "study mode ideas for exams"])
def test_other_messages_are_left_alone(said, opened):
    assert routines.answer(said) is None and opened == []


def test_own_address_wins(opened, monkeypatch):
    monkeypatch.setenv("D2L_URL", "https://d2l.example.com/home")
    routines.answer("study mode")
    assert opened[0] == "https://d2l.example.com/home"


def test_vs_code_still_opens_without_d2l(opened, monkeypatch):
    monkeypatch.setenv("D2L_CALENDAR_URL", "")
    assert "D2L_URL" in routines.answer("study mode") and opened == ["vs code"]
