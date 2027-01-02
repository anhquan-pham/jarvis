"""Listen for "Hey Jarvis" on this PC. Sound is checked here and never saved or sent anywhere."""
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .tools import ToolError

RATE, BLOCK = 16000, 1280  # 80 ms of sound, the size the model expects
THRESHOLD = 0.7  # raise it if JARVIS wakes by itself, lower it if it misses you
COOLDOWN = 3.0  # one "Hey Jarvis" wakes it once
PAGE_GRACE = 2.0  # how long an open page has to answer before a new one is opened
EXPIRES = 30.0  # an old wake up is ignored


def microphone():
    """Load the model and open the microphone. Returns read(), score(sound) and close()."""
    try:
        import openwakeword
        import sounddevice
        from openwakeword.model import Model
        from openwakeword.utils import download_models
    except (ImportError, OSError) as problem:
        raise ToolError(f"Wake word package problem: {problem}. Install with: "
                        f"{sys.executable} -m pip install -r requirements.txt")
    try:
        download_models(["hey_jarvis"])  # only downloads the first time
        model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
    except Exception as problem:
        raise ToolError(f"The wake word model could not be loaded: {problem}")
    try:
        stream = sounddevice.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK)
        stream.start()
    except Exception as problem:
        raise ToolError(f"Could not open the microphone: {problem}")

    def score(sound) -> float:
        return max(model.predict(sound).values())

    return (lambda: stream.read(BLOCK)[0][:, 0]), score, stream.close


class Listener:
    """Runs the wake word in a background thread. The on/off choice is remembered between starts."""

    def __init__(self, data_dir: Path, url: str, setup=microphone, open_page=webbrowser.open):
        self.flag = data_dir / "wake.on"
        self.url = url
        self.setup = setup
        self.open_page = open_page
        self.thread = None
        self.stop_event = threading.Event()
        self.lock = threading.Condition()
        self.switching = threading.Lock()
        self.woke_at = 0.0  # 0 means nobody is waiting to be answered
        self.error: str | None = None

    @property
    def on(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    @property
    def enabled(self) -> bool:
        return self.flag.exists()

    def status(self) -> dict:
        return {"on": self.on, "error": self.error}

    def set(self, on: bool) -> None:
        """The user's switch: start or stop, and remember the choice."""
        if on:
            self.start()
            self.flag.write_text("on", encoding="utf-8")
        else:
            self.flag.unlink(missing_ok=True)
            self.stop()

    def start(self) -> None:
        with self.switching:
            if self.on:
                return
            self.error, self.woke_at = None, 0.0
            self.stop_event.clear()
            ready = threading.Event()
            self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
            self.thread.start()
            ready.wait(90)  # the first start downloads the model
            if self.error:
                self.thread.join(2)
                raise ToolError(self.error)

    def stop(self) -> None:
        with self.switching:
            self.stop_event.set()
            with self.lock:
                self.woke_at = 0.0
                self.lock.notify_all()
            if self.thread:
                self.thread.join(5)
            self.thread = None

    def _pending(self) -> bool:
        return bool(self.woke_at) and time.time() - self.woke_at < EXPIRES

    def wait(self, timeout: float) -> bool:
        """True as soon as there is a wake up to answer. A page then has to claim() it."""
        with self.lock:
            if not self._pending() and self.on:
                self.lock.wait(timeout)
            return self._pending()

    def claim(self) -> bool:
        """Only the first page to ask gets the wake up, so two tabs never both listen."""
        with self.lock:
            mine, self.woke_at = self._pending(), 0.0
            return mine

    def _wake(self) -> None:
        with self.lock:
            self.woke_at = time.time()
            self.lock.notify_all()

    def _open_if_unanswered(self) -> None:
        if not self.stop_event.wait(PAGE_GRACE) and self._pending():
            self.open_page(self.url)

    def _run(self, ready: threading.Event) -> None:
        close = None
        try:
            read, score, close = self.setup()
            ready.set()
            quiet_until = 0.0
            while not self.stop_event.is_set():
                level = score(read())  # every block is scored, so the model keeps its context
                if level >= THRESHOLD and time.time() >= quiet_until:
                    quiet_until = time.time() + COOLDOWN
                    self._wake()
                    threading.Thread(target=self._open_if_unanswered, daemon=True).start()
        except ToolError as problem:
            self.error = str(problem)
        except Exception as problem:
            self.error = f"The wake word stopped: {problem}"
        finally:
            if close:
                close()
            ready.set()
