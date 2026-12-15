"""Kill switch: press Ctrl + Shift + Left Alt together, in any window, to stop everything.

Windows only. It reads the key state directly, so it needs no extra package.
"""
import os
import threading
import time
from typing import Callable

VK_SHIFT, VK_CONTROL, VK_LMENU = 0x10, 0x11, 0xA4
KEYS = (VK_CONTROL, VK_SHIFT, VK_LMENU)


def _windows_down(code: int) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)


class Watcher:
    """Calls on_press once each time all the keys go down together."""

    def __init__(self, on_press: Callable[[], None], is_down: Callable[[int], bool] = _windows_down,
                 interval: float = 0.03):
        self.on_press, self.is_down, self.interval = on_press, is_down, interval
        self.was_down = False

    def check(self) -> bool:
        down = all(self.is_down(code) for code in KEYS)
        fired = down and not self.was_down  # holding the keys down does not repeat
        self.was_down = down
        if fired:
            self.on_press()
        return fired

    def run(self) -> None:
        while True:
            self.check()
            time.sleep(self.interval)


def start(on_press: Callable[[], None]) -> threading.Thread | None:
    if os.name != "nt":
        return None
    thread = threading.Thread(target=Watcher(on_press).run, name="kill-switch", daemon=True)
    thread.start()
    return thread
