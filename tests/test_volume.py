import pytest

from backend import volume


def test_commands(monkeypatch):
    pressed = []
    monkeypatch.setattr(volume, "_press", lambda key, times=1: pressed.append((key, times)))
    assert volume.control("set", "30%") == "Volume set to 30%."
    assert pressed == [(volume.DOWN, 50), (volume.UP, 15)]
    pressed.clear()
    volume.control("down")
    assert pressed == [(volume.DOWN, 5)]
    with pytest.raises(volume.ToolError):
        volume.control("up", "loud")
