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


def test_clap_minimizes_once():
    assert run((0.0, APART), (0.2, TOGETHER), (0.3, TOGETHER)) == [("win", "down")]


def test_slow_or_already_together_is_not_a_clap():
    assert run((0.0, APART), (2.0, TOGETHER)) == []
    assert run((0.0, TOGETHER), (0.2, TOGETHER)) == []


def test_stacked_hands_are_not_a_clap():
    assert run((0.0, APART), (0.2, [hand(0.5, 0.2), hand(0.5, 0.8)])) == []
