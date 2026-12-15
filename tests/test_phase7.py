from pathlib import Path

from fastapi.testclient import TestClient

import autostart
from backend import telemetry
from backend.config import Settings
from backend.main import create_app


def test_telemetry_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry.shutil, "which", lambda name: None)
    app = create_app(Settings(8000, "t", "http://x", "", tmp_path))
    client = TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Jarvis-Token": "t"})
    data = client.get("/api/v1/system/telemetry").json()
    assert 0 <= data["cpu"] <= 100 and 0 <= data["ram"] <= 100 and data["gpu"] is None


def test_gpu_output_is_read(monkeypatch):
    monkeypatch.setattr(telemetry.shutil, "which", lambda name: "nvidia-smi")
    monkeypatch.setattr(telemetry.subprocess, "run",
                        lambda *a, **k: type("R", (), {"stdout": "37, 2048, 8192\n"})())
    assert telemetry.gpu() == (37, 25)


def test_startup_script_quotes_paths_with_spaces():
    text = autostart.script(Path("C:/My Files/jarvis"))
    assert '""C:/My Files/jarvis' in text.replace("\\", "/") and ", 0, False" in text
