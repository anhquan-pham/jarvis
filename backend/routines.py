"""Fixed phrases that run a routine without the model. For now: the night routine."""
import os
import re
import subprocess
import threading

DELAY = 120  # seconds between "good night" and the PC turning off

NIGHT = re.compile(r"(?:hey |ok |okay )?(?:jarvis )?good ?night(?: jarvis)?")
CANCEL = re.compile(r"(?:hey )?(?:jarvis )?(?:please )?(?:cancel|stop|abort|don t|do not)"
                    r"(?: the)?(?: shut ?down| turn(?:ing)? off)(?: the pc)?(?: jarvis| please)?")

_timer: threading.Timer | None = None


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
    return None
