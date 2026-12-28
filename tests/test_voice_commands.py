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


@pytest.mark.parametrize("said", ["Open the web interface.", "can you open my dashboard", "show the JARVIS web page", "open your web", "Jarvis, open its web interface"])
def test_web_interface_phrases(said):
    assert widget.web_command(said)


@pytest.mark.parametrize("said", ["open the widget", "open youtube", "how do I open a web page in Python"])
def test_other_requests_are_not_the_web_interface(said):
    assert not widget.web_command(said)
