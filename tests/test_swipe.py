import pytest

from backend import gestures, tools
from test_new_gestures import engine, hand, point

FIVE = (4, 8, 12, 16, 20)


def palm(x=0.5, y=0.7):
    points = [point(p.x + x - 0.5, p.y) for p in hand(up=(8, 12, 16, 20), y=y)]
    points[2], points[4] = point(x - 0.1, y - 0.1), point(x - 0.2, y - 0.2)  # thumb out
    return points


def sweep(e, xs, start=0.0):
    return [t for i, x in enumerate(xs) if (t := e.update([palm(x)], start + i * 0.1))]


@pytest.mark.parametrize("xs, way", [((0.3, 0.3, 0.3, 0.45, 0.6), "right"), ((0.7, 0.7, 0.7, 0.55, 0.4), "left")])
def test_swipe_moves_the_window(monkeypatch, xs, way):
    e, keys, _ = engine(monkeypatch)
    assert len(sweep(e, xs)) == 1
    assert keys.pressed == [("move_window", way)]


def test_return_stroke_waits_until_the_hand_is_released(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    sweep(e, (0.3, 0.3, 0.3, 0.6, 0.6, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.6))
    assert keys.pressed == [("move_window", "right")]
    e.update([], 2.0)
    sweep(e, (0.7, 0.7, 0.7, 0.4), start=3.0)
    assert keys.pressed[-1] == ("move_window", "left")


def test_slow_moves_and_entering_the_picture_do_nothing(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    sweep(e, [0.2 + i * 0.02 for i in range(30)])
    e.update([], 5.0)
    sweep(e, (0.1, 0.4, 0.4, 0.4), start=6.0)
    assert keys.pressed == []


def test_no_swipe_right_after_two_hands(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([palm(0.2), palm(0.8)], 0.0)
    sweep(e, (0.3, 0.3, 0.6), start=0.1)
    assert ("move_window", "right") not in keys.pressed


def test_keys_sent_to_windows():
    sent = []

    class User32:
        def keybd_event(self, key, scan, flags, extra):
            sent.append((key, flags))

    gestures.move_window("left", User32())
    assert sent == [(0x5B, 1), (0xA0, 0), (0x25, 1), (0x25, 3), (0xA0, 2), (0x5B, 3)]
    assert gestures.gesture_name([palm()]) == "Open Hand: Swipe to Control Window"


def test_open_jarvis_opens_its_own_page_only(monkeypatch):
    opened = []
    monkeypatch.setattr(tools.webbrowser, "open", lambda url: opened.append(url) or True)
    monkeypatch.setattr(tools, "load_settings", lambda: type("S", (), {"port": 8000, "token": "secret"}))
    worked, text = tools.run("open_jarvis", "{}", False)
    assert worked and "secret" not in text
    assert opened == ["http://127.0.0.1:8000/#token=secret"]


@pytest.mark.parametrize("ys, action", [((0.8, 0.8, 0.8, 0.6, 0.4), "maximize"), ((0.4, 0.4, 0.4, 0.6, 0.8), "minimize")])
def test_vertical_swipe(monkeypatch, ys, action):
    e, keys, _ = engine(monkeypatch)
    for i, y in enumerate(ys):
        e.update([palm(0.5, y)], i * 0.1)
    assert keys.pressed == [(action,)]


def test_diagonal_move_does_nothing(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    for i, step in enumerate((0, 0, 0, 0.15, 0.3)):
        e.update([palm(0.3 + step, 0.4 + step)], i * 0.1)
    assert keys.pressed == []
