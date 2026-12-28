from types import SimpleNamespace

from backend import gestures


def hand(x, y=0.5):
    """An upright flat hand with its palm centred near x."""
    points = [SimpleNamespace(x=x, y=y - 0.1, z=0.0) for _ in range(21)]
    points[0] = SimpleNamespace(x=x, y=y + 0.1, z=0.0)
    return points


class Keys:
    def __init__(self):
        self.pressed = []

    def hotkey(self, *keys):
        self.pressed.append(keys)


def run(*frames):
    keys = Keys()
    engine = gestures.GestureEngine(keys, (1920, 1080))
    for now, hands in frames:
        engine.update(hands, now)
    return keys.pressed


APART = [hand(0.2), hand(0.8)]
TOGETHER = [hand(0.46), hand(0.54)]


def test_clap_closes_the_window_once():
    assert run((0.0, APART), (0.2, TOGETHER), (0.3, TOGETHER)) == [("alt", "f4")]


def test_slow_or_already_together_is_not_a_clap():
    assert run((0.0, APART), (2.0, TOGETHER)) == []
    assert run((0.0, TOGETHER), (0.2, TOGETHER)) == []


def test_stacked_hands_are_not_a_clap():
    assert run((0.0, APART), (0.2, [hand(0.5, 0.2), hand(0.5, 0.8)])) == []


class User32:
    def __init__(self, kind):
        self.kind, self.sent = kind, []

    def GetForegroundWindow(self):
        return 7

    def GetClassNameW(self, window, buffer, size):
        buffer.value = self.kind

    def PostMessageW(self, *message):
        self.sent.append(message)


def test_minimize_skips_the_desktop():
    window, desktop = User32("Chrome_WidgetWin_1"), User32("Progman")
    gestures.minimize_window(window)
    gestures.minimize_window(desktop)
    assert window.sent == [(7, 0x0112, 0xF020, 0)] and desktop.sent == []


def test_two_open_hands_held_still_do_nothing():
    assert run(*((i * 0.5, APART) for i in range(10))) == []


def test_maximize_sends_the_title_bar_command():
    window = User32("Chrome_WidgetWin_1")
    gestures.maximize_window(window)
    assert window.sent == [(7, 0x0112, 0xF030, 0)]
