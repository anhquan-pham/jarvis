from backend import gestures
from test_new_gestures import engine, point


def fist(thumb=(0.47, 0.42)):
    """An upright closed fist, wrist at the bottom; `thumb` is the thumb tip."""
    points = [point(0.5, 0.7) for _ in range(21)]
    for tip, x in ((8, 0.46), (12, 0.50), (16, 0.54), (20, 0.58)):
        points[tip - 3], points[tip - 2], points[tip] = point(x, 0.56), point(x, 0.52), point(x, 0.6)
    points[2], points[4] = point(0.46, 0.55), point(*thumb)
    return points


def run(e, hand, start, seconds):
    return [t for i in range(int(seconds * 10)) if (t := e.update([hand], start + i * 0.1))]


def test_held_thumbs_up_toggles_once_until_released(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    assert run(e, fist(), 0.0, 5) == ["Thumbs Up: Play / Pause"]
    assert keys.pressed == [("press", "playpause")]
    e.update([], 6.0)
    run(e, fist(), 7.0, 2)
    assert keys.pressed == [("press", "playpause")] * 2


def test_short_thumbs_up_does_nothing(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    run(e, fist(), 0.0, 0.8)
    assert keys.pressed == []


def test_sideways_thumb_and_fist_are_not_thumbs_up():
    assert gestures.gesture_name([fist()]) == "Thumbs Up: Play / Pause"
    assert not gestures.thumbs_up(fist((0.62, 0.53)))
    assert not gestures.thumbs_up(fist((0.47, 0.55)))
