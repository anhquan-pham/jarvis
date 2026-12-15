from fastapi.testclient import TestClient

from backend import voice
from backend.config import Settings
from backend.main import create_app


def client(tmp_path):
    app = create_app(Settings(8000, "t", "http://x", "", tmp_path))
    return TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})


def test_transcribe_and_speak(tmp_path, monkeypatch):
    async def fake_speak(text):
        return b"mp3"

    monkeypatch.setattr(voice, "transcribe", lambda audio: f"{len(audio)} bytes")
    monkeypatch.setattr(voice, "speak", fake_speak)
    c = client(tmp_path)
    assert c.post("/api/v1/voice/transcribe", content=b"abc").json() == {"text": "3 bytes"}
    assert c.post("/api/v1/voice/speak", json={"text": "hi"}).content == b"mp3"


def test_voice_is_protected_and_limited(tmp_path):
    c = client(tmp_path)
    assert c.post("/api/v1/voice/transcribe", content=b"x", headers={"X-Jarvis-Token": "no"}).status_code == 401
    assert c.post("/api/v1/voice/transcribe", content=b"x" * 5_000_001).status_code == 413


def test_errors_are_readable(tmp_path, monkeypatch):
    def broken(audio):
        raise voice.VoiceError("Voice is not installed.")

    monkeypatch.setattr(voice, "transcribe", broken)
    response = client(tmp_path).post("/api/v1/voice/transcribe", content=b"x")
    assert response.status_code == 503 and "not installed" in response.json()["error"]


def test_speakable_text():
    text = voice.speakable("**Done.** See https://a.com/x\n```py\nprint(1)\n```")
    assert text == "Done. See a link The code is on screen."
