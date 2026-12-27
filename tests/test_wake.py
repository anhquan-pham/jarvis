import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend import wake
from backend.approvals import Approvals
from backend.config import Settings
from backend.llm import LMStudio
from backend.main import create_app


def fake_setup(levels, closed=None):
    """A microphone that hears the given scores, then silence."""
    levels = list(levels)

    def read():
        time.sleep(0.01)
        return None

    def score(sound):
        return levels.pop(0) if levels else 0.0

    return lambda: (read, score, lambda: closed is not None and closed.append(True))


def listener(tmp_path, levels=(), opened=None, closed=None):
    return wake.Listener(tmp_path, "http://jarvis/#token=t", fake_setup(levels, closed),
                         (opened if opened is not None else []).append)


def test_hearing_the_words_wakes_one_page_once(tmp_path):
    mic = listener(tmp_path, [0.1, 0.9, 0.9])
    mic.start()
    try:
        assert mic.wait(2)
        assert mic.claim() and not mic.claim()
        assert not mic.wait(0.1)  # the second loud block is inside the cooldown
    finally:
        mic.stop()


def test_quiet_sound_does_not_wake(tmp_path):
    mic = listener(tmp_path, [0.2, 0.49])
    mic.start()
    try:
        assert not mic.wait(0.2)
    finally:
        mic.stop()


def test_opens_the_page_only_when_nobody_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(wake, "PAGE_GRACE", 0.2)
    opened = []
    mic = listener(tmp_path, [0.9], opened)
    mic.start()
    try:
        time.sleep(0.5)
        assert opened == ["http://jarvis/#token=t"]
        assert mic.claim()  # the new page can still take it
    finally:
        mic.stop()
    opened.clear()
    mic = listener(tmp_path, [0.9], opened)
    mic.start()
    try:
        assert mic.wait(2) and mic.claim()
        time.sleep(0.5)
        assert opened == []
    finally:
        mic.stop()


def test_switch_is_remembered_and_stop_closes_the_microphone(tmp_path):
    closed = []
    mic = listener(tmp_path, closed=closed)
    mic.set(True)
    assert mic.on and mic.enabled
    mic.stop()  # shutting JARVIS down keeps the choice
    assert mic.enabled and closed
    mic.set(False)
    assert not mic.enabled and not mic.on


def test_stop_releases_a_waiting_page(tmp_path):
    mic = listener(tmp_path)
    mic.start()
    result = []
    waiter = threading.Thread(target=lambda: result.append(mic.wait(5)))
    waiter.start()
    time.sleep(0.1)
    mic.stop()
    waiter.join(1)
    assert result == [False]


def test_a_microphone_problem_is_reported(tmp_path):
    def broken():
        raise wake.ToolError("Could not open the microphone: none")

    mic = wake.Listener(tmp_path, "u", broken)
    with pytest.raises(wake.ToolError):
        mic.set(True)
    assert not mic.enabled and "microphone" in mic.status()["error"]


def test_endpoints_need_the_token_and_start_again_after_a_restart(tmp_path):
    def app(mic):
        return create_app(Settings(8000, "t", "", "", tmp_path), LMStudio("http://fake/v1"),
                          Approvals(timeout=0.05), listener=mic)

    mic = listener(tmp_path, [0.9])
    client = TestClient(app(mic), base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    assert client.get("/api/v1/wake", headers={"X-Jarvis-Token": "no"}).status_code == 401
    assert client.get("/api/v1/wake").json() == {"on": False, "error": None}
    assert client.post("/api/v1/wake", json={"on": True}).json()["on"]
    assert client.get("/api/v1/wake/wait").json()["woke"]
    assert client.post("/api/v1/wake/claim").json() == {"ok": True}
    mic.stop()

    again = listener(tmp_path)
    with TestClient(app(again), base_url="http://127.0.0.1:8000"):
        for _ in range(100):
            if again.on:
                break
            time.sleep(0.02)
        assert again.on
    assert not again.on and again.enabled
