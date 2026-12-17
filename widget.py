"""J.A.R.V.I.S desktop widget: a floating logo that opens a small chat.

    python widget.py             show the widget (starts the backend if needed)
    python widget.py shortcut    put a JARVIS shortcut on the Windows desktop

It talks to the same backend as the web page, so approvals and safety rules are the same.
"""
import array
import io
import json
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from PySide6.QtCore import (QByteArray, QLockFile, QPoint, QRectF, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioOutput, QAudioSource, QMediaDevices, QMediaPlayer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from backend.config import ROOT, load_settings

CYAN = QColor("#58eaff")
STYLE = """
QFrame#panel { background:#04182a; border:1px solid #2a86a0; border-radius:12px; }
QLabel { color:#c9f8ff; }
QPlainTextEdit, QLineEdit, QComboBox { background:#020b18; color:#d9fbff; border:1px solid #1d5568;
    border-radius:6px; padding:5px; }
QPushButton { background:#0b4359; color:#9ceeff; border:1px solid #2a86a0; border-radius:6px; padding:6px 10px; }
QPushButton:checked { background:#58eaff; color:#02101c; }
QPushButton:disabled { color:#4c8ca3; }
"""
# Seconds-based limits for tap-to-talk. A tick is 100 ms.
QUIET_TICKS, MAX_TICKS, NO_SPEECH_TICKS, SPEECH_LEVEL = 13, 300, 80, 0.012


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


class Logo(QWidget):
    """The round floating button. Click to open the chat, drag to move."""

    clicked = Signal()
    moved = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(84, 84)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("J.A.R.V.I.S: click to chat, drag to move, right-click to quit")
        self.state, self.phase, self.press = "idle", 0, None
        timer = QTimer(self)
        timer.timeout.connect(self.tick)
        timer.start(50)

    def tick(self):
        # Slow when listening, fast when thinking or speaking.
        self.phase = (self.phase + {"idle": 1, "listening": 2, "busy": 7, "approval": 4}[self.state]) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor("#ffcf66") if self.state == "approval" else CYAN
        glow = QRadialGradient(42, 42, 42)
        glow.setColorAt(0, QColor("#0a3a55"))
        glow.setColorAt(0.8, QColor("#020b18"))
        glow.setColorAt(1, QColor(2, 11, 24, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(0, 0, 84, 84)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, 2))
        for start in (0, 120, 240):
            p.drawArc(QRectF(8, 8, 68, 68), (start + self.phase) * 16, 80 * 16)
        pulse = abs(self.phase % 90 - 45) / 45 if self.state != "idle" else 1
        ring = QColor(color)
        ring.setAlphaF(0.35 + 0.65 * pulse)
        p.setPen(QPen(ring, 3))
        p.drawEllipse(QRectF(18, 18, 48, 48))
        p.setPen(QColor("#d9fbff"))
        p.setFont(QFont("Segoe UI", 18, QFont.DemiBold))
        p.drawText(self.rect(), Qt.AlignCenter, "J")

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
        leave = menu.addAction("Quit widget")
        chosen = menu.exec(e.globalPos())
        if chosen == web:
            import webbrowser

            s = load_settings()
            webbrowser.open(f"http://127.0.0.1:{s.port}/#token={s.token}")
        elif chosen == leave:
            QApplication.quit()


class Panel(QWidget):
    """The small chat window."""

    state = Signal(str)

    def __init__(self, port: int, token: str):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFixedWidth(380)
        self.base, self.token = f"http://127.0.0.1:{port}/api/v1", token
        self.net = QNetworkAccessManager(self)
        self.net.setProxy(QNetworkProxy(QNetworkProxy.NoProxy))  # local traffic only
        self.conversation = self.stream = self.approval = self.audio = None
        self.buffer, self.reply_text, self.spoken_turn, self.log_before = b"", "", False, ""

        frame = QFrame(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        layout = QVBoxLayout(frame)

        top = QHBoxLayout()
        top.addWidget(QLabel("J.A.R.V.I.S"))
        top.addStretch()
        self.provider = QComboBox()
        self.provider.addItems(["local", "groq", "gemini"])
        top.addWidget(self.provider)
        hide = QPushButton("×")
        hide.clicked.connect(self.hide)
        top.addWidget(hide)
        layout.addLayout(top)

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFixedHeight(260)
        layout.addWidget(self.log)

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
        self.approve_button = self._button(row, "Approve", lambda: self.decide(True))
        self.task_button = self._button(row, "Approve for this task", lambda: self.decide(True, "task"))
        self.reject_button = self._button(row, "Reject", lambda: self.decide(False))
        card.addLayout(row)
        self.card.hide()
        layout.addWidget(self.card)

        bottom = QHBoxLayout()
        self.input = QLineEdit(placeholderText="Ask J.A.R.V.I.S...")
        self.input.setMaxLength(8000)
        self.input.returnPressed.connect(lambda: self.send(self.input.text()))
        bottom.addWidget(self.input)
        self.mic = self._button(bottom, "Mic", self.toggle_mic)
        self.mic.setCheckable(True)
        self.stop_button = self._button(bottom, "Stop", self.stop)
        layout.addLayout(bottom)

        self.player = QMediaPlayer(self)
        self.speaker = QAudioOutput(self)
        self.player.setAudioOutput(self.speaker)
        self.player.playbackStateChanged.connect(self.playback_changed)
        self.recording = QTimer(self)
        self.recording.timeout.connect(self.record_tick)

    def _button(self, row, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _=False: action())
        row.addWidget(button)
        return button

    def note(self, text: str):
        self.log.appendPlainText(text + "\n")
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def post(self, path: str, body, content_type="application/json"):
        request = QNetworkRequest(QUrl(self.base + path))
        request.setRawHeader(b"X-Jarvis-Token", self.token.encode())
        request.setHeader(QNetworkRequest.ContentTypeHeader, content_type)
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        return self.net.post(request, QByteArray(data))

    # ---- chat ----
    def send(self, text: str, spoken: bool = False):
        text = text.strip()
        if not text:
            return
        self.stop(quiet=True)
        self.input.clear()
        self.note("YOU: " + text)
        self.log_before, self.buffer, self.reply_text = self.log.toPlainText(), b"", ""
        self.spoken_turn, self.completed = spoken, False
        body = {"message": text, "provider": self.provider.currentText()}
        if self.conversation:
            body["conversation_id"] = self.conversation
        self.stream = reply = self.post("/chat", body)
        reply.readyRead.connect(lambda: self.read(reply))
        reply.finished.connect(lambda: self.finished(reply))
        self.state.emit("busy")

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
            self.log.setPlainText(self.log_before + "\nJ.A.R.V.I.S: " + self.reply_text)
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())
        elif name == "approval.required":
            self.approval = data["id"]
            self.card_title.setText("Waiting for your approval: " + data["title"])
            self.card_detail.setPlainText(data["detail"])
            self.task_button.setVisible(bool(data.get("task")))
            for button in (self.approve_button, self.task_button, self.reject_button):
                button.setEnabled(True)
            self.card.show()
            self.show()
            self.state.emit("approval")
        elif name == "approval.resolved":
            self.close_card()
            self.state.emit("busy")
        elif name == "system.error":
            self.completed = True
            self.note("Error: " + data["message"])
        elif name == "message.completed":
            self.completed = True
            self.log.appendPlainText("")
            if self.spoken_turn:
                self.speak(self.reply_text)

    def finished(self, reply):
        reply.deleteLater()
        if reply is not self.stream:
            return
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
        self.adjustSize()

    def stop(self, quiet: bool = False):
        """Stop speaking and drop the current reply. A waiting approval counts as no."""
        self.player.stop()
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
    def toggle_mic(self):
        if self.audio:
            return self.finish_recording()
        self.stop(quiet=True)
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            self.mic.setChecked(False)
            return self.note("No microphone found.")
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.Int16)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
            fmt.setSampleFormat(QAudioFormat.Int16)
        self.audio = QAudioSource(device, fmt, self)
        self.source = self.audio.start()
        if self.source is None or self.audio.error() != QAudio.NoError:
            self.audio = None
            self.mic.setChecked(False)
            return self.note("The microphone could not be opened. Check Windows privacy settings.")
        self.format, self.pcm, self.ticks, self.quiet, self.heard = fmt, bytearray(), 0, 0, False
        self.mic.setChecked(True)
        self.recording.start(100)
        self.state.emit("listening")

    def record_tick(self):
        chunk = bytes(self.source.readAll())
        self.pcm += chunk
        self.ticks += 1
        if loudness(chunk) > SPEECH_LEVEL:
            self.heard, self.quiet = True, 0
        else:
            self.quiet += 1
        if ((self.heard and self.quiet >= QUIET_TICKS) or self.ticks >= MAX_TICKS
                or (not self.heard and self.ticks >= NO_SPEECH_TICKS)):
            self.finish_recording()

    def finish_recording(self):
        self.recording.stop()
        self.audio.stop()
        self.audio.deleteLater()
        self.audio = None
        self.mic.setChecked(False)
        self.state.emit("idle")
        if not self.heard:
            return self.note("I did not hear anything.")
        wav = to_wav(bytes(self.pcm), self.format.sampleRate(), self.format.channelCount())
        reply = self.post("/voice/transcribe", wav, "application/octet-stream")
        self.state.emit("busy")

        def done():
            reply.deleteLater()
            self.state.emit("idle")
            try:
                data = json.loads(bytes(reply.readAll()))
            except ValueError:
                data = {"error": "Transcription failed."}
            if data.get("text"):
                self.send(data["text"], spoken=True)
            else:
                self.note(data.get("error") or "I could not understand that.")

        reply.finished.connect(done)

    def speak(self, text: str):
        reply = self.post("/voice/speak", {"text": text[:20000]})

        def done():
            reply.deleteLater()
            audio = bytes(reply.readAll())
            # A newer message or a recording makes this speech out of date.
            if reply.error() != QNetworkReply.NoError or not audio or self.stream or self.audio:
                return
            path = Path(tempfile.gettempdir()) / "jarvis_widget_reply.mp3"
            self.player.setSource(QUrl())  # releases the previous file
            path.write_bytes(audio)
            self.player.setSource(QUrl.fromLocalFile(str(path)))
            self.player.play()

        reply.finished.connect(done)

    def playback_changed(self, state):
        if not self.stream and not self.audio:
            self.state.emit("busy" if state == QMediaPlayer.PlayingState else "idle")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.stop() if self.stream else self.hide()


def place(logo: Logo, panel: Panel):
    """Put the chat next to the logo, kept on screen."""
    screen = (logo.screen() or QApplication.primaryScreen()).availableGeometry()
    panel.adjustSize()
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
    screen = app.primaryScreen().availableGeometry()
    logo.move(screen.right() - 110, screen.bottom() - 110)
    logo.show()
    app.exec()


if __name__ == "__main__":
    main()
