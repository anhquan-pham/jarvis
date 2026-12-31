"""Fixed phrases that run a routine without the model. The night routine and study mode."""
import os
import re
import subprocess
import threading
from urllib.parse import urlsplit

from . import tools
from .errors import ToolError

DELAY = 120  # seconds between "good night" and the PC turning off

NIGHT = re.compile(r"(?:hey |ok |okay )?(?:jarvis )?good ?night(?: jarvis)?")
CANCEL = re.compile(r"(?:hey )?(?:jarvis )?(?:please )?(?:cancel|stop|abort|don t|do not)"
                    r"(?: the)?(?: shut ?down| turn(?:ing)? off)(?: the pc)?(?: jarvis| please)?")

STUDY = re.compile(r"(?:hey |ok |okay )?(?:jarvis )?(?:please )?(?:(?:start|open|turn on|enter) )?"
                   r"study mode(?: jarvis| please)?")

_timer: threading.Timer | None = None


def _d2l_address() -> str:
    """D2L's home page: D2L_URL, or else the site of the calendar link (without its private token)."""
    if address := os.getenv("D2L_URL", "").strip():
        return address
    parts = urlsplit(os.getenv("D2L_CALENDAR_URL", "").strip())
    if not parts.hostname:
        raise ToolError("D2L is not set up. Add D2L_URL to the .env file.")
    return "https://" + parts.hostname


def _study() -> str:
    done = []
    for step in (lambda: tools.open_url(_d2l_address()), lambda: tools.open_app("vs code")):
        try:  # one failing must not stop the other
            done.append(step())
        except ToolError as error:
            done.append(str(error))
    return "Study mode. " + ". ".join(line.rstrip(".") for line in done) + "."


def _shut_down() -> None:
    # /t 0 does not force apps closed (a delay here would), so unsaved work is not thrown away.
    subprocess.run(["shutdown", "/s", "/t", "0"], capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def cancel() -> bool:
    """True if a shutdown was waiting and is now off."""
    global _timer
    timer, _timer = _timer, None
    if timer is None or timer.finished.is_set():
        return False
    timer.cancel()
    return True


def answer(message: str) -> str | None:
    """The reply if the whole message is a routine phrase, otherwise None."""
    global _timer
    said = " ".join(re.sub("[^a-z]", " ", message.lower()).split())
    if NIGHT.fullmatch(said):
        if os.name != "nt":
            return "Good night. I can only turn off a Windows PC."
        cancel()  # saying it twice starts the two minutes again
        _timer = threading.Timer(DELAY, _shut_down)
        _timer.daemon = True
        _timer.start()
        return 'Good night. The PC will turn off in 2 minutes. Say "cancel shutdown" to stop it.'
    if CANCEL.fullmatch(said) and cancel():
        return "Shutdown cancelled."
    if STUDY.fullmatch(said):
        return _study()
    return None
