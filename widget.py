"""J.A.R.V.I.S desktop widget: a floating logo that opens a small chat.

    python widget.py             show the widget (starts the backend if needed)
    python widget.py shortcut    put a JARVIS shortcut on the Windows desktop

It talks to the same backend as the web page, so approvals and safety rules are the same.
"""
import array
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from PySide6.QtCore import (QByteArray, QLockFile, QPoint, QRectF, QSettings, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPen, QRadialGradient
from PySide6.QtMultimedia import QAudioFormat, QAudioOutput, QMediaPlayer

try:
    from PySide6.QtMultimedia import QAudioBufferOutput  # Qt 6.8+: lets the logo blink with the voice
except ImportError:
    QAudioBufferOutput = None
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPlainTextEdit, QPushButton, QScrollArea,
                               QSizeGrip, QVBoxLayout, QWidget)

from backend.config import ROOT, load_settings

CYAN = QColor("#58eaff")
STYLE = """
QWidget { font-family:"Rajdhani","Segoe UI"; font-size:15px; font-weight:500; }
QScrollArea, QWidget#messages { background:transparent; border:none; }
QScrollBar:vertical { background:transparent; width:6px; margin:0; }
QScrollBar::handle:vertical { background:#1d5f78; border-radius:3px; min-height:24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QLabel#mine { background:rgba(73,154,177,0.30); color:#d9fbff; border:1px solid #3a8ea6;
    border-radius:12px; padding:6px 10px; }
QLabel#theirs { background:rgba(22,109,135,0.20); color:#c0e9f0; border:1px solid #1d5f78;
    border-radius:12px; padding:6px 10px; }
QFrame#panel { background:qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #05203a, stop:1 #010a15);
    border:1px solid #3fc4e6; border-radius:16px; }
QLabel { color:#c9f8ff; }
QLabel#title { font-family:"Orbitron","Segoe UI"; font-size:13px; font-weight:600; letter-spacing:4px; color:#8df5ff; }
QLabel#status { font-family:"Orbitron","Segoe UI"; font-size:10px; letter-spacing:2px; color:#5fb8cf; }
QPlainTextEdit, QLineEdit, QComboBox { background:rgba(1,8,18,0.75); color:#d9fbff; border:1px solid #1d5f78;
    border-radius:8px; padding:6px; selection-background-color:#1b7f9c; }
QLineEdit:focus { border:1px solid #58eaff; }
QPushButton { background:rgba(11,67,89,0.55); color:#9ceeff; border:1px solid #2a86a0; border-radius:8px;
    padding:6px 10px; }
QPushButton:hover { border:1px solid #58eaff; background:rgba(24,144,177,0.45); }
QPushButton:disabled { color:#4c8ca3; }
"""
# An Enter pressed just as the approval card appears was meant for something else.
ENTER_DELAY = 0.8
# Voice mode limits. A tick is 100 ms.
QUIET_TICKS, MAX_TICKS, PREROLL_TICKS = 8, 300, 5
# The floating logo can be resized with the mouse wheel.
LOGO_SIZE, LOGO_MIN, LOGO_MAX = 84, 56, 200
PANEL_SIZE = (380, 460)
REDRAW_MS = 60  # how often a reply that is still arriving is redrawn
# Talking over JARVIS stops it: this many loud ticks out of the last few.
BARGE_TICKS, BARGE_WINDOW = 3, 8
# Voice started by "Hey Jarvis" switches itself off after this much quiet.
WAKE_QUIET_TICKS = 160
# The speakers reach the microphone too. A higher level is harder to set off by accident.
BARGE_LEVELS = {"Low (noisy speakers)": 0.15, "Medium": 0.08, "High (quiet speakers)": 0.04}
APPROVE_WORDS = {"approve", "approved", "i approve", "approve it", "yes", "yes please", "yeah", "yep"}
REJECT_WORDS = {"reject", "rejected", "cancel", "no", "no thanks", "nope"}
TASK_WORDS = {"approve task", "approve the task", "approve for this task", "approve all",
              "yes for this task", "allow this task"}


def plain(text: str) -> str:
    return " ".join(re.sub("[^a-z ]", " ", text.lower()).split())


def is_stop(text: str) -> bool:
    return bool(re.fullmatch(r"(?:(?:hey )?jarvis )?stop(?: listening| talking| voice| voice mode)?(?: jarvis| please)?",
                             plain(text)))


def camera_command(text: str) -> bool | None:
    """True or False for "turn on the camera" and "turn off the camera", otherwise None."""
    found = re.fullmatch(r"(?:please |hey |jarvis |can you |could you )*"
                         r"(turn on|turn off|switch on|switch off|open|close|start|stop|enable|disable|activate|deactivate)"
                         r"(?: the| my| your)? (?:camera|webcam)(?: please)?", plain(text))
    return found[1] in ("turn on", "switch on", "open", "start", "enable", "activate") if found else None


def web_command(text: str) -> bool:
    """"open the web interface" and close variations."""
    return bool(re.fullmatch(r"(?:please |hey |jarvis |can you |could you )*(?:open|show|launch|start)"
                             r"(?: up)?(?: the| my| your| its)?(?: own)?(?: jarvis)? "
                             r"(?:web(?: ?(?:interface|page|app|ui))?|interface|dashboard)"
                             r"(?: please)?", plain(text)))


def open_web() -> bool:
    import webbrowser

    s = load_settings()
    return webbrowser.open(f"http://127.0.0.1:{s.port}/#token={s.token}")


def parse_events(buffer: bytes) -> tuple[list[tuple[str, dict]], bytes]:
    """Split the server's event stream into (name, data) pairs and the unfinished rest."""
    *blocks, rest = buffer.split(b"\n\n")
    events = []
    for block in blocks:
        lines = dict(line.split(": ", 1) for line in block.decode("utf-8").split("\n") if ": " in line)
        if "event" in lines and "data" in lines:
            events.append((lines["event"], json.loads(lines["data"])))
    return events, rest


def to_wav(pcm: bytes, rate: int, channels: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return out.getvalue()


def loudness(pcm: bytes) -> float:
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    return (sum(s * s for s in samples) / len(samples)) ** 0.5 / 32768 if samples else 0.0


def sentence_end(text: str, final: bool) -> int:
    """How much of the unspoken text is ready to be read out: whole sentences, never half a code block."""
    if final:
        return len(text)
    if text.count("```") % 2:
        return 0
    end = max((found.end() for found in re.finditer(r"[.!?:](?=\s)|\n", text)), default=0)
    return end if end >= 25 else 0


def paint_reactor(p: QPainter, size: float, state: str, phase: float, level: float):
    """The arc reactor. It turns with `phase` and, while speaking, blinks with `level` (0 to 1)."""
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 84, size / 84)
    color = QColor("#ffcf66") if state == "approval" else QColor(CYAN)
    power = 0.2 + 0.8 * level if state == "speaking" else 1.0

    def shade(alpha: float) -> QColor:
        c = QColor(color)
        c.setAlphaF(max(0.0, min(1.0, alpha)))
        return c

    glow = QRadialGradient(42, 42, 42)
    glow.setColorAt(0, QColor("#0a3a55"))
    glow.setColorAt(0.75, QColor("#020b18"))
    glow.setColorAt(1, QColor(2, 11, 24, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(0, 0, 84, 84)
    p.setBrush(Qt.NoBrush)

    def arcs(radius, width, count, span, turn, alpha):
        p.setPen(QPen(shade(alpha), width, Qt.SolidLine, Qt.FlatCap))
        box = QRectF(42 - radius, 42 - radius, radius * 2, radius * 2)
        for i in range(count):
            p.drawArc(box, int((turn + i * 360 / count) * 16), int(span * 16))

    arcs(38, 1.5, 3, 80, phase, 0.95)
    arcs(34, 2.5, 36, 3, -phase * 0.5, 0.55)
    arcs(29, 1, 2, 130, -phase * 1.6, 0.75)
    arcs(23, 4, 10, 24, phase * 0.8, 0.35 + 0.65 * power)

    core = QRadialGradient(42, 42, 19)
    core.setColorAt(0, QColor(235, 253, 255, int(255 * power)))
    core.setColorAt(0.45, shade(0.85 * power))
    core.setColorAt(1, shade(0))
    p.setPen(Qt.NoPen)
    p.setBrush(core)
    radius = 14 + (5 * level if state == "speaking" else 0)
    p.drawEllipse(QRectF(42 - radius, 42 - radius, radius * 2, radius * 2))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(shade(power), 1.5))
    p.drawEllipse(QRectF(33, 33, 18, 18))


# Degrees turned every 30 ms: slow while listening, fast while working.
LOGO_LISTENING_SPEED = 9.0  # the floating logo spins up while it listens
SPEEDS = {"idle": 0.3, "listening": 1.0, "busy": 7.0, "approval": 2.0, "speaking": 1.0}


class Reactor(QWidget):
    """The animated reactor. `state` and `level` drive the animation."""

    def __init__(self, size: int, parent=None, flags=Qt.Widget):
        super().__init__(parent, flags)
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.state, self.phase, self.level = "idle", 0.0, 0.0
        timer = QTimer(self)
        timer.timeout.connect(self.tick)
        timer.start(30)

    def tick(self):
        self.phase = (self.phase + self.speed()) % 3600
        self.update()

    def speed(self) -> float:
        return SPEEDS[self.state]

    def paintEvent(self, _):
        paint_reactor(QPainter(self), self.width(), self.state, self.phase, self.level)


class ReactorButton(Reactor):
    """The voice mode switch."""

    clicked = Signal()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class Logo(Reactor):
    """The round floating button. Click to open the chat, drag to move."""

    clicked = Signal()
    moved = Signal()

    def __init__(self):
        size = int(QSettings("JARVIS", "widget").value("logo_size", LOGO_SIZE))
        super().__init__(min(max(size, LOGO_MIN), LOGO_MAX), None,
                         Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setToolTip("J.A.R.V.I.S: click to chat, drag to move, scroll to resize, right-click for options")
        self.press = None

    def wheelEvent(self, e):
        step = 8 if e.angleDelta().y() > 0 else -8 if e.angleDelta().y() < 0 else 0
        size = min(max(self.width() + step, LOGO_MIN), LOGO_MAX)
        if size == self.width():
            return
        centre = self.geometry().center()
        self.setFixedSize(size, size)
        self.move(centre - QPoint(size // 2, size // 2))
        QSettings("JARVIS", "widget").setValue("logo_size", size)
        self.moved.emit()

    def speed(self) -> float:
        return LOGO_LISTENING_SPEED if self.state == "listening" else super().speed()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.state != "listening":
            return
        # Brighter while it listens: the reactor's light is added on top, with a glowing rim.
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.scale(self.width() / 84, self.width() / 84)
        glow = QRadialGradient(42, 42, 42)
        for at, alpha in ((0, 150), (0.5, 60), (0.85, 90), (1, 0)):
            colour = QColor(CYAN)
            colour.setAlpha(alpha)
            glow.setColorAt(at, colour)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(0, 0, 84, 84)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.press, self.origin, self.dragged = e.globalPosition().toPoint(), self.pos(), False

    def mouseMoveEvent(self, e):
        if self.press is None:
            return
        delta = e.globalPosition().toPoint() - self.press
        if self.dragged or delta.manhattanLength() > 6:
            self.dragged = True
            self.move(self.origin + delta)
            self.moved.emit()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.press is not None:
            self.press = None
            if not self.dragged:
                self.clicked.emit()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        web = menu.addAction("Open web interface")
        settings = QSettings("JARVIS", "widget")
        sensitivity = menu.addMenu("Interrupt sensitivity")
        current = barge_level()
        for name, value in BARGE_LEVELS.items():
            action = sensitivity.addAction(name)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.triggered.connect(lambda _=False, v=value: settings.setValue("barge_level", v))
        leave = menu.addAction("Quit widget")
        chosen = menu.exec(e.globalPos())
        if chosen == web:
            open_web()
        elif chosen == leave:
            QApplication.quit()


def barge_level() -> float:
    return float(QSettings("JARVIS", "widget").value("barge_level", BARGE_LEVELS["Medium"]))


def load_fonts():
    """The fonts of the web page, shipped with the widget so it works offline."""
    for font in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font))


def tidy(text: str) -> str:
    """No empty space around a message, and never more than one blank line inside it."""
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", text.strip())


class ChatLog(QScrollArea):
    """The chat as rounded bubbles: yours on the right, JARVIS's on the left."""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.viewport().setStyleSheet("background:transparent;")
        body = QWidget(objectName="messages")
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 4, 0)
        self.rows.setSpacing(6)
        self.rows.addStretch()
        self.setWidget(body)
        self.items: list[tuple[str, QLabel]] = []
        self.verticalScrollBar().rangeChanged.connect(lambda _, end: self.verticalScrollBar().setValue(end))

    def add(self, text: str):
        mine = text.startswith("YOU: ")
        shown = tidy(re.sub(r"^(YOU|J\.A\.R\.V\.I\.S): ", "", text))
        label = QLabel(shown, objectName="mine" if mine else "theirs")
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.rows.addWidget(label, 0, Qt.AlignRight if mine else Qt.AlignLeft)
        self.items.append((text, label))
        self.fit(label)

    def update_bubble(self, label, text: str) -> bool:
        """Change a bubble's text where it is, so the chat does not jump. False if it is gone."""
        for index, (_, item) in enumerate(self.items):
            if item is label:
                self.items[index] = (text, label)
                label.setText(tidy(re.sub(r"^(YOU|J\.A\.R\.V\.I\.S): ", "", text)))
                self.fit(label)
                return True
        return False

    def fit(self, label):
        """As wide as its text needs, up to most of the chat."""
        label.ensurePolished()
        metrics = QFontMetrics(label.font())
        longest = max(metrics.horizontalAdvance(line) for line in label.text().split("\n") or [""])
        label.setFixedWidth(max(40, min(longest + 34, int(self.viewport().width() * 0.82))))
        label.setFixedHeight(label.heightForWidth(label.width()))  # or wrapped lines get cut off

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for _, label in self.items:
            self.fit(label)

    def toPlainText(self) -> str:
        return "\n".join(text for text, _ in self.items)


class Panel(QWidget):
    """The small chat window."""

    state = Signal(str)
    level = Signal(float)
    needs_you = Signal()  # something only the chat panel can show

    def __init__(self, port: int, token: str):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        load_fonts()
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(340)
        self.base, self.token = f"http://127.0.0.1:{port}/api/v1", token
        self.net = QNetworkAccessManager(self)
        self.net.setProxy(QNetworkProxy(QNetworkProxy.NoProxy))  # local traffic only
        self.conversation = self.stream = self.approval = self.audio = None
        # Voice mode: phase is "listen", "wait" (working), "speak", "settle" or "approval".
        self.phase, self.turn, self.fetching, self.floor = "off", 0, False, 1.0
        self.heard_bytes, self.utterance, self.recent = bytearray(), bytearray(), []
        self.heard, self.quiet, self.loud = False, 0, 0
        self.wake_started, self.idle = False, 0
        self.card_shown, self.sent_message = 0.0, False
        self.buffer, self.reply_text, self.spoken_turn = b"", "", False
        # Speech waiting to be played, in order, and how much of the reply has been queued.
        self.queue, self.said, self.said_length = [], 0, 0
        # The reply bubble is redrawn a few times a second, not once for every word.
        self.bubble, self.pending = None, False
        self.redraw = QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.setInterval(REDRAW_MS)
        self.redraw.timeout.connect(self.draw_pending)

        frame = QFrame(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        layout = QVBoxLayout(frame)

        top = QHBoxLayout()
        top.addWidget(QLabel("J.A.R.V.I.S", objectName="title"))
        top.addStretch()
        self.provider = QComboBox()
        self.provider.addItems(["local", "groq", "gemini"])
        top.addWidget(self.provider)
        hide = QPushButton("×")
        hide.clicked.connect(self.hide)
        top.addWidget(hide)
        layout.addLayout(top)

        self.log = ChatLog()
        self.log.setMinimumHeight(100)
        layout.addWidget(self.log, 1)

        self.card = QFrame()
        card = QVBoxLayout(self.card)
        card.setContentsMargins(0, 0, 0, 0)
        self.card_title = QLabel(wordWrap=True)
        self.card_title.setTextFormat(Qt.PlainText)
        self.card_detail = QPlainTextEdit(readOnly=True)
        self.card_detail.setFixedHeight(100)
        card.addWidget(self.card_title)
        card.addWidget(self.card_detail)
        row = QHBoxLayout()
        self.approve_button = self._button(row, "Approve (Enter)", lambda: self.decide(True))
        self.task_button = self._button(row, "Approve for this task", lambda: self.decide(True, "task"))
        self.reject_button = self._button(row, "Reject", lambda: self.decide(False))
        card.addLayout(row)
        self.card.hide()
        layout.addWidget(self.card)

        self.status = QLabel("VOICE OFF", objectName="status")
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status)

        bottom = QHBoxLayout()
        self.input = QLineEdit(placeholderText="Ask J.A.R.V.I.S...")
        self.input.setMaxLength(8000)
        self.input.returnPressed.connect(self.submit)
        bottom.addWidget(self.input)
        self.voice_button = ReactorButton(48, self)
        self.voice_button.setToolTip("Voice mode on or off")
        self.voice_button.clicked.connect(self.toggle_voice)
        bottom.addWidget(self.voice_button)
        layout.addLayout(bottom)
        # Drag this corner to resize the chat. It is on the left, away from the logo.
        grip = QSizeGrip(frame)
        grip.setToolTip("Drag to resize")
        grip.setFixedSize(14, 14)
        layout.addWidget(grip, 0, Qt.AlignLeft | Qt.AlignBottom)
        saved = QSettings("JARVIS", "widget").value("panel_size")
        self.resize(*(int(n) for n in (saved or PANEL_SIZE)))
        self.state.connect(lambda state: setattr(self.voice_button, "state", state))
        self.level.connect(lambda level: setattr(self.voice_button, "level", level))

        self.player = QMediaPlayer(self)
        self.speaker = QAudioOutput(self)
        self.player.setAudioOutput(self.speaker)
        if QAudioBufferOutput:
            self.tap = QAudioBufferOutput(self)
            self.tap.audioBufferReceived.connect(self.voice_level)
            self.player.setAudioBufferOutput(self.tap)
        self.player.playbackStateChanged.connect(self.playback_changed)
        self.player.errorOccurred.connect(lambda *_: self.spoken_done())
        self.recording = QTimer(self)
        self.recording.timeout.connect(self.voice_tick)

    def hideEvent(self, e):
        QSettings("JARVIS", "widget").setValue("panel_size", [self.width(), self.height()])
        super().hideEvent(e)

    def _button(self, row, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _=False: action())
        row.addWidget(button)
        return button

    def note(self, text: str):
        self.log.add(text)

    def post(self, path: str, body, content_type="application/json"):
        request = QNetworkRequest(QUrl(self.base + path))
        request.setRawHeader(b"X-Jarvis-Token", self.token.encode())
        request.setHeader(QNetworkRequest.ContentTypeHeader, content_type)
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        return self.net.post(request, QByteArray(data))

    # ---- chat ----
    def submit(self):
        # The same key press reaches keyPressEvent next, after the box has been emptied.
        self.sent_message = bool(self.input.text().strip())
        self.send(self.input.text())

    def send(self, text: str, spoken: bool = False):
        text = text.strip()
        if not text:
            return
        self.stop(quiet=True)
        if self.audio:
            self.phase, self.recent = "wait", []
            self.status.setText("THINKING")
        self.input.clear()
        self.note("YOU: " + text)
        camera = camera_command(text)
        if camera is not None:
            return self.switch_camera(camera, spoken)
        if web_command(text):
            said = "Opening the web interface." if open_web() else "No web browser could be opened."
            return self.answer(said, spoken)
        # A new reply gets its own bubble.
        self.bubble, self.pending = None, False
        self.buffer, self.reply_text = b"", ""
        self.spoken_turn, self.completed = spoken, False
        self.said, self.said_length = 0, 0
        body = {"message": text, "provider": self.provider.currentText()}
        if self.conversation:
            body["conversation_id"] = self.conversation
        self.stream = reply = self.post("/chat", body)
        reply.readyRead.connect(lambda: self.read(reply))
        reply.finished.connect(lambda: self.finished(reply))
        self.state.emit("busy")

    def switch_camera(self, on: bool, spoken: bool):
        turn = self.turn
        reply = self.post("/camera", {"on": on})

        def done():
            reply.deleteLater()
            try:
                data = json.loads(bytes(reply.readAll()))
            except ValueError:
                data = {}
            if reply.error() != QNetworkReply.NoError:
                said = data.get("error") or "The camera could not be switched."
            else:
                said = "Camera on. Gesture control is active." if on else "Camera off."
            if turn == self.turn:
                self.answer(said, spoken)

        reply.finished.connect(done)

    def answer(self, said: str, spoken: bool):
        """A reply the widget gives itself, without the model."""
        self.note("J.A.R.V.I.S: " + said)
        self.state.emit("idle")
        if self.audio:
            self.speak(said) if spoken else self.listen()

    # ---- wake word ----
    def watch_wake(self):
        """Wait for "Hey Jarvis". The backend does the listening; the web page's button switches it."""
        request = QNetworkRequest(QUrl(self.base + "/wake/wait"))
        request.setRawHeader(b"X-Jarvis-Token", self.token.encode())
        reply = self.net.get(request)

        def done():
            reply.deleteLater()
            try:
                data = json.loads(bytes(reply.readAll()))
            except ValueError:
                data = {}
            if data.get("woke"):
                # A moment for a web page already in voice mode to take it first.
                QTimer.singleShot(0 if self.audio else 400, self.claim_wake)
            QTimer.singleShot(1500 if data.get("on") else 3000, self.watch_wake)

        reply.finished.connect(done)

    def claim_wake(self):
        reply = self.post("/wake/claim", {})

        def done():
            reply.deleteLater()
            try:
                mine = json.loads(bytes(reply.readAll())).get("ok")
            except ValueError:
                mine = False
            if mine:
                self.wake_up()

        reply.finished.connect(done)

    def wake_up(self):
        if self.audio:
            return
        # The panel stays closed: the logo shows that JARVIS is listening.
        self.toggle_voice()
        self.wake_started = bool(self.audio)
        if not self.audio:
            self.needs_you.emit()  # the reason is in the chat

    def read(self, reply):
        if reply is not self.stream or reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) != 200:
            return
        events, self.buffer = parse_events(self.buffer + bytes(reply.readAll()))
        for name, data in events:
            self.handle(name, data)

    def handle(self, name: str, data: dict):
        if name == "message.started":
            self.conversation = data["conversation_id"]
        elif name == "message.delta":
            self.reply_text += data["text"]
            if self.redraw.isActive():
                self.pending = True
            else:
                self.draw_reply()
            self.say_reply()
        elif name == "approval.required":
            self.draw_pending()
            self.say_reply(final=True)
            self.needs_you.emit()  # you have to see what you are approving
            self.approval = data["id"]
            self.card_title.setText("Waiting for your approval: " + data["title"])
            self.card_detail.setPlainText(data["detail"])
            self.task_button.setVisible(bool(data.get("task")))
            for button in (self.approve_button, self.task_button, self.reject_button):
                button.setEnabled(True)
            self.card.show()
            self.card_shown = time.monotonic()
            self.show()
            # Enter only reaches the panel while it has the keyboard.
            self.activateWindow()
            self.input.setFocus()
            self.state.emit("approval")
            if self.audio:
                self.ask_approval()
        elif name == "approval.resolved":
            self.close_card()
            if self.audio:
                self.turn += 1  # drops the spoken prompt and any answer still being transcribed
                self.queue, self.fetching, self.phase = [], False, "wait"
                self.player.stop()
                self.phase, self.recent = "wait", []
                self.status.setText("THINKING")
            self.state.emit("busy")
        elif name == "system.error":
            self.draw_pending()
            self.completed = True
            self.note("Error: " + data["message"])
        elif name == "message.completed":
            self.draw_pending()
            self.completed = True
            self.say_reply(final=True)

    def draw_reply(self):
        self.pending = False
        if not self.reply_text.strip():
            return
        text = "J.A.R.V.I.S: " + self.reply_text
        if not self.log.update_bubble(self.bubble, text):
            self.note(text)
            self.bubble = self.log.items[-1][1]
        self.redraw.start()

    def draw_pending(self):
        if self.pending:
            self.draw_reply()

    def finished(self, reply):
        reply.deleteLater()
        if reply is not self.stream:
            return
        self.draw_pending()
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if not self.completed:
            if status == 401:
                self.note("Error: access denied. Restart JARVIS and the widget.")
            elif status is None:
                self.note("Error: the backend is not reachable yet. Try again in a few seconds.")
            else:
                self.note(f"Error: the request failed or was cut off ({status}).")
        self.stream = None
        self.close_card()
        self.state.emit("idle")
        if self.audio and not self.fetching and not self.queue and self.phase in ("wait", "approval"):
            self.listen()

    def decide(self, approved: bool, scope: str = "once"):
        if not self.approval:
            return
        for button in (self.approve_button, self.task_button, self.reject_button):
            button.setEnabled(False)
        reply = self.post("/approvals/" + self.approval, {"approved": approved, "scope": scope})

        def done():
            reply.deleteLater()
            if reply.error() != QNetworkReply.NoError:
                self.note("Could not send your decision. It may have expired.")
                for button in (self.approve_button, self.task_button, self.reject_button):
                    button.setEnabled(True)

        reply.finished.connect(done)

    def close_card(self):
        self.approval = None
        self.card.hide()

    def stop(self, quiet: bool = False):
        """Stop speaking and drop the current reply. A waiting approval counts as no."""
        self.draw_pending()
        self.turn += 1
        self.fetching, self.queue = False, []
        if self.phase == "speak":
            self.phase = "wait"
        self.player.stop()
        self.level.emit(0.0)
        reply, self.stream = self.stream, None
        if reply:
            if self.approval:
                self.decide(False)
            reply.abort()
            if not quiet:
                self.note("[stopped]")
            self.close_card()
            self.state.emit("idle")

    # ---- voice ----
    def toggle_voice(self):
        if self.audio:
            return self.stop_voice()
        self.stop(quiet=True)
        # Recorded with sounddevice: Qt's recorder would not open some Windows microphones.
        try:
            import sounddevice
        except (ImportError, OSError):
            return self.note("Voice needs one more package. Run: pip install -r requirements.txt")
        heard_bytes = bytearray()
        try:
            self.audio = sounddevice.RawInputStream(
                samplerate=16000, channels=1, dtype="int16",
                callback=lambda data, *_: heard_bytes.extend(bytes(data)))
            self.audio.start()
        except sounddevice.PortAudioError as error:
            if self.audio:
                self.audio.close()
            self.audio = None
            return self.note(f"The microphone could not be opened: {error}")
        self.heard_bytes = heard_bytes
        self.recording.start(100)
        self.listen()

    def stop_voice(self):
        self.recording.stop()
        audio, self.audio = self.audio, None
        self.wake_started = False
        self.phase = "off"
        audio.stop()
        audio.close()
        self.stop(quiet=True)
        self.status.setText("VOICE OFF")
        self.state.emit("idle")

    def listen(self):
        self.phase = "listen"
        self.utterance, self.recent = bytearray(), []
        self.heard, self.quiet, self.loud, self.floor = False, 0, 0, 1.0
        self.idle = 0
        self.status.setText("LISTENING")
        self.state.emit("listening")

    def voice_tick(self):
        size = len(self.heard_bytes)
        chunk = bytes(self.heard_bytes[:size])
        del self.heard_bytes[:size]
        level = loudness(chunk)
        if self.phase in ("listen", "approval"):
            if not self.player.playbackState() == QMediaPlayer.PlayingState:
                self.hear(chunk, level)
                if self.wake_started and self.phase == "listen" and not self.heard:
                    self.idle += 1
                    if self.idle >= WAKE_QUIET_TICKS:
                        self.stop_voice()
                        self.note('Voice off. Say "Hey Jarvis" to wake me.')
        elif self.phase == "settle":
            # After an interruption, wait until you stop talking so those words are not sent.
            self.quiet = 0 if level > 0.02 else self.quiet + 1
            self.loud += 1
            if self.quiet >= 7 or self.loud >= 30:
                self.listen()
        elif self.phase in ("wait", "speak") and not self.approval:
            limit = barge_level()
            self.recent = (self.recent + [level > limit])[-BARGE_WINDOW:]
            if self.phase == "speak":
                self.status.setText(f"SPEAKING · MIC {level:.3f} / STOP AT {limit:.3f}")
            if sum(self.recent) >= BARGE_TICKS:
                self.interrupt()

    def hear(self, chunk: bytes, level: float):
        """Collect one thing you say, and send it after a pause."""
        # Speech is what stands out from the quietest moment so far.
        self.floor = min(self.floor, level)
        limit = min(0.02, max(0.005, self.floor * 2.5))
        self.loud = self.loud + 1 if level > limit else 0
        self.utterance += chunk
        if level > limit and (self.heard or self.loud >= 2):
            self.heard, self.quiet = True, 0
        else:
            self.quiet += 1
        if not self.heard:
            del self.utterance[:-PREROLL_TICKS * 3200]  # 3200 bytes is one tick at 16 kHz
        elif self.quiet >= QUIET_TICKS or len(self.utterance) >= MAX_TICKS * 3200:
            self.transcribe(bytes(self.utterance))

    def transcribe(self, pcm: bytes):
        approving = self.phase == "approval"
        self.phase, self.recent = "wait", []
        turn = self.turn
        self.status.setText("TRANSCRIBING")
        if not approving:
            self.state.emit("busy")
        reply = self.post("/voice/transcribe", to_wav(pcm, 16000, 1), "application/octet-stream")

        def done():
            reply.deleteLater()
            try:
                data = json.loads(bytes(reply.readAll()))
            except ValueError:
                data = {"error": "Transcription failed."}
            if turn != self.turn or not self.audio:
                return
            if is_stop(data.get("text") or ""):
                self.note("YOU: " + data["text"])
                return self.stop_voice()
            if approving:
                return self.answer_approval(data.get("text") or "")
            if data.get("text"):
                return self.send(data["text"], spoken=True)
            if data.get("error"):
                self.note(data["error"])
            self.listen()

        reply.finished.connect(done)

    def ask_approval(self):
        if self.phase != "speak":  # otherwise the prompt follows what is being said
            self.phase = "wait"
        self.status.setText("WAITING FOR APPROVAL")
        self.speak("Waiting for your approval.", prompt=True)

    def await_answer(self):
        self.listen()
        self.phase = "approval"
        self.status.setText("SAY YES OR NO")
        self.state.emit("approval")

    def answer_approval(self, text: str):
        said = " ".join("".join(c for c in text.lower() if c.isalpha() or c == " ").split())
        # Only the whole phrase counts, and only while the card is on screen.
        if self.approval and self.isVisible():
            if said in TASK_WORDS and not self.task_button.isHidden():
                return self.decide(True, "task")
            if said in APPROVE_WORDS:
                return self.decide(True)
            if said in REJECT_WORDS:
                return self.decide(False)
        if self.approval:
            self.await_answer()

    def interrupt(self):
        """Stop the reply or the speech, then go back to listening."""
        busy = self.stream or self.fetching or self.phase == "speak"
        self.stop(quiet=True)
        if busy:
            self.note("[interrupted]")
        if self.audio:
            self.phase, self.quiet, self.loud = "settle", 0, 0
            self.status.setText("LISTENING")
            self.state.emit("listening")

    def say_reply(self, final: bool = False):
        """Queue the sentences of the reply that are ready, so speech starts before the reply ends."""
        if not (self.spoken_turn and self.audio):
            return
        end = sentence_end(self.reply_text[self.said:], final)
        if not end:
            return
        text = self.reply_text[self.said:self.said + end].strip()
        self.said += end
        text = text[:1500 - self.said_length]  # long replies are not read out to the end
        if any(c.isalnum() for c in text):
            self.said_length += len(text)
            self.speak(text)

    def speak(self, text: str, prompt: bool = False):
        turn = self.turn
        item = {"audio": None, "prompt": prompt}
        self.queue.append(item)
        self.fetching = True
        reply = self.post("/voice/speak", {"text": text[:20000]})

        def done():
            reply.deleteLater()
            audio = bytes(reply.readAll())
            # A newer message, an interruption or voice off makes this speech out of date.
            if turn != self.turn or not self.audio:
                return
            if reply.error() != QNetworkReply.NoError:
                self.note("Error: the reply could not be read aloud.")
                audio = b""
            item["audio"] = audio
            self.fetching = any(q["audio"] is None for q in self.queue)
            self.play_next()

        reply.finished.connect(done)

    def play_next(self):
        """Play the next sentence, if it has arrived and nothing is playing."""
        if not self.audio or self.phase in ("speak", "listen", "approval", "settle"):
            return
        while self.queue and self.queue[0]["audio"] is not None:
            audio = self.queue.pop(0)["audio"]
            if not audio:
                continue
            path = Path(tempfile.gettempdir()) / "jarvis_widget_reply.mp3"
            self.player.setSource(QUrl())  # releases the previous file
            path.write_bytes(audio)
            self.player.setSource(QUrl.fromLocalFile(str(path)))
            self.phase, self.recent = "speak", []
            return self.player.play()
        if not self.queue:
            self.after_speech()

    def after_speech(self):
        """Everything queued was said: wait for more of the reply, for yes or no, or listen."""
        if self.approval:
            self.await_answer()
        elif self.stream and not self.completed:
            self.phase = "wait"
            self.state.emit("busy")
        else:
            self.listen()

    def voice_level(self, buffer):
        data = bytes(buffer.constData())
        kind = buffer.format().sampleFormat()
        if kind == QAudioFormat.Int16:
            level = loudness(data)
        elif kind == QAudioFormat.Float:
            samples = array.array("f", data)
            level = math.sqrt(sum(s * s for s in samples) / len(samples)) if samples else 0.0
        else:
            return
        self.level.emit(min(1.0, level * 5))

    def spoken_done(self):
        """One sentence has been played: go on to the next one."""
        if self.audio and self.phase == "speak":
            self.phase = "wait"
            QTimer.singleShot(0, self.play_next)  # not from inside the player's own signal

    def playback_changed(self, state):
        if state == QMediaPlayer.PlayingState:
            self.state.emit("speaking")
        elif state == QMediaPlayer.StoppedState:
            self.level.emit(0.0)
            self.spoken_done()

    def enter_approves(self, e) -> bool:
        """Enter means Approve while the card is up, unless you are typing or a button is selected."""
        return (e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.isAutoRepeat() and bool(self.approval)
                and self.approve_button.isEnabled() and not self.input.text().strip()
                and not isinstance(self.focusWidget(), (QPushButton, QComboBox))
                and time.monotonic() - self.card_shown > ENTER_DELAY)

    def keyPressEvent(self, e):
        sent, self.sent_message = self.sent_message, False
        if not sent and self.enter_approves(e):
            self.decide(True)
        elif e.key() == Qt.Key_Escape:
            if self.stream or self.fetching or self.phase == "speak":
                self.interrupt()
            else:
                self.hide()


def place(logo: Logo, panel: Panel):
    """Put the chat next to the logo, kept on screen."""
    screen = (logo.screen() or QApplication.primaryScreen()).availableGeometry()
    x = logo.x() - panel.width() - 8
    if x < screen.left():
        x = logo.x() + logo.width() + 8
    y = min(logo.y() + logo.height() - panel.height(), screen.bottom() - panel.height())
    panel.move(QPoint(x, max(screen.top(), y)))


def start_backend(port: int):
    """Start run.py if nothing is listening. It runs without a window and keeps running."""
    import socket

    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            return
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    subprocess.Popen([str(windowless if windowless.exists() else python), str(ROOT / "run.py")], cwd=ROOT)


def shortcut_script(root: Path) -> str:
    python = root / ".venv" / "Scripts" / "pythonw.exe"
    # In VBScript a quote inside a string is written twice.
    return (f'Set shell = CreateObject("WScript.Shell")\n'
            f'shell.CurrentDirectory = "{root}"\n'
            f'shell.Run """{python}"" ""{root / "widget.py"}""", 0, False\n')


def make_shortcut():
    if os.name != "nt":
        raise SystemExit("The desktop shortcut works on Windows only.")
    if not (ROOT / ".venv" / "Scripts" / "pythonw.exe").exists():
        raise SystemExit("Set up .venv first (see README.md).")
    # Ask Windows where the desktop is, because OneDrive often moves it.
    desktop = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True).stdout.strip()
    target = Path(desktop or Path.home() / "Desktop") / "JARVIS.vbs"
    target.write_text(shortcut_script(ROOT), encoding="utf-16")
    print(f"Created {target}")


def main():
    if sys.argv[1:] == ["shortcut"]:
        return make_shortcut()
    settings = load_settings()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(settings.data_dir / "widget.lock"))
    if not lock.tryLock(100):
        return  # already on screen
    start_backend(settings.port)
    logo, panel = Logo(), Panel(settings.port, settings.token)

    def toggle():
        if panel.isVisible():
            return panel.hide()
        place(logo, panel)
        panel.show()
        panel.activateWindow()
        panel.input.setFocus()

    def set_state(state):
        logo.state = state

    logo.clicked.connect(toggle)
    logo.moved.connect(lambda: place(logo, panel) if panel.isVisible() else None)
    panel.state.connect(set_state)
    panel.level.connect(lambda level: setattr(logo, "level", level))
    panel.needs_you.connect(lambda: None if panel.isVisible() else toggle())
    panel.watch_wake()
    screen = app.primaryScreen().availableGeometry()
    logo.move(screen.right() - logo.width() - 26, screen.top() + 26)
    logo.show()
    app.exec()


if __name__ == "__main__":
    main()
