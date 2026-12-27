from types import SimpleNamespace

from backend import gestures


def point(x, y):
    return SimpleNamespace(x=x, y=y, z=0.0)


def hand(up=(), y=0.7):
    """An upright hand with the wrist at height y; fingers in `up` (tip numbers) are raised."""
    points = [point(0.5, y) for _ in range(21)]
    for tip, x in ((8, 0.44), (12, 0.48), (16, 0.52), (20, 0.56)):
        points[tip - 3] = point(x, y - 0.2)
        points[tip - 2] = point(x, y - 0.3)
        points[tip] = point(x, y - 0.4 if tip in up else y - 0.22)
    return points


def down_hand():
    """The same hand turned upside down, index and middle pointing down."""
    return [point(p.x, 1.0 - p.y) for p in hand(up=(8, 12))]


class Keys:
    def __init__(self):
        self.pressed = []

    def __getattr__(self, name):
        return lambda *args: self.pressed.append((name, *args))


def engine(monkeypatch):
    volume, keys = [], Keys()
    monkeypatch.setattr(gestures, "press_steps", volume.append)
    return gestures.GestureEngine(keys, (1920, 1080)), keys, volume


THREE = (8, 12, 16)


def test_three_fingers_change_volume(monkeypatch):
    e, keys, volume = engine(monkeypatch)
    e.update([hand(THREE)], 0.0)
    e.update([hand(THREE)], 0.4)
    assert e.update([hand(THREE, y=0.66)], 0.5) == "Volume +2%"
    assert e.update([hand(THREE, y=0.76)], 0.6) == "Volume -6%"
    assert volume == [1, -3] and keys.pressed == []


def test_still_three_fingers_do_nothing(monkeypatch):
    e, keys, volume = engine(monkeypatch)
    for i in range(10):
        e.update([hand(THREE, y=0.7 + 0.005 * (i % 2))], i * 0.2)
    assert volume == [] and keys.pressed == []


def test_close_tab_fires_once_until_released(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    for i in range(50):
        e.update([down_hand()], i * 0.1)
    assert keys.pressed == [("hotkey", "ctrl", "w")]
    e.update([], 5.1)          # a flicker is not letting go
    e.update([down_hand()], 5.2)
    e.update([down_hand()], 7.0)
    assert len(keys.pressed) == 1
    e.update([], 8.0)
    e.update([down_hand()], 9.0)
    e.update([down_hand()], 10.1)
    assert len(keys.pressed) == 2


def test_short_hold_or_raised_fingers_do_not_close(monkeypatch):
    e, keys, _ = engine(monkeypatch)
    e.update([down_hand()], 0.0)
    e.update([down_hand()], 0.8)
    assert keys.pressed == []
    assert not gestures.two_down(hand(up=(8, 12)))
    assert not gestures.two_down(hand())
