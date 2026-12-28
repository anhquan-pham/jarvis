from backend import gestures
from test_new_gestures import engine, point


def side(sign, shift=0.0):
    """One hand of the diamond; sign -1 is the left hand, +1 the right."""
    def at(x, y):
        return point(0.5 + sign * (x + shift), y)

    points = [at(0.14, 0.7) for _ in range(21)]
    points[0], points[9] = at(0.15, 0.8), at(0.13, 0.6)
    points[4], points[8] = at(0.01, 0.7), at(0.01, 0.4)
    for tip in (12, 16, 20):
        points[tip - 2], points[tip] = at(0.14, 0.5), at(0.14, 0.4)
    return points


def pose(shift=0.0):
    return [side(-1, shift), side(1, shift)]


def test_diamond_then_apart_is_fullscreen_once(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    for i, shift in enumerate((0, 0, 0.05, 0.15, 0.25, 0.3)):
        e.update(pose(shift), i * 0.1)
    assert keys.pressed == [("fullscreen",)]
    assert gestures.gesture_name(pose()) == "Diamond: Pull Apart for Full Screen"


def test_still_diamond_or_apart_without_it_does_nothing(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    for i in range(10):
        e.update(pose(), i * 0.1)
    e.update(pose(0.3), 5.0)
    assert keys.pressed == []


def test_f_is_pressed_on_youtube_only():
    def user32(title):
        class User32:
            def GetForegroundWindow(self):
                return 7

            def GetWindowTextW(self, window, buffer, size):
                buffer.value = title
        return User32()

    pressed = []
    gestures.youtube_fullscreen(pressed.append, user32("Song - YouTube - Google Chrome"))
    gestures.youtube_fullscreen(pressed.append, user32("Notes - Notepad"))
    assert pressed == ["f"]
