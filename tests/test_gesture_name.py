from types import SimpleNamespace

from backend.gestures import gesture_name


def hand(*up):
    """Fingers listed by tip number (8, 12, 16, 20) are raised."""
    points = [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(21)]
    for tip in up:
        points[tip] = SimpleNamespace(x=0.5, y=0.2, z=0.0)
    return points


def test_names():
    assert gesture_name([]) == "No hand"
    assert gesture_name([hand()]) == "Fist: Click"
    assert gesture_name([hand(8)]) == "Point: Move Cursor"
    assert gesture_name([hand(8, 12)]) == "Two Fingers: Scroll"
    assert gesture_name([hand(), hand()]) == "Two Hands: Clap to Close Window"
    assert gesture_name([hand(8, 12, 16)]) == "Three Fingers: Volume"
    assert gesture_name([hand(8, 16)]) == "No gesture"
