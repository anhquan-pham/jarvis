from backend import gestures
from test_new_gestures import engine, hand, point


def horned(x=0.5):
    return [point(p.x + x - 0.5, p.y) for p in hand(up=(8, 20))]


def names(keys):
    return [k[0] if len(k) == 1 else k for k in keys.pressed]


def test_horns_open_move_and_fist_chooses_without_clicking(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([horned()], 0.0)
    assert keys.pressed == []
    e.update([horned()], 0.6)
    e.update([horned(0.6)], 0.7)
    e.update([horned(0.5)], 0.8)
    for i in range(20):
        e.update([hand()], 0.9 + i * 0.1)
    assert names(keys) == ["switch_start", ("press", "right"), ("press", "left"), "switch_end"]


def test_lowering_the_hand_chooses(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([horned()], 0.0)
    e.update([horned()], 0.6)
    e.update([], 0.8)  # a flicker
    assert names(keys) == ["switch_start"]
    e.update([], 1.2)
    assert names(keys) == ["switch_start", "switch_end"]


def test_alt_is_let_go_when_the_camera_stops(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([horned()], 0.0)
    e.update([horned()], 0.6)
    e.release()
    e.release()
    assert names(keys) == ["switch_start", "switch_end"]
    assert gestures.gesture_name([horned()]) == "Horns: Switch Window"
