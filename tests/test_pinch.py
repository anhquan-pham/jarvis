from backend import gestures
from test_new_gestures import engine, hand, point


def pinching(x=0.5, apart=0.0):
    points = [point(p.x + x - 0.5, p.y) for p in hand()]
    points[8] = point(x - 0.06, 0.35)
    points[4] = point(x - 0.06, 0.35 + apart)
    return points


def test_pinch_grabs_drags_and_drops(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([pinching()], 0.0)
    assert keys.pressed == []
    e.update([pinching()], 0.3)
    e.update([pinching(0.6)], 0.4)
    e.update([], 0.5)  # a flicker does not drop
    e.update([pinching(0.6, 0.15)], 0.8)
    assert keys.pressed[0] == ("mouse_down",) and keys.pressed[-1] == ("mouse_up",)
    assert keys.pressed[1][0] == "drag" and keys.pressed[1][1] > 0 and keys.pressed[1][2] == 0
    assert len(keys.pressed) == 3


def test_brief_pinch_and_fist_do_not_grab(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([pinching()], 0.0)
    e.update([], 0.5)
    fist = hand()
    fist[8] = fist[4] = point(0.45, 0.6)
    assert not gestures.pinch(fist)
    assert keys.pressed == []
    assert gestures.gesture_name([pinching()]) == "Pinch: Click and Drag"


def test_release_drops(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([pinching()], 0.0)
    e.update([pinching()], 0.3)
    e.release()
    e.release()
    assert keys.pressed == [("mouse_down",), ("mouse_up",)]
