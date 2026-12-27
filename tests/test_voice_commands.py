import re
from pathlib import Path

import pytest

widget = pytest.importorskip("widget")  # needs requirements-widget.txt


@pytest.mark.parametrize("said", ["stop", "Stop.", "Stop listening", "Jarvis, stop", "stop voice mode"])
def test_stop_phrases(said):
    assert widget.is_stop(said)


@pytest.mark.parametrize("said", ["stop the camera", "how do I stop a service", "don't stop", "bus stop"])
def test_other_uses_of_stop_are_sent_as_usual(said):
    assert not widget.is_stop(said)


def test_camera_phrases():
    assert widget.camera_command("Turn on my camera.") is True
    assert widget.camera_command("can you close the camera please") is False
    assert widget.camera_command("why is my camera blurry") is None
