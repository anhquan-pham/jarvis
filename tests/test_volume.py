import math
from types import SimpleNamespace

import pytest

from backend import gestures, volume


def claw(turn=0.0, bend=60.0):
    """A made-up hand. bend=0 is a flat open hand."""
    wrist = (0.0, 0.0, 0.0)
    points = [wrist] * 21

    def at(start, degrees, length, depth=0.0):
        a, d = math.radians(degrees + turn), math.radians(depth)
        return (start[0] + length * math.cos(d) * math.sin(a),
                start[1] - length * math.cos(d) * math.cos(a),
                start[2] - length * math.sin(d))

    for first, spread in ((5, -30), (9, -10), (13, 10), (17, 30)):
        points[first] = at(wrist, spread, 0.2)
        points[first + 1] = at(points[first], spread, 0.1)
        points[first + 3] = at(points[first + 1], spread, 0.08, bend)
    points[4] = at(wrist, -70, 0.22)
    return [SimpleNamespace(x=0.5 + x / volume.ASPECT, y=0.7 + y, z=z / volume.ASPECT)
            for x, y, z in points]


def test_only_a_claw_counts():
    assert volume.is_claw(claw())
    assert not volume.is_claw(claw(bend=0))    # open hand
    assert not volume.is_claw(claw(bend=150))  # fist


def test_knob_steps_every_15_degrees():
    knob = volume.ClawKnob()
    assert knob.update([claw()], 0.0) == (True, 0)
    assert knob.update([claw()], 0.6) == (True, 0)    # start angle taken
    assert knob.update([claw(10)], 0.7) == (True, 0)
    assert knob.update([claw(16)], 0.8) == (True, 1)
    assert knob.update([claw(14)], 0.9) == (True, 0)  # no flicker
    assert knob.update([claw(46)], 1.0) == (True, 2)
    assert knob.update([claw(-16)], 1.1) == (True, -4)
    assert knob.update([], 2.0) == (False, 0)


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


def test_claw_drives_the_gesture_engine(monkeypatch):
    pressed = []
    monkeypatch.setattr(gestures, "press_steps", pressed.append)
    engine = gestures.GestureEngine(None, (1920, 1080))
    engine.update([claw()], 0.0)
    engine.update([claw()], 0.6)
    assert engine.update([claw(16)], 0.7) == "Volume +2%" and pressed == [1]
