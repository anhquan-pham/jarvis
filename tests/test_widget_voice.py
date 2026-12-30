import os
import struct
import sys
import types
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
widget = pytest.importorskip("widget")  # needs requirements.txt
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
LOUD = struct.pack("<h", 12000) * 1600
QUIET = bytes(3200)


class MicError(Exception):
    pass


@pytest.fixture
def panel(monkeypatch):
    stream = MagicMock()
    sd = types.SimpleNamespace(PortAudioError=MicError, RawInputStream=lambda **kw: stream)
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(widget, "barge_level", lambda: 0.08)
    p = widget.Panel(1, "t")
    p.posted = []
    p.post = lambda path, *a: p.posted.append(path) or MagicMock()
    p.toggle_voice()
    yield p
    if p.audio:
        p.stop_voice()


def feed(p, chunk, times):
    for _ in range(times):
        p.heard_bytes.extend(chunk)
        p.voice_tick()


def test_sends_after_a_pause_and_not_on_silence(panel):
    feed(panel, QUIET, 100)
    assert panel.posted == [] and panel.phase == "listen"
    feed(panel, LOUD, 5)
    feed(panel, QUIET, widget.QUIET_TICKS)
    assert panel.posted == ["/voice/transcribe"] and panel.phase == "wait"


def test_talking_over_the_reply_stops_it(panel):
    panel.phase = "speak"
    feed(panel, QUIET, 5)
    assert panel.phase == "speak"
    feed(panel, LOUD, widget.BARGE_TICKS)
    assert panel.phase == "settle"
    feed(panel, QUIET, 7)
    assert panel.phase == "listen"


def test_noise_never_cancels_an_approval(panel):
    panel.phase, panel.approval = "wait", "1"
    feed(panel, LOUD, 20)
    assert panel.approval == "1" and panel.phase == "wait"


@pytest.mark.parametrize("said,expected", [("Yes.", (True,)), ("No", (False,)), ("I would not approve that", None)])
def test_only_whole_phrases_approve(panel, said, expected):
    panel.approval, decided = "1", []
    panel.isVisible = lambda: True
    panel.decide = lambda *a: decided.append(a)
    panel.answer_approval(said)
    assert decided == ([expected] if expected else [])


def test_voice_off_closes_the_microphone(panel):
    stream = panel.audio
    panel.toggle_voice()
    assert panel.audio is None and panel.phase == "off"
    stream.close.assert_called_once()


def test_logo_paints_in_every_state():
    logo = widget.Logo()
    for state in widget.SPEEDS:
        logo.state, logo.level = state, 0.7
        logo.tick()
        assert not logo.grab().isNull()


def test_wake_started_voice_switches_off_when_quiet(panel):
    panel.wake_started = True
    feed(panel, QUIET, widget.WAKE_QUIET_TICKS)
    assert panel.audio is None and panel.phase == "off"


def test_normal_voice_stays_on_when_quiet(panel):
    feed(panel, QUIET, widget.WAKE_QUIET_TICKS)
    assert panel.phase == "listen"


def test_asking_for_the_web_interface_opens_it_without_the_model(panel, monkeypatch):
    opened = []
    monkeypatch.setattr(widget, "open_web", lambda: opened.append(True) or True)
    panel.send("open the web interface")
    assert opened and "/chat" not in panel.posted and "Opening" in panel.log.toPlainText()


def show_card(p, age=5):
    p.handle("approval.required", {"id": "a1", "title": "Run", "detail": "dir", "task": True})
    p.card_shown -= age
    p.posted.clear()


def press_enter(widget_under_focus):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.keyClick(widget_under_focus, Qt.Key_Return)


def test_enter_approves_once(panel):
    show_card(panel)
    press_enter(panel.input)
    press_enter(panel.input)
    assert panel.posted.count("/approvals/a1") == 1


def test_enter_right_after_the_card_appears_is_ignored(panel):
    show_card(panel, age=0)
    press_enter(panel.input)
    assert "/approvals/a1" not in panel.posted


def test_enter_does_not_approve_while_typing_or_on_a_button(panel, monkeypatch):
    show_card(panel)
    monkeypatch.setattr(panel, "focusWidget", lambda: panel.reject_button)
    press_enter(panel)
    assert "/approvals/a1" not in panel.posted
    monkeypatch.setattr(panel, "focusWidget", lambda: panel.input)
    panel.input.setText("wait")
    press_enter(panel.input)
    assert "/approvals/a1" not in panel.posted


def test_enter_without_a_card_does_nothing(panel):
    panel.posted.clear()
    press_enter(panel.input)
    assert not panel.posted


def test_hey_jarvis_keeps_the_panel_closed(panel):
    panel.stop_voice()
    shown, states = [], []
    panel.needs_you.connect(lambda: shown.append(True))
    panel.state.connect(states.append)
    panel.wake_up()
    assert panel.audio and not shown and states[-1] == "listening"
    show_card(panel)
    assert shown


def test_the_logo_spins_faster_and_glows_while_listening():
    logo = widget.Logo()
    idle = logo.grab().toImage()
    logo.state = "listening"
    assert logo.speed() == widget.LOGO_LISTENING_SPEED > widget.SPEEDS["listening"]
    lit = logo.grab().toImage()
    assert lit.pixelColor(42, 8).lightness() > idle.pixelColor(42, 8).lightness()


def test_your_messages_sit_right_and_replies_left(panel):
    panel.send("hello")
    for text in ("\n\nHi", " there\n\n\n\nBye\n"):
        panel.handle("message.delta", {"text": text})
    panel.handle("message.completed", {})  # shows any text still waiting to be drawn
    mine, theirs = [label for _, label in panel.log.items]
    assert (mine.objectName(), mine.text()) == ("mine", "hello")
    assert (theirs.objectName(), theirs.text()) == ("theirs", "Hi there\n\nBye")
    panel.resize(500, 500)
    panel.show()
    app.processEvents()
    assert mine.geometry().right() > theirs.geometry().right() and theirs.x() < mine.x()


def test_reply_grows_in_one_bubble_without_jumping(panel):
    panel.resize(400, 320)
    panel.show()
    panel.send("hello")
    bar, bubbles, ends = panel.log.verticalScrollBar(), set(), []
    for number in range(40):
        panel.handle("message.delta", {"text": f"Line {number} of a long reply.\n"})
        panel.draw_pending()
        app.processEvents()
        bubbles.add(panel.log.items[-1][1])
        ends.append(bar.maximum())
    assert len(bubbles) == 1 and ends == sorted(ends) and bar.value() == bar.maximum()


def test_words_arriving_together_are_drawn_once(panel):
    panel.send("hello")
    for word in ("One", " two", " three"):
        panel.handle("message.delta", {"text": word})
    assert panel.log.items[-1][1].text() == "One"
    panel.redraw.timeout.emit()
    assert panel.log.items[-1][1].text() == "One two three"


def test_speech_starts_before_the_reply_ends(panel):
    panel.phase, panel.spoken_turn, panel.completed, panel.stream = "wait", True, False, object()
    panel.handle("message.delta", {"text": "This is the first full sentence. And the"})
    assert panel.posted == ["/voice/speak"]
    panel.handle("message.delta", {"text": " second one"})
    assert len(panel.posted) == 1
    panel.completed = True
    panel.handle("message.completed", {})
    assert len(panel.posted) == 2 and len(panel.queue) == 2
    panel.stream = None


def test_only_whole_sentences_and_code_blocks_are_read():
    assert widget.sentence_end("Short. ", False) == 0
    assert widget.sentence_end("Version 3.14 is what you have", False) == 0
    assert widget.sentence_end("Here is the code you wanted:\n```\nx = 1. \n", False) == 0
    assert widget.sentence_end("half", True) == 4


def test_the_widget_can_be_resized(panel, monkeypatch):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    monkeypatch.setattr(widget.QSettings, "setValue", lambda *a: None)
    logo = widget.Logo()
    before = logo.width()
    logo.wheelEvent(QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120),
                                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    assert logo.width() == min(before + 8, widget.LOGO_MAX)
    panel.resize(500, 600)
    assert (panel.width(), panel.height()) == (500, 600)
